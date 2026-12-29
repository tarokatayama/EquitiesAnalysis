"""Assemble one report. Yahoo problems degrade it; filing problems stop it."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import facts, flags, market, metrics, sec, store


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
            "ttm": ttm, "quote": quote, "price": price,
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
    """The largest US-listed companies in the same Yahoo industry."""
    quote = market.quote(ticker)[0]
    if not quote.get("industryKey"):
        return []
    known = sec.ticker_map()
    found = [t for t in market.industry_companies(quote["industryKey"])
             if t != ticker and t in known]
    return found[:limit]


def build(ticker, refresh=False):
    main = load(ticker, refresh)
    saved = store.get_peers(ticker)
    warnings = list(main["warnings"])
    peers_suggested = saved is None
    if saved is None:
        try:
            saved = suggest_peers(ticker)
        except Exception as e:
            saved = []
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

    try:
        sic = sec.industry_code(main["cik"], refresh)
    except sec.SecError:
        sic = {"sic": "", "description": ""}
    peer_pes = [p["value"]["pe"] for p in peers if not p["pe_warning"]]
    own_pes = [h["pe"] for h in main["pe_history"]]
    found, unchecked = flags.evaluate(
        main["rows"], main["ttm"], main["value"], [p["rows"] for p in peers],
        peer_pes, own_pes)
    if main["pe_warning"]:
        found = [f for f in found if not f["title"].startswith("PE is")]

    accession = main["company"].latest_10k()
    return {"main": main, "peers": peers, "peer_tickers": saved,
            "peers_suggested": peers_suggested, "flags": found, "unchecked": unchecked,
            "warnings": warnings, "disagreements": disagreements(main),
            "financial": sec.is_financial(sic["sic"]), "industry": sic["description"],
            "own_pe_median": metrics.med(own_pes), "peer_pe_median": metrics.med(peer_pes),
            "peer_ev_ebit_median": metrics.med([p["value"]["ev_ebit"] for p in peers]),
            "peer_fcf_yield_median": metrics.med([p["value"]["fcf_yield"] for p in peers]),
            "filing_url": main["company"].filing_url(accession) if accession else None}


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
