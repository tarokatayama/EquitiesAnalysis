"""Assemble one report. Yahoo problems degrade it; filing problems stop it."""
from bisect import bisect_right
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from . import facts, flags, market, metrics, sec, store

MIN_PEER_SIZE = 0.01  # of the company's market value


def _try(fetch, name, warnings):
    """Run a Yahoo download. On failure, warn and carry on without it."""
    try:
        got, at, stale = fetch()
        if stale:
            warnings.append(f"{name}: Yahoo is unavailable, so this uses data from "
                            f"{datetime.fromtimestamp(at):%b %d, %Y}.")
        return got, at
    except Exception as e:  # yfinance raises many undocumented types
        warnings.append(f"{name}: Yahoo data is unavailable ({type(e).__name__}).")
        return None, None


# Items shown in the last-12-months column, by the name used in warnings.
SHOWN = {"revenue": "revenue", "cost_of_revenue": "cost of revenue",
         "operating_income": "operating income", "net_income": "net income",
         "eps": "earnings per share", "operating_cash_flow": "operating cash flow",
         "capex": "capex", "interest": "interest", "buybacks": "buybacks",
         "dividends": "dividends", "stock_comp": "stock compensation"}


def load(ticker, refresh=False):
    """Everything known about one company."""
    # The SEC writes share classes as BRK-B, as Yahoo does.
    cik = sec.ticker_map().get(ticker)
    if cik is None:
        raise facts.UnsupportedCompany(
            f"{ticker} is not in the SEC's list of companies. Check the spelling. "
            "Funds and most foreign companies are not supported.")
    warnings = []
    raw, facts_at, stale = sec.company_facts(cik, refresh)
    if stale:
        warnings.append(f"{ticker}: the SEC is unavailable, so filings are as of "
                        f"{datetime.fromtimestamp(facts_at):%b %d, %Y}.")
    hist, _ = _try(lambda: market.history(ticker, refresh), f"{ticker} prices", warnings)
    quote, quote_at = _try(lambda: market.quote(ticker, refresh), f"{ticker} quote", warnings)
    quote = quote or dict.fromkeys(market.FIELDS)
    if quote.get("quoteType") not in (None, "EQUITY"):
        raise facts.UnsupportedCompany(f"{ticker} is a fund or other product, not a company.")
    company = facts.Company(raw, hist["splits"] if hist else ())
    if hist is None:
        warnings.append(f"{ticker}: per-share history is not adjusted for stock splits, "
                        "because split dates come from Yahoo.")

    rows, ttm = metrics.annual_table(company), metrics.last_12_months(company)
    price = quote.get("currentPrice") or (hist["closes"][-1] if hist else None)
    outdated = [name for item, name in SHOWN.items() if item in ttm["outdated"]]
    if outdated:
        warnings.append(f"{ticker}: no 12-month figure for {', '.join(outdated)}, because the "
                        "latest quarterly report leaves it out or labels it differently.")
    if ttm["debt"] is None:
        warnings.append(f"{ticker}: no debt figure was found in its latest filing, so debt is "
                        "treated as zero. Check the balance sheet.")
    return {"ticker": ticker, "name": company.name, "company": company, "rows": rows,
            "ttm": ttm, "quote": quote, "price": price, "hist": hist,
            "value": metrics.valuation(ttm, price, quote.get("marketCap")),
            "pe_warning": metrics.pe_warning(ttm, rows),
            "pe_history": metrics.pe_history(company, rows, market.price_lookup(hist)),
            "warnings": warnings, "facts_at": facts_at, "quote_at": quote_at, "cik": cik}


def disagreements(c):
    """Figures where our calculation and Yahoo's differ by more than 5%."""
    out = []
    for name, ours, yahoo, kind in (
            ("Trailing PE", c["value"]["pe"], c["quote"].get("trailingPE"), "number"),
            ("Revenue, last 12 months", c["ttm"]["revenue"], c["quote"].get("totalRevenue"), "money"),
            ("Gross margin", c["ttm"]["gross_margin"], c["quote"].get("grossMargins"), "percent")):
        if ours and yahoo and abs(ours / yahoo - 1) > 0.05:
            out.append({"name": name, "ours": ours, "yahoo": yahoo, "kind": kind})
    return out


