import hashlib
import html
import os
import re
import time
from datetime import datetime, timedelta, timezone
from threading import Lock
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from sqlalchemy import delete, or_, select

from .db import Article, ArticleCompany, Prediction, RefreshRun, Session, now
from .sentiment import fixture_prediction, model_version, predict

REFRESH_LOCK = Lock()
LAST_CALL = float("-inf")


def provider():
    return "synthetic" if os.getenv("DATA_MODE", "synthetic") == "synthetic" else "finnhub"


def normalize_url(value):
    try:
        parts = urlsplit(value or "")
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            return None
        query = [(key, val) for key, val in parse_qsl(parts.query, keep_blank_values=True)
                 if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid"}]
        return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", urlencode(sorted(query)), ""))
    except ValueError:
        return None


def headline_text(value):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(str(value or ""))).split())[:1200]


def normalize(row):
    try:
        published = datetime.fromtimestamp(int(row["datetime"]), timezone.utc)
        headline = headline_text(row["headline"])
        if not headline:
            return None
        fingerprint = hashlib.sha256(f"{published.date()}|{headline.casefold()}".encode()).hexdigest()
        return {
            "external_id": str(row["id"])[:64] if row.get("id") is not None else None,
            "canonical_url": normalize_url(row.get("url")), "fingerprint": fingerprint,
            "headline": headline, "source": str(row.get("source") or "Unknown")[:200],
            "published_at": published,
        }
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None


class ProviderLimited(Exception):
    def __init__(self, seconds):
        self.seconds = seconds


def fetch_news(symbol):
    global LAST_CALL
    timestamp = now()
    cooldown = 1.25 - (time.monotonic() - LAST_CALL)
    if cooldown > 0:
        time.sleep(cooldown)
    LAST_CALL = time.monotonic()
    response = httpx.get(
        "https://finnhub.io/api/v1/company-news",
        params={"symbol": symbol, "from": str((timestamp - timedelta(days=90)).date()), "to": str(timestamp.date())},
        headers={"X-Finnhub-Token": os.environ["FINNHUB_API_KEY"]}, timeout=12,
    )
    if response.status_code == 429:
        retry_after = response.headers.get("Retry-After", "")
        raise ProviderLimited(max(60, int(retry_after)) if retry_after.isdigit() else 60)
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError("Unexpected provider response")
    return [row for row in rows if isinstance(row, dict)]


def persist_news(db, symbol, name, raw_rows, *, cap=None):
    inserted, duplicates = 0, 0
    pending = {}
    source, model = provider(), model_version()
    for row in raw_rows:
        normalized = normalize(row)
        if not normalized:
            continue
        keys = [Article.fingerprint == normalized["fingerprint"]]
        for field in ("external_id", "canonical_url"):
            if normalized[field]:
                keys.append(getattr(Article, field) == normalized[field])
        article = db.scalar(select(Article).where(Article.provider == source, or_(*keys)).order_by(Article.id))
        if article:
            duplicates += 1
        else:
            if cap is not None and len(pending) >= cap:
                continue
            article = Article(provider=source, **normalized)
            db.add(article)
            db.flush()
            inserted += 1
        if not db.get(ArticleCompany, (article.id, symbol)):
            db.add(ArticleCompany(article_id=article.id, symbol=symbol))
        if not db.get(Prediction, (article.id, model)) and (cap is None or len(pending) < cap):
            pending[article.id] = article.headline
    if pending:
        scores = (predict(list(pending.values())) if source == "finnhub"
                  else [fixture_prediction(headline) for headline in pending.values()])
        db.add_all(Prediction(article_id=article_id, model=model, **score)
                   for article_id, score in zip(pending, scores, strict=True))
    return inserted, duplicates


def synthetic_news(symbol, name, days=90):
    endings = ("exceeds its revenue forecast", "reduces its full-year guidance", "publishes its reporting calendar")
    offset = sum(map(ord, symbol))
    for day in range(days):
        published = (now() - timedelta(days=day)).replace(hour=15, minute=0, second=0, microsecond=0)
        if published > now() or (day + offset) % 7 == 0:
            continue
        yield {"id": f"{symbol}-{published.date()}", "datetime": published.timestamp(),
               "headline": f"{name} {endings[(day + day // 5 + offset) % 3]} · {published.date()}",
               "source": "FinPulse fixture"}


def expire_news(db):
    hours = int(os.getenv("FINNHUB_RETENTION_HOURS") or 0)
    query = delete(Article).where(Article.provider == "finnhub")
    if hours > 0:
        query = query.where(Article.fetched_at <= now() - timedelta(hours=hours))
    return db.execute(query).rowcount


def run_refresh(run_id, symbol, name):
    with Session() as db:
        run = db.get(RefreshRun, run_id)
        try:
            if run.provider == "finnhub":
                expire_news(db)
                rows = sorted(fetch_news(symbol), key=lambda item: int(str(item.get("datetime", 0)))
                              if str(item.get("datetime", 0)).isdigit() else 0, reverse=True)
            else:
                rows = synthetic_news(symbol, name)
            run.inserted_count, run.duplicate_count = persist_news(db, symbol, name, rows, cap=100)
            run.status = "completed"
            run.completed_at = now()
            db.commit()
        except Exception as exc:
            db.rollback()
            run = db.get(RefreshRun, run_id)
            run.status = "failed"
            run.completed_at = now()
            if isinstance(exc, ProviderLimited):
                run.retry_after = now() + timedelta(seconds=exc.seconds)
                run.error = "Finnhub rate limit reached"
            elif isinstance(exc, httpx.HTTPError):
                run.error = "Finnhub request failed. Check connectivity, account access and credentials."
            else:
                run.error = "Refresh failed. Verify database and model readiness."
            db.commit()
        finally:
            REFRESH_LOCK.release()
