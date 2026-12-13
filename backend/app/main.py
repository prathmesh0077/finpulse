import asyncio
import csv
import io
import json
import logging
import math
import os
from collections import Counter, defaultdict
from contextlib import asynccontextmanager, suppress
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, text, update
from sqlalchemy.orm import Session as DatabaseSession
from starlette.concurrency import run_in_threadpool

from .analytics import MARKET_TZ, analyze_correlation, session_index
from .catalog import CATALOG, FIXTURES, NYSE
from .db import Article, ArticleCompany, Company, Prediction, Price, RefreshRun, Session, now
from .news import REFRESH_LOCK, expire_news, headline_text, provider, run_refresh
from .sentiment import model_version, predict, summarize_prediction

Days = Annotated[int, Query(ge=7, le=90)]
Label = Literal["positive", "negative", "neutral"]
PRICE_ORDER = ("csv", "yfinance", "synthetic")


def initialize():
    mode = os.getenv("DATA_MODE", "synthetic")
    if mode not in {"synthetic", "live"}:
        raise RuntimeError("DATA_MODE must be synthetic or live")
    with Session.begin() as db:
        for symbol, name in (FIXTURES if mode == "synthetic" else CATALOG).items():
            if not db.get(Company, symbol):
                db.add(Company(symbol=symbol, name=name, exchange="NYSE" if symbol in NYSE else "NASDAQ"))
        db.execute(update(RefreshRun).where(RefreshRun.status == "running").values(
            status="failed", completed_at=now(), error="Interrupted by application restart"))
        if mode == "live":
            expire_news(db)


def expire_stored_news():
    with Session.begin() as db:
        expire_news(db)


async def enforce_retention():
    while True:
        await asyncio.sleep(300)
        try:
            await run_in_threadpool(expire_stored_news)
        except Exception:
            logging.getLogger(__name__).exception("News expiration failed")


@asynccontextmanager
async def lifespan(app):
    await run_in_threadpool(initialize)
    expiry = asyncio.create_task(enforce_retention()) if provider() == "finnhub" else None
    try:
        yield
    finally:
        if expiry:
            expiry.cancel()
            with suppress(asyncio.CancelledError):
                await expiry


