"""Strengths and concerns. Every rule states its cutoffs, the numbers behind it, and its result."""
from .metrics import div, med

STRENGTH, CONCERN, NEITHER, UNCHECKED = "strength", "concern", "neither", "unchecked"
GROWTH_YEARS = 5


def _pct(x):
    return f"{x:.1%}"


def peer_label(tickers):
    """What a company is compared with. One or two peers are named, since a median hides them."""
    tickers = list(tickers)
    if len(tickers) == 1:
        return tickers[0]
    if len(tickers) == 2:
        return f"the midpoint of {tickers[0]} and {tickers[1]}"
    return "the peer median"


def _limit(tickers):
    return {1: " (only 1 peer)", 2: " (only 2 peers)"}.get(len(tickers), "")


def _result(name, rule, kind, numbers, title=None, peers=False):
    return {"name": name, "rule": rule, "kind": kind, "numbers": numbers,
            "title": title or name, "provisional": False, "uses_peers": peers}


def _band(value, high, low):
    """Which side of the cutoffs a value falls on: 1, -1 or 0."""
    return 1 if value > high else -1 if value < low else 0


def versus_peers(rows, peers, key):
    """[(company value, peer median, peers reporting)] for years where a peer reports."""
    out = []
    for r in rows:
        found = {p["ticker"]: row[key] for p in peers for row in p["rows"]
                 if row["year"] == r["year"] and row[key] is not None}
        if r[key] is not None and found:
            out.append((r[key], med(found.values()), list(found)))
    return out


def _history(rows, peers, key, name, no_peers):
    rule = "Strength if above peers in at least 80% of years, concern if in at most 20%"
    title = f"{name} against peers"
    if no_peers:
        return _result(title, rule, UNCHECKED, no_peers, peers=True)
    years = versus_peers(rows, peers, key)
    if len(years) < 5:
        return _result(title, rule, UNCHECKED,
                       f"Needs 5 years that a peer also reports; found {len(years)}.", peers=True)
    used = [p["ticker"] for p in peers if any(p["ticker"] in y[2] for y in years)]
    above, n = sum(a > b for a, b, _ in years), len(years)
    mine, theirs, _ = years[-1]
    numbers = f"Above in {above} of {n} years. Latest: {_pct(mine)} against {_pct(theirs)}."
    fewest = min(len(y[2]) for y in years)
    if fewest < min(3, len(used)):
        numbers += f" Some years have only {fewest} peer{'s' if fewest > 1 else ''}."
    versus = peer_label(used) + _limit(used)
    if above >= 0.8 * n:
        return _result(title, rule, STRENGTH, numbers, f"{name} consistently above {versus}", True)
    if above <= 0.2 * n:
        return _result(title, rule, CONCERN, numbers, f"{name} consistently below {versus}", True)
    return _result(title, rule, NEITHER, f"Against {versus}. {numbers}", peers=True)


def _yearly_growth(rows, end):
    """Average yearly revenue growth over the 5 years to `end`, or None."""
    revenue = {r["year"]: r["revenue"] for r in rows}
    ratio = div(revenue.get(end), revenue.get(end - GROWTH_YEARS))
    return ratio ** (1 / GROWTH_YEARS) - 1 if ratio is not None and ratio > 0 else None


def _growth(rows, peers, no_peers):
    title = "Revenue growth against peers"
    rule = ("Average yearly growth over 5 years: strength if more than 3 points above peers, "
            "concern if more than 3 below")
    if no_peers:
        return _result(title, rule, UNCHECKED, no_peers, peers=True)
    best = None
    # Peers may not have reported the latest year yet. Every company must cover the same years.
    for end in [r["year"] for r in rows[-2:]][::-1]:
        mine = _yearly_growth(rows, end)
        theirs = {p["ticker"]: g for p in peers
                  if (g := _yearly_growth(p["rows"], end)) is not None}
        if mine is not None and theirs and (best is None or len(theirs) > len(best[2])):
            best = end, mine, theirs
    if best is None:
        return _result(title, rule, UNCHECKED,
                       "Needs revenue 5 years apart for the company and a peer.", peers=True)
    end, mine, theirs = best
    versus, typical = peer_label(theirs) + _limit(theirs), med(theirs.values())
    numbers = (f"{_pct(mine)} a year against {_pct(typical)}, "
               f"{end - GROWTH_YEARS} to {end}.")
    side = _band(mine - typical, 0.03, -0.03)
    if side:
        return _result(title, rule, STRENGTH if side > 0 else CONCERN, numbers,
                       f"Revenue growing {'faster' if side > 0 else 'slower'} than {versus}", True)
    return _result(title, rule, NEITHER, f"Against {versus}. {numbers}", peers=True)


def _margin_trend(rows):
    name = "Operating margin trend"
    rule = ("Median of the first 3 years to the last 3: strength if up more than 2 points, "
            "concern if down more than 2")
    margins = [r["operating_margin"] for r in rows if r["operating_margin"] is not None]
    if len(margins) < 6:
        return _result(name, rule, UNCHECKED, f"Needs 6 years; found {len(margins)}.")
    old, new = med(margins[:3]), med(margins[-3:])
    side = _band(new - old, 0.02, -0.02)
    return _result(name, rule, (NEITHER, STRENGTH, CONCERN)[side],
                   f"{_pct(old)} in the first three years, {_pct(new)} in the last three.",
                   (None, "Operating margin has widened", "Operating margin has narrowed")[side])


