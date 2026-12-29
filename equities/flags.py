"""Strengths and concerns. Every flag states its rule and the numbers behind it."""
from .metrics import med


def _pct(x):
    return f"{x:.1%}"


def _flag(kind, title, rule, numbers):
    return {"kind": kind, "title": title, "rule": rule, "numbers": numbers}


def _versus_peers(rows, peer_rows, key):
    """[(company value, peer median)] for years where at least 2 peers report."""
    out = []
    for r in rows:
        peers = [p[key] for table in peer_rows for p in table
                 if p["year"] == r["year"] and p[key] is not None]
        if r[key] is not None and len(peers) >= 2:
            out.append((r[key], med(peers)))
    return out


def evaluate(rows, ttm, value, peer_rows, peer_pes, own_pes):
    """Return (flags, rules that lacked the data to be checked)."""
    flags, unchecked = [], []

    for key, name in (("roic", "Return on invested capital"),
                      ("operating_margin", "Operating margin")):
        pairs = _versus_peers(rows, peer_rows, key)
        if len(pairs) < 5:
            unchecked.append(f"{name} against peers (needs 5 years and 2 peers)")
            continue
        above, n = sum(a > b for a, b in pairs), len(pairs)
        numbers = (f"Above in {above} of {n} years. "
                   f"Latest: {_pct(pairs[-1][0])} against {_pct(pairs[-1][1])}.")
        if above >= 0.8 * n:
            flags.append(_flag("strength", f"{name} consistently above peers",
                               "Above the peer median in at least 80% of years", numbers))
        elif above <= 0.2 * n:
            flags.append(_flag("concern", f"{name} consistently below peers",
                               "Above the peer median in at most 20% of years", numbers))

    margins = [r["operating_margin"] for r in rows if r["operating_margin"] is not None]
    if len(margins) >= 6:
        old, new = med(margins[:3]), med(margins[-3:])
        numbers = f"{_pct(old)} in the first three years, {_pct(new)} in the last three."
        rule = "Median operating margin moved by more than 2 points, first 3 years to last 3"
        if new - old > 0.02:
            flags.append(_flag("strength", "Operating margin has widened", rule, numbers))
        elif old - new > 0.02:
            flags.append(_flag("concern", "Operating margin has narrowed", rule, numbers))
    else:
        unchecked.append("Margin trend (needs 6 years)")

    recent = rows[-5:]
    cash = [(r["fcf"], r["net_income"]) for r in recent
            if r["fcf"] is not None and r["net_income"] is not None]
    if len(cash) == 5 and sum(n for _, n in cash) > 0:
        ratio = sum(f for f, _ in cash) / sum(n for _, n in cash)
        numbers = f"Free cash flow was {ratio:.0%} of net income over the last 5 years."
        if ratio >= 0.9:
            flags.append(_flag("strength", "Profits turn into cash",
                               "5-year free cash flow is at least 90% of net income", numbers))
        elif ratio < 0.6:
            flags.append(_flag("concern", "Profits are not turning into cash",
                               "5-year free cash flow is below 60% of net income", numbers))
    else:
        unchecked.append("Cash conversion (needs 5 years with a combined profit)")

    if len(rows) >= 4 and None not in (rows[-1]["debt"], rows[-4]["debt"],
                                       rows[-1]["fcf"], rows[-4]["fcf"]):
        a, b = rows[-4], rows[-1]
        if b["debt"] > 1.1 * a["debt"] and b["fcf"] < a["fcf"]:
            flags.append(_flag("concern", "Debt rising while cash flow falls",
                               "Over 3 years, debt up more than 10% and free cash flow down",
                               f"Debt ${a['debt']/1e9:.1f}B to ${b['debt']/1e9:.1f}B; free cash "
                               f"flow ${a['fcf']/1e9:.1f}B to ${b['fcf']/1e9:.1f}B."))
    else:
        unchecked.append("Debt against cash flow (needs 4 years)")

    if ttm["interest_cover"] is not None and ttm["interest_cover"] < 3:
        flags.append(_flag("concern", "Thin interest coverage",
                           "Operating income below 3 times interest expense",
                           f"{ttm['interest_cover']:.1f} times over the last 12 months."))

    shares = [r["shares"] for r in rows if r["shares"]]
    if len(shares) >= 6:
        change = shares[-1] / shares[-6] - 1
        rule = "Diluted share count moved by more than 5% over 5 years"
        numbers = f"Share count changed by {change:+.1%}."
        if change < -0.05:
            flags.append(_flag("strength", "Share count is shrinking", rule, numbers))
        elif change > 0.05:
            flags.append(_flag("concern", "Shareholders are being diluted", rule, numbers))
    else:
        unchecked.append("Share count trend (needs 6 years)")

    # Valuation is only a concern or a strength relative to something.
    for base, name, least in ((peer_pes, "the peer median", 2),
                              (own_pes, "its own history", 5)):
        base = [p for p in base if p is not None]
        if value["pe"] is None or len(base) < least:
            unchecked.append(f"PE against {name}")
            continue
        typical = med(base)
        numbers = f"PE of {value['pe']:.1f} against {typical:.1f}."
        if value["pe"] > 1.25 * typical:
            flags.append(_flag("concern", f"PE is high against {name}",
                               "More than 25% above", numbers))
        elif value["pe"] < 0.75 * typical:
            flags.append(_flag("strength", f"PE is low against {name}",
                               "More than 25% below", numbers))
    return flags, unchecked
