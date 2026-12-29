"""Ratios calculated from filing figures. A missing input gives None, never zero,
unless the item is one that companies leave out when it is zero."""
from statistics import median

FLOWS = ["revenue", "gross_profit", "operating_income", "pretax_income", "tax", "net_income",
         "interest", "operating_cash_flow", "capex", "stock_comp", "buybacks", "dividends",
         "eps", "shares"]


def div(a, b):
    """a / b, or None when that would be meaningless."""
    return None if a is None or b is None or b <= 0 else a / b


def sub(a, b):
    return None if a is None or b is None else a - b


def value(fact):
    return fact.value if fact else None


def _debt(get):
    """Total borrowings, excluding operating leases. None if nothing is reported."""
    long, current = value(get("debt_long")), value(get("debt_long_current"))
    short, total = value(get("debt_short")), value(get("debt_total"))
    current_total = value(get("debt_current_total"))
    if long is not None:
        near = current_total if current_total is not None else (current or 0) + (short or 0)
        return long + near
    if total is not None:
        return total + (short or 0)
    parts = [x for x in (current_total, current, short) if x is not None]
    return max(parts) if parts else None


def _balance(get):
    cash = value(get("cash"))
    if cash is not None:
        cash += value(get("short_investments")) or 0
    return {"cash": cash, "debt": _debt(get), "equity": value(get("equity")),
            "minority": value(get("minority")) or 0}


def _invested(b):
    if b["equity"] is None or b["cash"] is None:
        return None
    return b["equity"] + b["minority"] + (b["debt"] or 0) - b["cash"]


def _ratios(m):
    m["fcf"] = sub(m["operating_cash_flow"], m["capex"])
    m["gross_margin"] = div(m["gross_profit"], m["revenue"])
    m["operating_margin"] = div(m["operating_income"], m["revenue"])
    m["net_margin"] = div(m["net_income"], m["revenue"])
    m["capex_to_revenue"] = div(m["capex"], m["revenue"])
    m["capex_to_ocf"] = div(m["capex"], m["operating_cash_flow"])
    m["fcf_to_net_income"] = div(m["fcf"], m["net_income"])
    m["stock_comp_to_revenue"] = div(m["stock_comp"], m["revenue"])
    m["net_debt"] = sub(m["debt"] or 0, m["cash"])
    m["interest_cover"] = div(m["operating_income"], m["interest"])
    return m


def _flows(company, year):
    m = {k: value(company.annual(k, year)) for k in FLOWS}
    if m["gross_profit"] is None:
        m["gross_profit"] = sub(m["revenue"], value(company.annual("cost_of_revenue", year)))
    return m


def annual_table(company, years=10):
    """One dict per year, oldest first, with growth and ROIC filled in."""
    wanted = list(company.year_ends)[-(years + 1):]   # one extra for growth and averages
    rows, previous = [], None
    for y in wanted:
        m = {"year": y, "end": company.year_ends[y], **_flows(company, y),
             **_balance(lambda item: company.annual(item, y))}
        _ratios(m)
        prev = previous if previous and previous["year"] == y - 1 else None
        for k in ("revenue", "eps"):
            ratio = div(m[k], prev[k]) if prev else None
            m[k + "_growth"] = ratio - 1 if ratio is not None else None
        m["roic"] = _roic(m, prev)
        rows.append(m)
        previous = m
    return rows[-years:]


def _roic(m, prev):
    """After-tax operating profit / average invested capital.

    Invested capital = equity + minority interests + debt - cash and short-term
    investments. Operating leases are left out in every year, because companies
    only began reporting them on the balance sheet around 2019.
    """
    now, before = _invested(m), _invested(prev) if prev else None
    if m["operating_income"] is None or now is None:
        return None
    capital = (now + before) / 2 if before is not None else now
    rate = div(m["tax"], m["pretax_income"])
    rate = 0.21 if rate is None else min(max(rate, 0), 0.5)
    return div(m["operating_income"] * (1 - rate), capital)


def last_12_months(company):
    """Flows for the last 12 months plus the latest balance sheet."""
    m, ends = {}, set()
    for k in FLOWS + ["cost_of_revenue"]:
        got = None if k == "shares" else company.ttm(k)
        m[k] = got[0] if got else None
        if got and k in ("revenue", "net_income", "operating_income", "eps",
                         "operating_cash_flow", "capex"):
            ends.add(got[1])
    if m["gross_profit"] is None:
        m["gross_profit"] = sub(m["revenue"], m["cost_of_revenue"])
    when = company.latest_balance_date()
    m.update(_balance(lambda item: company.balance(item, when)) if when else
             dict(cash=None, debt=None, equity=None, minority=0))
    _ratios(m)
    m["end"] = max(ends) if ends else None
    # Mixing periods would corrupt every ratio, so say so rather than hide it.
    m["mixed_periods"] = len(ends) > 1
    m["balance_date"] = when
    # Year-on-year measures belong to full years only.
    m.update(revenue_growth=None, eps_growth=None, roic=None)
    return m


def valuation(ttm, price, market_cap):
    ev = None
    if market_cap is not None and ttm["cash"] is not None:
        ev = market_cap + (ttm["debt"] or 0) + ttm["minority"] - ttm["cash"]
    return {"pe": div(price, ttm["eps"]), "ev": ev,
            "ev_ebit": div(ev, ttm["operating_income"]),
            "fcf_yield": div(ttm["fcf"], market_cap)}


def pe_warning(ttm, rows):
    """Why PE misleads for this company right now, or None."""
    if ttm["eps"] is None:
        return "Earnings per share are not available."
    if ttm["eps"] <= 0:
        return "The company lost money over the last 12 months, so PE has no meaning."
    margins = [r["net_margin"] for r in rows if r["net_margin"] is not None]
    if len(margins) < 5 or ttm["net_margin"] is None:
        return None
    usual = median(margins)
    if usual > 0 and ttm["net_margin"] > 1.75 * usual:
        return (f"Profits look unusually high: net margin is {ttm['net_margin']:.1%} against a "
                f"typical {usual:.1%}. PE may look cheap only because earnings are at a peak.")
    if usual > 0 and ttm["net_margin"] < 0.5 * usual:
        return (f"Profits look unusually low: net margin is {ttm['net_margin']:.1%} against a "
                f"typical {usual:.1%}. PE may look expensive only because earnings are depressed.")
    return None


def pe_history(company, rows, price_on):
    """PE on the day each annual report came out, when investors first knew the earnings."""
    out = []
    for r in rows:
        eps = company.annual("eps", r["year"])
        price = price_on(eps.first_filed) if eps else None
        out.append({"year": r["year"], "pe": div(price, eps.value if eps else None)})
    return out


def med(values):
    values = [v for v in values if v is not None]
    return median(values) if values else None