def _cash_conversion(rows):
    name = "Profits turning into cash"
    rule = ("5-year free cash flow against net income: strength at 90% or more, "
            "concern below 60%")
    cash = [(r["fcf"], r["net_income"]) for r in rows[-5:]
            if r["fcf"] is not None and r["net_income"] is not None]
    if len(cash) < 5 or sum(n for _, n in cash) <= 0:
        return _result(name, rule, UNCHECKED, "Needs 5 years with a combined profit.")
    ratio = sum(f for f, _ in cash) / sum(n for _, n in cash)
    numbers = f"Free cash flow was {ratio:.0%} of net income over the last 5 years."
    if ratio >= 0.9:
        return _result(name, rule, STRENGTH, numbers, "Profits turn into cash")
    if ratio < 0.6:
        return _result(name, rule, CONCERN, numbers, "Profits are not turning into cash")
    return _result(name, rule, NEITHER, numbers)


def _debt(rows):
    name = "Debt against cash flow"
    rule = "Concern if, over 3 years, debt rose more than 10% and free cash flow fell"
    if len(rows) < 4 or None in (rows[-1]["debt"], rows[-4]["debt"],
                                 rows[-1]["fcf"], rows[-4]["fcf"]):
        return _result(name, rule, UNCHECKED, "Needs debt and free cash flow 3 years apart.")
    a, b = rows[-4], rows[-1]
    numbers = (f"Debt ${a['debt']/1e9:.1f}B to ${b['debt']/1e9:.1f}B; free cash flow "
               f"${a['fcf']/1e9:.1f}B to ${b['fcf']/1e9:.1f}B.")
    if b["debt"] > 1.1 * a["debt"] and b["fcf"] < a["fcf"]:
        return _result(name, rule, CONCERN, numbers, "Debt rising while cash flow falls")
    return _result(name, rule, NEITHER, numbers)


def _share_count(rows):
    name = "Share count"
    rule = "Diluted shares over 5 years: strength if down more than 5%, concern if up more than 5%"
    shares = [r["shares"] for r in rows if r["shares"]]
    if len(shares) < 6:
        return _result(name, rule, UNCHECKED, f"Needs 6 years; found {len(shares)}.")
    change = shares[-1] / shares[-6] - 1
    side = _band(change, 0.05, -0.05)
    return _result(name, rule, (NEITHER, CONCERN, STRENGTH)[side],
                   f"Share count changed by {change:+.1%}.",
                   (None, "Shareholders are being diluted", "Share count is shrinking")[side])


def _ratio(label, name, mine, base, versus, least, why_not, peers):
    """A valuation ratio against something. Alone it is neither a concern nor a strength."""
    rule = "Strength if more than 25% below, concern if more than 25% above"
    base = [b for b in base if b is not None and b > 0]
    if not why_not and (mine is None or mine <= 0):
        why_not = f"{label} is not available."
    if not why_not and len(base) < least:
        why_not = f"Needs {least} years; found {len(base)}." if least > 1 else \
            f"No peer has a usable {label}."
    if why_not:
        return _result(name, rule, UNCHECKED, why_not, peers=peers)
    typical = med(base)
    side = _band(mine, 1.25 * typical, 0.75 * typical)
    numbers = f"{label} of {mine:.1f} against {typical:.1f}."
    if side:
        return _result(name, rule, CONCERN if side > 0 else STRENGTH, numbers,
                       f"{label} is {'high' if side > 0 else 'low'} against {versus}", peers)
    return _result(name, rule, NEITHER, f"Against {versus}. {numbers}", peers=peers)


def _peer_ratio(label, key, mine, peers, why_not):
    usable = {p["ticker"]: p[key] for p in peers if p[key] is not None and p[key] > 0}
    return _ratio(label, f"{label} against peers", mine, usable.values(),
                  peer_label(usable) + _limit(usable), 1, why_not, True)


def evaluate(rows, value, peers, own_pes, pe_warning=None, confirmed=True, no_peers=None):
    """The scorecard: one result per rule, whether or not it raised a flag.

    peers: [{"ticker", "rows", "pe", "ev_ebit"}], with pe None where PE misleads.
    confirmed: False while the peers are only suggestions, which makes their flags provisional.
    no_peers: why there are no peers to compare with.
    """
    if not peers:
        no_peers = no_peers or "There are no peers to compare with."
    misleading = f"PE is misleading. {pe_warning}" if pe_warning else None
    results = [
        _history(rows, peers, "roic", "Return on invested capital", no_peers),
        _history(rows, peers, "operating_margin", "Operating margin", no_peers),
        _growth(rows, peers, no_peers),
        _margin_trend(rows),
        _cash_conversion(rows),
        _debt(rows),
        _share_count(rows),
        _peer_ratio("PE", "pe", value["pe"], peers, misleading or no_peers),
        _ratio("PE", "PE against its own history", value["pe"], own_pes, "its own history", 5,
               misleading, False),
        _peer_ratio("EV/EBIT", "ev_ebit", value["ev_ebit"], peers, no_peers),
    ]
    for r in results:
        r["provisional"] = r["uses_peers"] and not confirmed and r["kind"] != UNCHECKED
    return results


def raised(results):
    """The flags: results that are a strength or a concern."""
    return [r for r in results if r["kind"] in (STRENGTH, CONCERN)]
