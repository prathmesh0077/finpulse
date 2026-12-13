from datetime import date, datetime, timedelta, timezone

import numpy as np
from fastapi.testclient import TestClient

from app.analytics import analyze_correlation, session_index
from app.main import app
from app.news import normalize, normalize_url
from app.sentiment import summarize_prediction


def test_url_and_headline_normalization():
    assert normalize_url("https://Example.com/story?utm_source=feed&v=4#top") == "https://example.com/story?v=4"
    assert normalize_url("javascript:alert(1)") is None
    row = {"headline": "  Sales &amp; <b>profits</b> rise", "datetime": 1700000000, "id": 1}
    first = normalize(row)
    second = normalize({**row, "headline": "SALES & PROFITS RISE", "id": 2})
    assert first["headline"] == "Sales & profits rise"
    assert first["fingerprint"] == second["fingerprint"]


def test_score_preserves_probability_information():
    result = summarize_prediction({"positive": .45, "negative": .13, "neutral": .42})
    assert result["label"] == "positive"
    assert result["confidence"] == .45
    assert np.isclose(result["score"], .32)


def test_early_close_and_nonconsecutive_returns():
    start, end = date(2025, 11, 26), date(2025, 12, 3)
    news = [{"published_at": datetime(2025, 11, 28, 19, tzinfo=timezone.utc), "score": .5}]
    prices = {date(2025, 11, 28): 100, date(2025, 12, 1): 110, date(2025, 12, 3): 130}
    result = analyze_correlation(news, prices, start, end)
    assert result["same_session"]["pairs"][0]["date"] == "2025-12-01"
    assert np.isclose(result["same_session"]["pairs"][0]["return"], .1)
    assert result["next_session"]["n"] == 0
    assert result["same_session"]["pearson"] is None


def test_correlation_reference():
    start, end = date(2025, 1, 1), date(2025, 5, 1)
    news, prices, close = [], {}, 100
    for index, day in enumerate(session_index(start - timedelta(days=14), end)):
        score = (index % 11) / 10
        close *= 1 + score / 100
        prices[day.date()] = close
        news.append({"published_at": day.tz_localize("UTC") + timedelta(hours=15), "score": score})
    result = analyze_correlation(news, prices, start, end)
    assert result["same_session"]["n"] >= 30
    assert np.isclose(result["same_session"]["pearson"], 1)


def test_openapi_and_local_mutation_header():
    client = TestClient(app)
    assert "/api/v1/analytics/compare" in client.get("/api/openapi.json").json()["paths"]
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    assert client.post("/api/v1/companies/ACME/news/refresh").status_code == 403
