import argparse
import math
import random
from datetime import timedelta

from sqlalchemy import delete

from .analytics import MARKET_TZ, session_index
from .catalog import FIXTURES
from .db import Article, Price, RefreshRun, Session, now
from .main import initialize
from .news import expire_news, persist_news, provider, synthetic_news
from .sentiment import load_model


def seed():
    if provider() != "synthetic":
        raise SystemExit("Seeding requires DATA_MODE=synthetic")
    initialize()
    end = now().astimezone(MARKET_TZ).date()
    sessions = session_index(end - timedelta(days=105), end - timedelta(days=1))
    with Session.begin() as db:
        for index, (symbol, name) in enumerate(FIXTURES.items()):
            count, duplicates = persist_news(db, symbol, name, synthetic_news(symbol, name))
            db.add(RefreshRun(symbol=symbol, provider="synthetic", status="completed", completed_at=now(),
                              inserted_count=count, duplicate_count=duplicates))
            rng = random.Random(42 + index)
            price = 100 + index * 35
            for day in sessions:
                price *= math.exp(rng.gauss(.0004, .014))
                db.merge(Price(symbol=symbol, trading_date=day.date(), provider="synthetic",
                               adjusted_close=round(price, 4), provenance="Seeded fictional series"))


def main():
    parser = argparse.ArgumentParser(description="Local FinPulse maintenance")
    parser.add_argument("action", choices=["seed", "download-model", "expire-news", "purge-finnhub", "purge-yfinance"])
    action = parser.parse_args().action
    if action == "seed":
        seed()
    elif action == "download-model":
        load_model()
    else:
        with Session.begin() as db:
            if action == "expire-news":
                print(f"Deleted expired articles: {expire_news(db)}")
            elif action == "purge-finnhub":
                print(f"Deleted articles: {db.execute(delete(Article).where(Article.provider == 'finnhub')).rowcount}")
                db.execute(delete(RefreshRun).where(RefreshRun.provider == "finnhub"))
            else:
                print(f"Deleted prices: {db.execute(delete(Price).where(Price.provider == 'yfinance')).rowcount}")


if __name__ == "__main__":
    main()