def suggest_peers(ticker, limit=8):
    """(suggested peers, companies too small to suggest), from the same Yahoo industry.

    Yahoo's industries mix giants with tiny companies, so anything worth less than 1% of the
    company is left out. A company missing from the list is smaller than those on it.
    """
    quote = market.quote(ticker)[0]
    if not quote.get("industryKey"):
        raise market.MarketError("Yahoo did not say which industry this company is in.")
    known = sec.ticker_map()
    companies = market.industry_companies(quote["industryKey"])
    own = max((w for t, w in companies if w and known.get(t) == known[ticker]), default=None)
    found, small, seen = [], [], {known[ticker]}   # GOOG and GOOGL are one company
    for t, weight in companies:
        if t not in known or known[t] in seen:
            continue
        seen.add(known[t])
        (small if own and weight is not None and weight < MIN_PEER_SIZE * own else found).append(t)
    return found[:limit], small


def build(ticker, refresh=False):
    main = load(ticker, refresh)
    saved = store.get_peers(ticker)
    warnings = list(main["warnings"])
    confirmed, small, no_peers = saved is not None, [], None
    if confirmed:
        if not saved:
            no_peers = "You recorded that there are no true competitors."
    else:
        try:
            saved, small = suggest_peers(ticker)
            if not saved:
                no_peers = "No true competitors found in Yahoo's industry list."
        except Exception as e:
            saved, no_peers = [], "Peers could not be suggested."
            warnings.append(f"Could not suggest peers ({type(e).__name__}). Add your own below.")

    def attempt(t):
        try:
            return load(t, refresh)
        except (facts.UnsupportedCompany, sec.SecError) as e:
            return f"{t} was left out: {e}"
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(attempt, saved))
    peers = [r for r in results if isinstance(r, dict)]
    warnings += [r for r in results if isinstance(r, str)]
    warnings += [w for p in peers for w in p["warnings"]]
    if saved and not peers:
        no_peers = "None of the listed peers could be loaded."

    try:
        sic = sec.industry_code(main["cik"], refresh)
    except sec.SecError:
        sic = {"sic": "", "description": ""}
    compared = [{"ticker": p["ticker"], "rows": p["rows"], "ev_ebit": p["value"]["ev_ebit"],
                 "pe": None if p["pe_warning"] else p["value"]["pe"]} for p in peers]
    own_pes = [h["pe"] for h in main["pe_history"]]
    scorecard = flags.evaluate(main["rows"], main["value"], compared, own_pes,
                               main["pe_warning"], confirmed, no_peers)

    accession = main["company"].latest_10k()
    return {"main": main, "peers": peers, "peer_tickers": saved, "compared": compared,
            "peers_confirmed": confirmed, "too_small": small, "no_peers": no_peers,
            "flags": flags.raised(scorecard), "scorecard": scorecard,
            "prices": price_chart(main["hist"]),
            "warnings": warnings, "disagreements": disagreements(main),
            "financial": sec.is_financial(sic["sic"]), "industry": sic["description"],
            "own_pe_median": metrics.med(own_pes),
            "peer_pe_median": metrics.med([p["pe"] for p in compared]),
            "peer_ev_ebit_median": metrics.med([p["ev_ebit"] for p in compared]),
            "peer_fcf_yield_median": metrics.med([p["value"]["fcf_yield"] for p in peers]),
            "filing_url": main["company"].filing_url(accession) if accession else None}


PERIODS = (("1 month", 1), ("1 year", 12), ("5 years", 60))


def _months_before(when, months):
    year, month = divmod(when.year * 12 + when.month - 1 - months, 12)
    return date(year, month + 1, min(when.day, monthrange(year, month + 1)[1]))


def price_chart(hist):
    """Daily closes for the last 5 years, and where each period starts within them.

    A period starts at the last close on or before its first day. If prices don't go back that
    far, it starts at the first one there is and is marked `short`.
    """
    if not hist or len(hist["closes"]) < 2:
        return None
    dates, closes = hist["dates"], hist["closes"]
    last, starts = date.fromisoformat(dates[-1]), []
    for name, months in PERIODS:
        target = _months_before(last, months).isoformat()
        starts.append((name, max(0, bisect_right(dates, target) - 1), dates[0] > target))
    first = min(i for _, i, _ in starts)
    return {"dates": dates[first:], "closes": closes[first:],
            "periods": [{"name": name, "start": i - first, "short": short,
                         "change": metrics.div(closes[-1] - closes[i], closes[i])}
                        for name, i, short in starts]}


def audit(company, year):
    """Every filing figure behind one year, with its label and a link to the filing.

    Not every one is used: debt, for example, is reported in overlapping ways.
    """
    out = []
    for item in facts.TAGS:
        f = company.annual(item, year)
        if f:
            out.append({"item": item, "fact": f, "url": company.filing_url(f.accession)})
    return out
