from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import exchange_calendars as calendars
import pandas as pd
from scipy.stats import pearsonr, spearmanr

MARKET_TZ = ZoneInfo("America/New_York")


def session_index(start, end):
    calendar = calendars.get_calendar("XNYS")
    return calendar.sessions_in_range(pd.Timestamp(start), pd.Timestamp(end))


def analyze_correlation(articles, prices, start, end):
    calendar = calendars.get_calendar("XNYS")
    sessions = session_index(start - timedelta(days=14), end)
    closes = calendar.schedule.loc[sessions, "close"]
    buckets = {}
    for article in articles:
        position = closes.searchsorted(pd.Timestamp(article["published_at"]), side="left")
        if position < len(closes):
            buckets.setdefault(sessions[position], []).append(article["score"])
    series = pd.Series({pd.Timestamp(day): value for day, value in prices.items()}, dtype=float).reindex(sessions)
    returns = series.pct_change(fill_method=None)
    frame = pd.DataFrame({
        "sentiment": pd.Series({day: sum(xs) / len(xs) for day, xs in buckets.items()}, dtype=float),
        "same_session": returns, "next_session": returns.shift(-1),
    }).loc[str(start):str(end)]
    result = {}
    for key in ("same_session", "next_session"):
        pair = frame[["sentiment", key]].dropna()
        pearson = spearman = None
        reason = None
        if len(pair) < 30:
            reason = "At least 30 paired sessions are required."
        elif pair["sentiment"].nunique() < 2 or pair[key].nunique() < 2:
            reason = "Sentiment and returns must both vary."
        else:
            pearson = float(pearsonr(pair["sentiment"], pair[key]).statistic)
            spearman = float(spearmanr(pair["sentiment"], pair[key]).statistic)
        rolling = frame["sentiment"].rolling(30, min_periods=20).corr(frame[key])
        result[key] = {
            "n": len(pair), "pearson": pearson, "spearman": spearman, "reason": reason,
            "pairs": [{"date": str(day.date()), "sentiment": float(row["sentiment"]), "return": float(row[key])}
                      for day, row in pair.iterrows()],
            "rolling": [{"date": str(day.date()), "pearson": float(value)}
                        for day, value in rolling.items() if pd.notna(value) and abs(value) <= 1.000001],
        }
    return result
