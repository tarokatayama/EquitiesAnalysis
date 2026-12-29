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


def _finance_leases(get):
    """What is owed on finance leases, or None. Companies disclose it in different ways."""
    total = value(get("finance_leases"))
    if total is None and get("finance_leases_long"):
        total = value(get("finance_leases_long")) + (value(get("finance_leases_current")) or 0)
    if total is None:
        total = sub(value(get("finance_lease_payments")),
                    value(get("finance_lease_future_interest")))
    return total


def _debt(get):
    """Total borrowings and finance leases, excluding operating leases.

    None if nothing is reported.
    """
    current, short = value(get("debt_long_current")), value(get("debt_short"))
    current_total = value(get("debt_current_total"))

    def with_current(long, current):
        near = current_total if current_total is not None else (current or 0) + (short or 0)
        return long + near
    long = value(get("debt_and_leases_long"))
    if long is not None:
        both = value(get("debt_and_leases_current"))
        return with_current(long, current if both is None else both)
    total = value(get("debt_and_leases_total"))
    if total is not None:
        return total + (short or 0)

    leases = _finance_leases(get)
    long, total = value(get("debt_long")), value(get("debt_total"))
    if long is not None:
        debt = with_current(long, current)
    elif total is not None:
        debt = total + (short or 0)
    else:
        debt = max((x for x in (current_total, current, short) if x is not None), default=None)
    return leases if debt is None else debt + (leases or 0)


def _balance(get):
    if not get("assets"):
        # No balance sheet for this date, so a missing debt figure doesn't mean no debt.
        return {"cash": None, "debt": None, "equity": None, "minority": 0}
    cash = value(get("cash_and_short"))
    if cash is None:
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


def _set_gross_profit(m, company):
    """Use the company's own gross profit only if it still reports one.

    A stray figure from one old year may be defined differently, for example
    without membership fees, and would look like a jump in margin.
    """
    calculated = sub(m["revenue"], m["cost_of_revenue"])
    reports_it = company.annual("gross_profit", max(company.year_ends)) is not None
    if m["gross_profit"] is None or (calculated is not None and not reports_it):
        m["gross_profit"] = calculated


def _flows(company, year):
    m = {k: value(company.annual(k, year)) for k in FLOWS + ["cost_of_revenue"]}
    _set_gross_profit(m, company)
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
    got = {k: company.ttm(k) for k in FLOWS + ["cost_of_revenue"] if k != "shares"}
    end = max((g[1] for g in got.values() if g), default=None)
    # Mixing periods would corrupt every ratio, so an older figure is left out and named.
    m = {k: g[0] if g and g[1] == end else None for k, g in got.items()}
    m["shares"] = None
    m["end"], m["outdated"] = end, [k for k, g in got.items() if g and g[1] != end]
    _set_gross_profit(m, company)

    when = company.latest_balance_date()
    year_end = max(company.year_ends.values())
    m["leases_date"] = None

    def latest(item):
        if item.startswith("finance_lease") and m["leases_date"]:
            return company.balance(item, year_end)
        return company.balance(item, when)
    if (when and when > year_end and _finance_leases(latest) is None
            and not latest("debt_and_leases_long") and not latest("debt_and_leases_total")
            and _finance_leases(lambda item: company.balance(item, year_end)) is not None):
        # Many companies only disclose finance leases once a year.
        m["leases_date"] = year_end
    m.update(_balance(latest) if when else dict(cash=None, debt=None, equity=None, minority=0))
    _ratios(m)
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
        reported = company.report_date(r["year"])
        price = price_on(reported) if eps and reported else None
        out.append({"year": r["year"], "pe": div(price, eps.value if eps else None)})
    return out


def med(values):
    values = [v for v in values if v is not None]
    return median(values) if values else None