app = FastAPI(title="FinPulse", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
api = APIRouter(prefix="/api/v1")


def session():
    with Session() as db:
        yield db


DB = Annotated[DatabaseSession, Depends(session)]


def local_write(x_finpulse: Annotated[str | None, Header()] = None):
    if x_finpulse != "local":
        raise HTTPException(403, "Local write header required")


writes = [Depends(local_write)]


def company(db, symbol):
    result = db.get(Company, symbol.upper())
    if not result or (provider() == "synthetic") != (result.symbol in FIXTURES):
        raise HTTPException(404, "Company not in this catalog")
    return result


def company_body(item):
    return {"symbol": item.symbol, "name": item.name, "exchange": item.exchange}


def window(days):
    if days not in {7, 30, 90}:
        raise HTTPException(422, "Choose 7, 30 or 90 days")
    end = now().astimezone(MARKET_TZ).date()
    return end - timedelta(days=days - 1), end


def news_rows(db, symbol, start):
    query = (
        select(Article, Prediction).join(ArticleCompany, ArticleCompany.article_id == Article.id)
        .join(Prediction, Prediction.article_id == Article.id)
        .where(ArticleCompany.symbol == symbol, Article.provider == provider(),
               Prediction.model == model_version(),
               Article.published_at >= datetime.combine(start, time.min, MARKET_TZ),
               Article.published_at <= now())
        .order_by(Article.published_at.desc(), Article.id.desc())
    )
    if provider() == "finnhub":
        hours = int(os.getenv("FINNHUB_RETENTION_HOURS") or 0)
        if hours <= 0:
            return []
        query = query.where(Article.fetched_at > now() - timedelta(hours=hours))
    return [
        {"id": article.id, "headline": article.headline, "url": article.canonical_url,
         "source": article.source, "published_at": article.published_at,
         **summarize_prediction({key: getattr(prediction, key) for key in ("positive", "neutral", "negative")})}
        for article, prediction in db.execute(query)
    ]


def dashboard(db, item, days):
    start, end = window(days)
    rows = news_rows(db, item.symbol, start)
    count = len(rows)
    distribution = Counter(row["label"] for row in rows)
    groups = defaultdict(list)
    for row in rows:
        groups[row["published_at"].astimezone(MARKET_TZ).date()].append(row["score"])
    points = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        values = groups[day]
        points.append({"date": str(day), "count": len(values), "score": sum(values) / len(values) if values else None})
    for offset, point in enumerate(points):
        recent = [entry["score"] for entry in points[max(0, offset - 6):offset + 1] if entry["score"] is not None]
        point["moving_average"] = sum(recent) / len(recent) if recent and point["score"] is not None else None
    last = db.scalar(select(RefreshRun.completed_at).where(
        RefreshRun.symbol == item.symbol, RefreshRun.provider == provider(), RefreshRun.status == "completed"
    ).order_by(RefreshRun.completed_at.desc()).limit(1))
    latest = db.scalar(select(RefreshRun).where(RefreshRun.symbol == item.symbol, RefreshRun.provider == provider())
                       .order_by(RefreshRun.id.desc()).limit(1))
    return {
        "company": company_body(item), "start": start, "end": end, "source": provider(), "model": model_version(),
        "last_refresh": last, "stale": not last or last < now() - timedelta(minutes=cache_minutes()),
        "warning": latest.error if latest else None,
        "total": count, "score": sum(row["score"] for row in rows) / count if count else None,
        "distribution": {label: distribution[label] for label in ("positive", "neutral", "negative")},
        "trends": points, "recent": rows[:5],
    }


def cache_minutes():
    return int(os.getenv("NEWS_CACHE_TTL_MINUTES") or 30)


@api.get("/health")
def health():
    return {"status": "ok"}


@api.get("/ready")
def ready(db: DB):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Database unavailable") from None
    available = cached_model()
    if provider() == "finnhub" and not available:
        raise HTTPException(503, "Run the model-download command to cache FinBERT")
    return {"database": "ready", "source": provider(), "finbert_cached": available}


def cached_model():
    from .sentiment import MODEL_ID, REVISION
    from huggingface_hub import try_to_load_from_cache

    return all(isinstance(try_to_load_from_cache(MODEL_ID, filename, revision=REVISION), str)
               for filename in ("config.json", "vocab.txt", "model.safetensors"))


@api.get("/companies/search")
def search(db: DB, q: Annotated[str, Query(max_length=80)] = ""):
    term = q.strip().lower()
    allowed = FIXTURES if provider() == "synthetic" else CATALOG
    items = db.scalars(select(Company).where(Company.symbol.in_(allowed),
                       or_(Company.symbol.icontains(term, autoescape=True), Company.name.icontains(term, autoescape=True))))
    return [company_body(item) for item in sorted(items, key=lambda item: (item.symbol.lower() != term, item.symbol))[:20]]


@api.get("/companies/{symbol}")
def company_detail(symbol: str, db: DB):
    return company_body(company(db, symbol))


@api.get("/companies/{symbol}/dashboard")
def get_dashboard(symbol: str, db: DB, days: Days = 30):
    return dashboard(db, company(db, symbol), days)


@api.get("/companies/{symbol}/sentiment")
def get_sentiment(symbol: str, db: DB, days: Days = 30):
    result = get_dashboard(symbol, db, days)
    return {key: result[key] for key in ("total", "score", "distribution", "source", "model")}


@api.get("/companies/{symbol}/sentiment/trends")
def get_trends(symbol: str, db: DB, days: Days = 30):
    return get_dashboard(symbol, db, days)["trends"]


@api.get("/companies/{symbol}/news")
def get_news(symbol: str, db: DB, days: Days = 30, label: Label | None = None,
             offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    rows = news_rows(db, company(db, symbol).symbol, window(days)[0])
    if label:
        rows = [row for row in rows if row["label"] == label]
    return {"total": len(rows), "items": rows[offset:offset + limit]}


def run_body(run):
    return {key: getattr(run, key) for key in
            ("id", "symbol", "status", "started_at", "completed_at", "inserted_count", "duplicate_count", "error", "retry_after")}


@api.post("/companies/{symbol}/news/refresh", dependencies=writes)
def refresh(symbol: str, db: DB, tasks: BackgroundTasks):
    item = company(db, symbol)
    source = provider()
    if source == "finnhub":
        if not os.getenv("FINNHUB_API_KEY") or int(os.getenv("FINNHUB_RETENTION_HOURS") or 0) <= 0:
            raise HTTPException(503, "Configure a Finnhub key and an authorized retention interval")
        if not cached_model():
            raise HTTPException(503, "Download FinBERT before refreshing live news")
    latest = db.scalar(select(RefreshRun).where(RefreshRun.symbol == item.symbol, RefreshRun.provider == source)
                       .order_by(RefreshRun.id.desc()).limit(1))
    if latest and (latest.status == "running" or
                   (latest.status == "completed" and latest.completed_at > now() - timedelta(minutes=cache_minutes()))):
        return run_body(latest)
    retry_at = db.scalar(select(RefreshRun.retry_after).where(
        RefreshRun.provider == source, RefreshRun.retry_after > now()).order_by(RefreshRun.retry_after.desc()).limit(1))
    if retry_at:
        raise HTTPException(429, "Provider is cooling down", headers={"Retry-After": str(math.ceil((retry_at - now()).total_seconds()))})
    if not REFRESH_LOCK.acquire(blocking=False):
        raise HTTPException(409, "Another refresh is running. Try again shortly.")
    try:
        run = RefreshRun(symbol=item.symbol, provider=source, status="running")
        db.add(run)
        db.commit()
        tasks.add_task(run_refresh, run.id, item.symbol, item.name)
    except Exception:
        REFRESH_LOCK.release()
        raise
    from fastapi.responses import JSONResponse
    from fastapi.encoders import jsonable_encoder
    return JSONResponse(jsonable_encoder(run_body(run)), status_code=202)


@api.get("/refresh-runs/{run_id}")
def refresh_status(run_id: int, db: DB):
    run = db.get(RefreshRun, run_id)
    if not run or run.provider != provider():
        raise HTTPException(404, "Refresh run not found")
    return run_body(run)


@api.get("/analytics/compare")
def compare(db: DB, symbols: Annotated[list[str], Query(min_length=2, max_length=5)], days: Days = 30):
    items = [company(db, symbol) for symbol in symbols]
    if len({item.symbol for item in items}) != len(items):
        raise HTTPException(422, "Select distinct companies")
    return [dashboard(db, item, days) for item in items]


class PriceImport(BaseModel):
    provenance: str = Field(min_length=1, max_length=200)
    csv_text: str = Field(min_length=1, max_length=500_000)


def price_rows(db, symbol, start, end):
    available = ("synthetic",) if provider() == "synthetic" else PRICE_ORDER[:2]
    for source in available:
        rows = db.scalars(select(Price).where(Price.symbol == symbol, Price.provider == source,
                              Price.trading_date.between(start, end)).order_by(Price.trading_date)).all()
        if rows:
            return source, rows
    return None, []


def save_prices(db, symbol, source, provenance, prices):
    for day, value in prices.items():
        db.merge(Price(symbol=symbol, trading_date=day, provider=source,
                       provenance=provenance, adjusted_close=value))
    db.commit()


@api.get("/companies/{symbol}/prices")
def get_prices(symbol: str, db: DB, days: Days = 90):
    start, end = window(days)
    source, rows = price_rows(db, company(db, symbol).symbol, start, end)
    return {"source": source, "items": [{"date": row.trading_date, "adjusted_close": row.adjusted_close,
                                        "provenance": row.provenance} for row in rows]}


@api.post("/companies/{symbol}/prices/import", dependencies=writes)
def import_prices(symbol: str, db: DB, body: PriceImport):
    item = company(db, symbol)
    if provider() == "synthetic":
        raise HTTPException(409, "Switch to live mode to import permitted prices")
    reader = csv.DictReader(io.StringIO(body.csv_text.lstrip("\ufeff")))
    if reader.fieldnames != ["symbol", "date", "adjusted_close"] or not body.provenance.strip():
        raise HTTPException(422, "Provide provenance and the columns symbol,date,adjusted_close")
    prices = {}
    today = now().astimezone(MARKET_TZ).date()
    valid_dates = {day.date() for day in session_index(today - timedelta(days=3650), today)}
    for line, row in enumerate(reader, 2):
        try:
            day = date.fromisoformat(row["date"])
            value = float(row["adjusted_close"])
            if day in prices or day not in valid_dates or row["symbol"].upper() != item.symbol or not (math.isfinite(value) and value > 0) or None in row:
                raise ValueError
            prices[day] = value
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(422, f"Invalid price, symbol, duplicate or trading date on row {line}") from None
    if not prices:
        raise HTTPException(422, "Provide at least one price")
    save_prices(db, item.symbol, "csv", body.provenance.strip(), prices)
    return {"imported": len(prices)}


@api.post("/companies/{symbol}/prices/refresh", dependencies=writes)
def refresh_prices(symbol: str, db: DB):
    item = company(db, symbol)
    if provider() != "finnhub" or os.getenv("ENABLE_YFINANCE") != "true":
        raise HTTPException(409, "Authorized yfinance integration is disabled")
    import yfinance as yf
    try:
        history = yf.Ticker(item.symbol).history(period="6mo", auto_adjust=True, timeout=10, raise_errors=True)
        prices = {day.date(): float(value) for day, value in history["Close"].items()
                  if day.date() < now().astimezone(MARKET_TZ).date() and math.isfinite(value) and value > 0}
    except Exception:
        raise HTTPException(502, "Price provider request failed") from None
    if not prices:
        raise HTTPException(502, "Price provider returned no completed sessions")
    save_prices(db, item.symbol, "yfinance", "Authorized Yahoo Finance via yfinance", prices)
    return {"imported": len(prices)}


@api.get("/companies/{symbol}/correlation")
def correlation(symbol: str, db: DB, days: Days = 90):
    item = company(db, symbol)
    start, end = window(days)
    source, rows = price_rows(db, item.symbol, start - timedelta(days=14), end)
    news = news_rows(db, item.symbol, start - timedelta(days=10))
    results = analyze_correlation(news, {row.trading_date: row.adjusted_close for row in rows}, start, end)
    return {"start": start, "end": end, "news_source": provider(), "price_source": source, **results}


class HeadlineInput(BaseModel):
    headline: str = Field(min_length=1, max_length=1200)


@api.get("/models")
def models():
    from .sentiment import REVISION
    return {"dashboard_model": model_version(), "finbert_revision": REVISION, "finbert_cached": cached_model()}


@api.post("/sentiment/analyze", dependencies=writes)
def analyze(body: HeadlineInput):
    headline = headline_text(body.headline)
    if not headline:
        raise HTTPException(422, "Enter a headline")
    if not cached_model():
        raise HTTPException(503, "Download FinBERT to analyze a headline")
    return {"model": "ProsusAI/finbert", **summarize_prediction(predict([headline])[0])}


@api.get("/evaluation/models")
def evaluations():
    path = Path(os.getenv("ARTIFACT_DIR", "/artifacts")) / "evaluation.json"
    return json.loads(path.read_text()) if path.exists() else {"models": [], "message": "Run the model evaluation first."}


@api.get("/evaluation/models/{model_id}")
def evaluation(model_id: str):
    for model in evaluations()["models"]:
        if model["id"] == model_id:
            return model
    raise HTTPException(404, "Evaluation not found")


app.include_router(api)
