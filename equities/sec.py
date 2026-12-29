"""Download company data from the SEC. Free, no key, but a contact is required."""
import threading
import time

import requests

from . import store

WEEK = 7 * store.DAY
_lock = threading.Lock()
_last = 0.0


class SecError(Exception):
    pass


class NeedsContact(SecError):
    pass


def _get(url):
    global _last
    contact = store.get_settings().get("sec_contact")
    if not contact:
        raise NeedsContact("The SEC asks for a contact name and email with each request.")
    with _lock:  # the SEC allows 10 requests a second; stay well under it
        time.sleep(max(0, 0.2 - (time.monotonic() - _last)))
        _last = time.monotonic()
    try:
        r = requests.get(url, headers={"User-Agent": f"EquitiesAnalysis {contact}"}, timeout=30)
    except requests.RequestException as e:
        raise SecError(f"Could not reach the SEC ({type(e).__name__}).") from e
    if r.status_code == 404:
        raise SecError("The SEC has no financial data for this company.")
    if r.status_code != 200:
        raise SecError(f"The SEC refused the request (HTTP {r.status_code}). "
                       "Check the contact details in Settings.")
    return r.json()


def ticker_map(refresh=False):
    def fetch():
        rows = _get("https://www.sec.gov/files/company_tickers.json").values()
        return {r["ticker"].upper(): r["cik_str"] for r in rows}
    return store.cached("sec_tickers", WEEK, fetch, refresh)[0]


def company_facts(cik, refresh=False):
    from .facts import TAGS
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
    wanted = sorted({t for tags in TAGS.values() for t in tags})

    def fetch():
        raw = _get(url)
        # Keep only what is used: the full file can be several megabytes.
        gaap = raw.get("facts", {}).get("us-gaap", {})
        return {"cik": raw["cik"], "entityName": raw.get("entityName", ""), "labels": wanted,
                "facts": {"us-gaap": {t: gaap[t] for t in wanted if t in gaap}}}
    # A copy saved before a label was added here would look as if the company never used it.
    return store.cached(f"facts_{cik}", WEEK, fetch, refresh,
                        usable=lambda v: v.get("labels") == wanted)


def industry_code(cik, refresh=False):
    def fetch():
        raw = _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
        return {"sic": raw.get("sic") or "", "description": raw.get("sicDescription") or ""}
    return store.cached(f"sic_{cik}", 4 * WEEK, fetch, refresh)[0]


def is_financial(sic):
    """Banks, insurers, brokers and property companies, including REITs."""
    return sic.isdigit() and 6000 <= int(sic) <= 6799
