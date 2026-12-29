"""Turn the SEC's raw "company facts" into clean annual and 12-month figures.

Four traps are handled here:
* The `fy` field describes the filing, not the figure, so periods are identified
  by their start and end dates.
* The same year appears in several filings. The latest filing wins, because it
  carries any restatement.
* Older per-share figures are not restated for later stock splits, so they are
  adjusted by each split that took effect after the figure was filed.
* Companies change labels, sometimes between the annual and quarterly reports.
  Two labels are only mixed if they gave the same figure wherever both appear.
"""
import re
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
    # ProfitLoss comes last because it includes the share owned by minority holders.
    "net_income": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic",
                   "ProfitLoss"],
    # InterestExpenseDebt comes last because it leaves out finance leases.
    "interest": ["InterestExpense", "InterestExpenseNonoperating", "InterestAndDebtExpense",
                 "InterestIncomeExpenseNonoperatingNet", "InterestIncomeExpenseNet",
                 "InterestExpenseDebt"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities",
                            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "stock_comp": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    "dividends": ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
    "shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    # Balance sheet
    "assets": ["Assets"],
    # Some companies count short-term investments inside "cash and cash equivalents".
    "cash_and_short": ["CashCashEquivalentsAndShortTermInvestments"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "short_investments": ["ShortTermInvestments", "MarketableSecuritiesCurrent",
                          "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "equity": ["StockholdersEquity"],
    "minority": ["MinorityInterest"],
    # Debt that already includes finance leases is kept apart from debt that doesn't.
    "debt_and_leases_long": ["LongTermDebtAndCapitalLeaseObligations"],
    "debt_and_leases_current": ["LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "debt_and_leases_total": ["DebtAndCapitalLeaseObligations"],
    "debt_long": ["LongTermDebtNoncurrent"],
    "debt_long_current": ["LongTermDebtCurrent"],
    "debt_short": ["ShortTermBorrowings", "CommercialPaper"],
    "debt_total": ["LongTermDebt"],
    "debt_current_total": ["DebtCurrent"],
    "finance_leases": ["FinanceLeaseLiability", "CapitalLeaseObligations"],
    "finance_leases_long": ["FinanceLeaseLiabilityNoncurrent",
                            "CapitalLeaseObligationsNoncurrent"],
    "finance_leases_current": ["FinanceLeaseLiabilityCurrent", "CapitalLeaseObligationsCurrent"],
    "finance_lease_payments": ["FinanceLeaseLiabilityPaymentsDue"],
    "finance_lease_future_interest": ["FinanceLeaseLiabilityUndiscountedExcessAmount"],
}
INSTANT = set(list(TAGS)[list(TAGS).index("assets"):])
# Reported as income less expense, so an expense is negative. Net income is not an expense.
INCOME_LESS_EXPENSE = {"InterestIncomeExpenseNonoperatingNet", "InterestIncomeExpenseNet"}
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
        # The SEC adds "/NEW" or a state, such as "/DE/", to tell similar names apart.
        self.name = re.sub(r"\s*/[A-Z]{2,3}/?$", "", raw.get("entityName", ""))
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
                val = r["val"]
                if tag in INCOME_LESS_EXPENSE:
                    if val >= 0:
                        continue
                    val = -val
                old = periods.get((start, end))
                if not old or filed >= old.filed:
                    periods[(start, end)] = Fact(val, end, start, tag, r["form"], filed, r["accn"])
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
        # Stay with the label used for the full year, unless another has always agreed with
        # it: mixing labels mixes definitions.
        labels = self._periods(item)
        for periods in [labels[base.tag]] + [p for tag, p in labels.items() if tag != base.tag
                                             and self._agree(p, labels[base.tag])]:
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

    @staticmethod
    def _agree(a, b):
        shared = a.keys() & b.keys()
        return bool(shared) and all(a[k].value == b[k].value for k in shared)

    def report_date(self, year):
        """When a year's results first appeared in an annual report.

        None if that was over 180 days after the year ended. A company's first
        annual report covers years from before its shares were traded.
        """
        end = self.year_ends[year]
        filed = [date.fromisoformat(r["filed"])
                 for item in ("net_income", "revenue", "operating_cash_flow", "eps")
                 for tag in TAGS[item]
                 for r in self._gaap.get(tag, {}).get("units", {}).get(UNITS.get(item, "USD"), [])
                 if r["end"] == end.isoformat() and r.get("form") in ANNUAL_FORMS]
        first = min(filed, default=None)
        return first if first and (first - end).days <= 180 else None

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
