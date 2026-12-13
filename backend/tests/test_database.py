"""Run against a migrated synthetic database."""
import os
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.cli import seed
from app.db import Article, Prediction, Session
from app.main import app
from app.news import persist_news, synthetic_news

pytestmark = pytest.mark.skipif(os.getenv("FINPULSE_TEST_DB") != "1", reason="Dedicated integration database required")


def test_seed_is_idempotent_and_dashboard_matches_database():
    seed()
    with Session() as db:
        before = db.scalar(select(func.count()).select_from(Article))
    seed()
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Article)) == before
        assert db.scalar(select(func.count()).select_from(Prediction)) == before
    with TestClient(app) as client:
        assert client.get("/api/v1/companies/search?q=acme").json()[0]["symbol"] == "ACME"
        data = client.get("/api/v1/companies/ACME/dashboard?days=90").json()
        assert data["total"] > 60
        assert sum(data["distribution"].values()) == data["total"]
        assert all(data["distribution"].values())
        assert any(point["score"] is None for point in data["trends"])
        filtered = client.get("/api/v1/companies/ACME/news?days=90&label=negative&limit=2").json()
        assert filtered["total"] == data["distribution"]["negative"]
        assert all(row["label"] == "negative" for row in filtered["items"])
        compared = client.get("/api/v1/analytics/compare?symbols=ACME&symbols=NOVA&days=90").json()
        assert compared[0]["score"] == data["score"]
        correlations = client.get("/api/v1/companies/ACME/correlation").json()
        assert correlations["next_session"]["n"] >= 30
        assert correlations["next_session"]["pearson"] is not None
        run = client.post("/api/v1/companies/ACME/news/refresh", headers={"X-FinPulse": "local"})
        assert run.json()["status"] == "completed"


def test_article_is_shared_across_companies():
    seed()
    with Session() as db:
        item = next(synthetic_news("ACME", "Acme Technologies"))
        inserted, duplicates = persist_news(db, "NOVA", "Nova Retail", [item])
        assert (inserted, duplicates) == (0, 1)
        db.rollback()


def test_live_adapters_with_mocked_news_and_csv(monkeypatch):
    from app import news
    from app import main as api_module
    from app.analytics import MARKET_TZ, session_index
    from app.db import now

    monkeypatch.setenv("DATA_MODE", "live")
    monkeypatch.setenv("FINNHUB_API_KEY", "testing-only")
    monkeypatch.setenv("FINNHUB_RETENTION_HOURS", "24")
    monkeypatch.setenv("NEWS_CACHE_TTL_MINUTES", "0")
    monkeypatch.setattr(api_module, "cached_model", lambda: True)
    monkeypatch.setattr(news, "predict", lambda texts: [{"positive": .8, "negative": .1, "neutral": .1} for _ in texts])
    rows = [
        {"id": "live-fixture", "headline": "Apple raises its outlook", "datetime": now().timestamp(),
         "source": "Test feed", "url": "https://example.com/test?utm_source=feed"},
    ]
    monkeypatch.setattr(news, "fetch_news", lambda symbol: rows)
    headers = {"X-FinPulse": "local"}
    with TestClient(app) as client:
        assert client.get("/api/v1/companies/search?q=apple").json()[0]["symbol"] == "AAPL"
        run = client.post("/api/v1/companies/AAPL/news/refresh", headers=headers)
        assert run.status_code == 202
        assert client.get(f"/api/v1/refresh-runs/{run.json()['id']}").json()["status"] == "completed"
        contents = client.get("/api/v1/companies/AAPL/news").json()
        assert contents["items"][0]["url"] == "https://example.com/test"
        assert contents["items"][0]["label"] == "positive"
        end = now().astimezone(MARKET_TZ).date()
        day = session_index(end - timedelta(days=10), end)[-2].date()
        payload = {"provenance": "test prices", "csv_text": f"symbol,date,adjusted_close\nAAPL,{day},123.5"}
        assert client.post("/api/v1/companies/AAPL/prices/import", headers=headers, json=payload).json() == {"imported": 1}
        assert client.post("/api/v1/companies/AAPL/prices/import", headers=headers, json=payload).json() == {"imported": 1}
        assert client.get("/api/v1/companies/AAPL/prices").json()["items"][0]["adjusted_close"] == 123.5
        assert client.post("/api/v1/companies/AAPL/prices/import", headers=headers,
                           json={**payload, "csv_text": payload["csv_text"].replace("123.5", "nan")}).status_code == 422
        assert client.post("/api/v1/companies/AAPL/prices/refresh", headers=headers).status_code == 409
