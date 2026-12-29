"""Turn the SEC's raw "company facts" into clean annual and 12-month figures.

Three traps are handled here:
* The `fy` field describes the filing, not the figure, so periods are identified
  by their start and end dates.
* The same year appears in several filings. The latest filing wins, because it
  carries any restatement.
* Older per-share figures are not restated for later stock splits, so they are
  adjusted by each split that took effect after the figure was filed.
"""
from dataclasses import dataclass, replace
from datetime import date, timedelta

# Labels companies use for each item, in order of preference.
TAGS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet", "SalesRevenueGoodsNet"],
    "cost_of_revenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold",
                        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "pretax_income": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ],
    "tax": ["IncomeTaxExpenseBenefit"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "interest": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities",
                            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "stock_comp": ["ShareBasedCompensation"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    "dividends": ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
    "shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    # Balance sheet
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "short_investments": ["ShortTermInvestments", "MarketableSecuritiesCurrent",
                          "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "equity": ["StockholdersEquity"],
    "minority": ["MinorityInterest"],
    "debt_long": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
    "debt_long_current": ["LongTermDebtCurrent",
                          "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "debt_short": ["ShortTermBorrowings", "CommercialPaper"],
    "debt_total": ["LongTermDebt", "DebtAndCapitalLeaseObligations"],
    "debt_current_total": ["DebtCurrent"],
}
INSTANT = {"cash", "short_investments", "equity", "minority", "debt_long",
           "debt_long_current", "debt_short", "debt_total", "debt_current_total"}
UNITS = {"eps": "USD/shares", "shares": "shares"}
ANNUAL_FORMS = {"10-K", "10-K/A", "10-KT", "10-K405"}
ALL_FORMS = ANNUAL_FORMS | {"10-Q", "10-Q/A", "10-QT"}


class UnsupportedCompany(Exception):
    pass


@dataclass(frozen=True)
class Fact:
    value: float
    end: date
    start: date | None
    tag: str
    form: str
    filed: date          # filing the value came from (the latest)
    first_filed: date    # when the period was first reported
    accession: str
    split_factor: float = 1.0

    @property
    def days(self):
        return (self.end - self.start).days + 1 if self.start else 0


def year_label(end):
    """Group years ending in January to May with the calendar year they mostly cover."""
    return (end - timedelta(days=150)).year


def split_factor(filed, splits):
    factor = 1.0
    for when, ratio in splits:
        if when > filed and ratio > 0:
            factor *= ratio
    return factor


class Company:
    def __init__(self, raw, splits=()):
        self.name = raw.get("entityName", "")
        self.cik = int(raw["cik"])
        self._gaap = raw.get("facts", {}).get("us-gaap", {})
        self.splits = [(date.fromisoformat(d), float(r)) for d, r in splits]
        self._memo = {}
        self.year_ends = self._find_year_ends()
        if not self.year_ends:
            raise UnsupportedCompany(
                f"{self.name or 'This company'} has no annual 10-K figures in US accounting "
                "format. Foreign companies, funds and ETFs are not supported.")

    def _periods(self, item):
        """{tag: {(start, end): Fact}}, with the latest filing winning."""
        if item in self._memo:
            return self._memo[item]
        out = {}
        for tag in TAGS[item]:
            rows = self._gaap.get(tag, {}).get("units", {}).get(UNITS.get(item, "USD"), [])
            periods = {}
            for r in rows:
                if r.get("form") not in ALL_FORMS or r.get("val") is None:
                    continue
                if (item in INSTANT) == ("start" in r):
                    continue
                start = date.fromisoformat(r["start"]) if "start" in r else None
                end, filed = date.fromisoformat(r["end"]), date.fromisoformat(r["filed"])
                new = Fact(r["val"], end, start, tag, r["form"], filed, filed, r["accn"])
                old = periods.get((start, end))
                if old:
                    first = min(old.first_filed, filed)
                    new = replace(new if filed >= old.filed else old, first_filed=first)
                periods[(start, end)] = new
            if item in ("eps", "shares"):
                periods = {k: self._adjust(item, f) for k, f in periods.items()}
            if periods:
                out[tag] = periods
        self._memo[item] = out
        return out

    def _adjust(self, item, fact):
        factor = split_factor(fact.filed, self.splits)
        if factor == 1:
            return fact
        value = fact.value / factor if item == "eps" else fact.value * factor
        return replace(fact, value=value, split_factor=factor)

    def _find_year_ends(self):
        ends = {}
        for item in ("net_income", "revenue", "operating_cash_flow"):
            for periods in self._periods(item).values():
                for f in periods.values():
                    if f.form in ANNUAL_FORMS and 350 <= f.days <= 380:
                        label = year_label(f.end)
                        ends[label] = max(f.end, ends.get(label, f.end))
        return dict(sorted(ends.items()))

    def annual(self, item, year):
        end = self.year_ends.get(year)
        return self._annual_at(item, end) if end else None

    def _annual_at(self, item, end):
        for periods in self._periods(item).values():
            if item in INSTANT:
                if (None, end) in periods:
                    return periods[(None, end)]
            else:
                hits = [f for f in periods.values() if f.end == end and 350 <= f.days <= 380]
                if hits:
                    return max(hits, key=lambda f: f.filed)
        return None

    def latest_balance_date(self):
        ends = [f.end for p in self._periods("equity").values() for f in p.values()]
        return max(ends, default=None)

    def balance(self, item, when):
        for periods in self._periods(item).values():
            if (None, when) in periods:
                return periods[(None, when)]
        return None

    def ttm(self, item):
        """Last 12 months: last full year + this year to date - same part of last year.

        Returns (value, end, facts used), or None. Never silently substitutes an
        older period: the end date always says what the figure covers.
        """
        last_end = max(self.year_ends.values())
        base = self._annual_at(item, last_end)
        if not base:
            return None
        near = timedelta(days=10)
        # Stay with the label used for the full year: mixing labels mixes definitions.
        for periods in [self._periods(item)[base.tag]]:
            current = [f for f in periods.values() if f.end > last_end
                       and abs(f.start - last_end - timedelta(days=1)) <= near and f.days < 350]
            if not current:
                continue
            now = max(current, key=lambda f: (f.end, f.days))
            prior = [f for f in periods.values() if abs(f.start - base.start) <= near
                     and abs(f.end - (now.end - timedelta(days=364))) <= near]
            if prior:
                before = max(prior, key=lambda f: f.filed)
                return base.value + now.value - before.value, now.end, [base, now, before]
        return base.value, base.end, [base]

    def filing_url(self, accession):
        return (f"https://www.sec.gov/Archives/edgar/data/{self.cik}/"
                f"{accession.replace('-', '')}/{accession}-index.htm")

    def latest_10k(self):
        """The filing that first reported the most recent full year."""
        end = max(self.year_ends.values())
        rows = [r for tag in TAGS["net_income"] + TAGS["revenue"]
                for r in self._gaap.get(tag, {}).get("units", {}).get("USD", [])
                if r["end"] == end.isoformat() and r.get("form") in ("10-K", "10-KT")]
        return min(rows, key=lambda r: r["filed"])["accn"] if rows else None
