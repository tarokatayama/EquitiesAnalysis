"""Prices and ready-made ratios from Yahoo, through the unofficial yfinance library.

Yahoo can change or block this at any time, so nothing else may depend on it:
the report must still work from filings alone.
"""
import math
import threading
import time
from bisect import bisect_right
from datetime import date

from . import store

RETRY_AFTER = 1.5  # seconds
FIELDS = ["shortName", "quoteType", "currency", "currentPrice", "marketCap", "trailingPE",
          "forwardPE", "totalRevenue", "grossMargins", "operatingMargins", "industry",
          "industryKey"]


# Yahoo sometimes answers with only part of a quote.
ESSENTIAL = ["currentPrice", "marketCap", "industryKey"]

COOKIE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/SPY"
_cookie_lock = threading.Lock()


class MarketError(Exception):
    pass


def _number(v):
    return None if isinstance(v, float) and not math.isfinite(v) else v


def complete(q):
    return all(q.get(k) is not None for k in ESSENTIAL)


def _yfinance():
    """yfinance, holding a Yahoo cookie. Quotes and industries are refused without one.

    yfinance gets its cookie from fc.yahoo.com or guce.yahoo.com, which some networks and ad
    blockers intercept. The price host sets the same cookie, so take it from there and save it
    where yfinance looks first. This uses yfinance internals: recheck it when upgrading.
    """
    import yfinance as yf
    try:
        from yfinance.data import YfData
        data = YfData()
        with _cookie_lock:
            if data._cookie is None and not data._load_cookie_curlCffi():
                data._session.get(COOKIE_URL, timeout=10)
                if data._session.cookies.get("A3", domain=".yahoo.com"):
                    data._save_cookie_curlCffi()
    except Exception:  # yfinance then tries its own way, and callers handle its failure
        pass
    return yf


def quote(ticker, refresh=False):
    def fetch():
        yf = _yfinance()
        best = {}
        for attempt in range(2):
            if attempt:
                time.sleep(RETRY_AFTER)
            info = yf.Ticker(ticker).info or {}
            if info.get("quoteType"):
                best = {**best, **{k: v for k, v in info.items() if v is not None}}
            if complete(best) or best.get("quoteType") not in (None, "EQUITY"):
                break
        if not best:
            raise MarketError("Yahoo returned no data for this ticker.")
        return {k: _number(best.get(k)) for k in FIELDS}
    return store.cached(f"quote_{ticker}", store.DAY, fetch, refresh, usable=complete)


def history(ticker, refresh=False):
    """Closing prices (adjusted for splits, not dividends) and the splits themselves."""
    def fetch():
        yf = _yfinance()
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
    """[ticker, share of the industry's market value] for its largest companies."""
    def fetch():
        yf = _yfinance()
        df = yf.Industry(industry_key).top_companies
        if df is None or df.empty:
            raise MarketError("Yahoo returned no companies for this industry.")
        return [[str(s).upper(), _number(float(w))] for s, w in df["market weight"].items()]
    return store.cached(f"industry_weights_{industry_key}", 7 * store.DAY, fetch, refresh)[0]
