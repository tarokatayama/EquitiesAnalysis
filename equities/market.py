"""Prices and ready-made ratios from Yahoo, through the unofficial yfinance library.

Yahoo can change or block this at any time, so nothing else may depend on it:
the report must still work from filings alone.
"""
import math
from bisect import bisect_right
from datetime import date

from . import store

FIELDS = ["shortName", "quoteType", "currency", "currentPrice", "marketCap", "trailingPE",
          "forwardPE", "totalRevenue", "grossMargins", "operatingMargins", "industry",
          "industryKey"]


class MarketError(Exception):
    pass


def _number(v):
    return None if isinstance(v, float) and not math.isfinite(v) else v


def quote(ticker, refresh=False):
    def fetch():
        import yfinance as yf
        info = yf.Ticker(ticker).info or {}
        if not info.get("quoteType"):
            raise MarketError("Yahoo returned no data for this ticker.")
        return {k: _number(info.get(k)) for k in FIELDS}
    return store.cached(f"quote_{ticker}", store.DAY, fetch, refresh)


def history(ticker, refresh=False):
    """Closing prices (adjusted for splits, not dividends) and the splits themselves."""
    def fetch():
        import yfinance as yf
        df = yf.Ticker(ticker).history(period="max", auto_adjust=False, actions=True)
        if df.empty:
            raise MarketError("Yahoo returned no price history.")
        closes = df["Close"].dropna()
        splits = df["Stock Splits"] if "Stock Splits" in df else []
        return {"dates": [d.date().isoformat() for d in closes.index],
                "closes": [round(float(c), 4) for c in closes],
                "splits": [[d.date().isoformat(), float(r)] for d, r in splits.items() if r]
                if len(splits) else []}
    return store.cached(f"history_{ticker}", store.DAY, fetch, refresh)


def price_lookup(hist):
    """A function giving the last close on or before a date, up to a week earlier."""
    if not hist:
        return lambda when: None
    dates = [date.fromisoformat(d) for d in hist["dates"]]

    def price_on(when):
        i = bisect_right(dates, when) - 1
        return hist["closes"][i] if i >= 0 and (when - dates[i]).days <= 7 else None
    return price_on


def industry_companies(industry_key, refresh=False):
    """Tickers of the largest companies in a Yahoo industry."""
    def fetch():
        import yfinance as yf
        df = yf.Industry(industry_key).top_companies
        if df is None or df.empty:
            raise MarketError("Yahoo returned no companies for this industry.")
        return [str(s).upper() for s in df.index]
    return store.cached(f"industry_{industry_key}", 7 * store.DAY, fetch, refresh)[0]
