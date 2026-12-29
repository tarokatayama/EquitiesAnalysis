"""Invented companies in the SEC's data format. None of these figures are real."""
from datetime import date, timedelta


def raw_company(name="Example Stores", cik=1, scale=1.0, margin=0.05, years=range(2013, 2026),
                quarters=True):
    facts, n = {}, [0]

    def add(tag, val, start, end, form, filed, unit="USD"):
        row = {"end": end.isoformat(), "val": val, "form": form, "filed": filed.isoformat(),
               "accn": f"0000000001-{filed:%y}-{filed.toordinal() % 1000000:06d}",
               "fy": filed.year, "fp": "FY" if form == "10-K" else "Q1"}
        if start:
            row["start"] = start.isoformat()
        facts.setdefault(tag, {"units": {}})["units"].setdefault(unit, []).append(row)

    def period(rev, start, end, form, filed):
        ebit = rev * margin
        for tag, v in {
            "Revenues": rev, "CostOfRevenue": rev * 0.75, "OperatingIncomeLoss": ebit,
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": ebit * 0.95,
            "IncomeTaxExpenseBenefit": ebit * 0.95 * 0.25, "NetIncomeLoss": ebit * 0.95 * 0.75,
            "InterestExpense": ebit * 0.05, "NetCashProvidedByUsedInOperatingActivities": ebit * 1.4,
            "PaymentsToAcquirePropertyPlantAndEquipment": ebit * 0.5,
            "ShareBasedCompensation": rev * 0.003, "PaymentsForRepurchaseOfCommonStock": ebit * 0.2,
            "PaymentsOfDividendsCommonStock": ebit * 0.2}.items():
            add(tag, v, start, end, form, filed)
        add("EarningsPerShareDiluted", ebit * 0.95 * 0.75 / 1e8, start, end, form, filed, "USD/shares")
        add("WeightedAverageNumberOfDilutedSharesOutstanding", 1e8, start, end, form, filed, "shares")

    def balance(rev, end, form, filed):
        for tag, v in {"Assets": rev * .3, "CashAndCashEquivalentsAtCarryingValue": rev * .04, "StockholdersEquity": rev * .1,
                       "LongTermDebtNoncurrent": rev * .05, "LongTermDebtCurrent": rev * .01}.items():
            add(tag, v, None, end, form, filed)

    for y in years:
        end, filed = date(y, 8, 31), date(y, 10, 10)
        rev = 1e10 * scale * 1.06 ** (y - 2013)
        period(rev, date(y - 1, 9, 1), end, "10-K", filed)
        balance(rev, end, "10-K", filed)
    if quarters:
        y = max(years)
        for q_year, rev in ((y - 1, 2.0e9), (y, 2.5e9)):
            end = date(q_year, 11, 30)
            for filed_year in ((y - 1, y) if q_year == y - 1 else (y,)):
                period(rev * scale, date(q_year, 9, 1), end, "10-Q", date(filed_year, 12, 20))
        balance(1e10 * scale * 1.06 ** (y - 2013), date(y, 11, 30), "10-Q", date(y, 12, 20))
    return {"cik": cik, "entityName": name, "facts": {"us-gaap": facts}}


def raw_prices(start=2012, base=40.0, splits=()):
    day, out = date(start, 1, 2), {"dates": [], "closes": [], "splits": list(splits)}
    while day <= date(2025, 12, 24):
        if day.weekday() < 5:
            out["dates"].append(day.isoformat())
            out["closes"].append(round(base * 1.08 ** ((day - date(start, 1, 2)).days / 365), 2))
        day += timedelta(days=1)
    return out
