import pytest
from fake import raw_company
from equities import flags, metrics
from equities.facts import Company


def test_ratios_match_hand_calculation():
    row = metrics.annual_table(Company(raw_company()))[-1]
    assert row["gross_margin"] == pytest.approx(0.25)
    assert row["operating_margin"] == pytest.approx(0.05)
    assert row["revenue_growth"] == pytest.approx(0.06)
    assert row["fcf"] == pytest.approx(row["revenue"] * 0.045)
    assert row["debt"] == pytest.approx(row["revenue"] * 0.06)
    # invested capital is 10% + 6% - 4% = 12% of revenue, averaged over two years
    average = 0.12 * (1 + 1 / 1.06) / 2
    assert row["roic"] == pytest.approx(0.05 * 0.75 / average)


def test_table_has_ten_years_and_growth_for_the_first():
    rows = metrics.annual_table(Company(raw_company()))
    assert len(rows) == 10 and rows[0]["revenue_growth"] is not None


def test_missing_input_is_blank_not_zero():
    raw = raw_company()
    del raw["facts"]["us-gaap"]["PaymentsToAcquirePropertyPlantAndEquipment"]
    row = metrics.annual_table(Company(raw))[-1]
    assert row["capex"] is None and row["fcf"] is None and row["fcf_to_net_income"] is None


def test_debt_is_not_counted_twice():
    from types import SimpleNamespace as F
    have = {"debt_long": 50, "debt_long_current": 10, "debt_current_total": 15, "debt_total": 60}
    assert metrics._debt(lambda k: F(value=have[k]) if k in have else None) == 65
    assert metrics._debt(lambda k: None) is None


def debt(**have):
    from types import SimpleNamespace as F
    return metrics._debt(lambda k: F(value=have[k]) if k in have else None)


def test_finance_leases_are_added_when_the_debt_label_leaves_them_out():
    assert debt(debt_long=50, debt_long_current=10, finance_leases=7) == 67
    assert debt(debt_long=50, finance_leases_long=5, finance_leases_current=2) == 57
    assert debt(debt_long=50, finance_lease_payments=9, finance_lease_future_interest=3) == 56
    assert debt(debt_total=60, debt_short=4, finance_leases=7) == 71
    assert debt(finance_leases=7) == 7


def test_finance_leases_are_not_added_twice():
    assert debt(debt_and_leases_long=57, debt_and_leases_current=12, debt_long=50,
                debt_long_current=10, finance_leases=9) == 69
    # The current part may carry the plain label although it includes leases.
    assert debt(debt_and_leases_long=57, debt_long_current=12, finance_leases=9) == 69
    assert debt(debt_and_leases_total=69, finance_leases=9) == 69


def add(raw, tag, rows, unit="USD"):
    """rows: (value, start or None, end, form, filed)"""
    raw["facts"]["us-gaap"][tag] = {"units": {unit: [
        {"val": v, "end": end, "form": form, "filed": filed, "accn": "x",
         **({"start": start} if start else {})} for v, start, end, form, filed in rows]}}


def test_finance_leases_missing_from_the_quarter_come_from_the_last_year_end():
    raw = raw_company()
    before = metrics.last_12_months(Company(raw))
    assert before["leases_date"] is None
    add(raw, "FinanceLeaseLiability", [(5e8, None, "2025-08-31", "10-K", "2025-10-10")])
    after = metrics.last_12_months(Company(raw))
    assert after["leases_date"].isoformat() == "2025-08-31"
    assert after["debt"] == pytest.approx(before["debt"] + 5e8)


def test_short_investments_inside_cash_are_not_counted_twice():
    raw = raw_company()
    year = ("2025-08-31", "10-K", "2025-10-10")
    add(raw, "ShortTermInvestments", [(3e8, None, *year)])
    cash = Company(raw).annual("cash", 2025).value
    assert metrics.annual_table(Company(raw))[-1]["cash"] == pytest.approx(cash + 3e8)
    add(raw, "CashCashEquivalentsAndShortTermInvestments", [(cash, None, *year)])
    assert metrics.annual_table(Company(raw))[-1]["cash"] == pytest.approx(cash)


def test_stray_gross_profit_from_an_old_year_is_ignored():
    raw = raw_company()
    add(raw, "GrossProfit", [(1.0, "2018-09-01", "2019-08-31", "10-K", "2019-10-10")])
    rows = metrics.annual_table(Company(raw))
    assert all(r["gross_margin"] == pytest.approx(0.25) for r in rows)


def test_reported_gross_profit_is_used_while_the_company_reports_it():
    raw = raw_company(quarters=False)
    add(raw, "GrossProfit", [(3e9, "2024-09-01", "2025-08-31", "10-K", "2025-10-10")])
    assert metrics.annual_table(Company(raw))[-1]["gross_profit"] == 3e9
    assert metrics.last_12_months(Company(raw))["gross_profit"] == 3e9


def test_missing_balance_sheet_is_unknown_not_debt_free():
    raw = raw_company(years=range(2022, 2026))
    for tag in ("Assets", "LongTermDebtNoncurrent", "LongTermDebtCurrent"):
        rows = raw["facts"]["us-gaap"][tag]["units"]["USD"]
        rows[:] = [r for r in rows if r["end"] != "2022-08-31"]
    first, second = metrics.annual_table(Company(raw))[:2]
    assert first["debt"] is first["net_debt"] is first["roic"] is None
    # The next year's ROIC uses its own year-end capital: 5% * 75% / 12%.
    assert second["roic"] == pytest.approx(0.05 * 0.75 / 0.12)


def test_outdated_item_is_left_out_of_the_last_12_months():
    raw = raw_company()
    rows = raw["facts"]["us-gaap"]["PaymentsOfDividendsCommonStock"]["units"]["USD"]
    rows[:] = [r for r in rows if r["form"] == "10-K"]
    ttm = metrics.last_12_months(Company(raw))
    assert ttm["dividends"] is None and ttm["outdated"] == ["dividends"]
    assert ttm["revenue"] is not None


def test_no_historical_pe_for_years_before_the_first_annual_report():
    raw = raw_company(years=range(2021, 2026))
    for units in raw["facts"]["us-gaap"].values():
        for rows in units["units"].values():
            for r in rows:   # 2021 and 2022 first appear in the report for 2023
                if r["end"] in ("2021-08-31", "2022-08-31"):
                    r["filed"] = "2023-10-10"
    c = Company(raw)
    pes = metrics.pe_history(c, metrics.annual_table(c), lambda when: 50.0)
    assert [p["pe"] is None for p in pes] == [True, True, False, False, False]


def test_valuation():
    ttm = metrics.last_12_months(Company(raw_company()))
    v = metrics.valuation(ttm, 90.0, 9e9)
    assert not ttm["outdated"]
    assert v["pe"] == pytest.approx(90 / ttm["eps"])
    assert v["ev"] == pytest.approx(9e9 + ttm["debt"] - ttm["cash"])
    assert v["fcf_yield"] == pytest.approx(ttm["fcf"] / 9e9)


@pytest.mark.parametrize("eps,margin,words", [
    (-1, -0.02, "lost money"), (3, 0.10, "unusually high"), (1, 0.01, "unusually low"), (2, 0.05, None)])
def test_pe_warning(eps, margin, words):
    warning = metrics.pe_warning({"eps": eps, "net_margin": margin}, [{"net_margin": 0.05}] * 8)
    assert (words in warning) if words else warning is None


def test_losses_give_no_pe():
    ttm = metrics.last_12_months(Company(raw_company(margin=-0.05)))
    assert metrics.valuation(ttm, 50.0, 5e9)["pe"] is None


def table(margin, **k):
    return metrics.annual_table(Company(raw_company(margin=margin, **k)))


def peer(ticker, margin, pe=20.0, ev_ebit=10.0, **k):
    return {"ticker": ticker, "rows": table(margin, **k), "pe": pe, "ev_ebit": ev_ebit}


def score(rows=None, value=None, peers=(), own_pes=(30.0,) * 10, **k):
    got = flags.evaluate(rows or table(0.08), value or {"pe": 40.0, "ev_ebit": 10.0},
                         list(peers), own_pes, **k)
    return {r["name"]: r for r in got}


THREE = [peer("AAA", 0.03), peer("BBB", 0.04), peer("CCC", 0.02)]


def test_flags_against_peers():
    got = score(peers=THREE)
    titles = {r["title"]: r["kind"] for r in flags.raised(got.values())}
    assert titles["Return on invested capital consistently above the peer median"] == "strength"
    assert titles["PE is high against the peer median"] == "concern"
    assert titles["PE is high against its own history"] == "concern"
    assert all(r["rule"] and r["numbers"] for r in got.values())
    assert got["EV/EBIT against peers"]["kind"] == "neither"


def test_every_rule_is_listed_even_without_data():
    rows = metrics.annual_table(Company(raw_company(years=range(2024, 2026))))
    got = score(rows, {"pe": None, "ev_ebit": None}, own_pes=[], no_peers="None exist.")
    assert len(got) == len(score(peers=THREE)) == 10
    assert {r["kind"] for r in got.values()} == {"unchecked"}
    assert got["Operating margin against peers"]["numbers"] == "None exist."


def test_one_or_two_peers_are_enough_and_named():
    one, two = score(peers=THREE[:1]), score(peers=THREE[:2])
    name = "Operating margin against peers"
    assert one[name]["title"] == "Operating margin consistently above AAA (only 1 peer)"
    assert two[name]["title"].endswith("above the midpoint of AAA and BBB (only 2 peers)")
    assert one["PE against peers"]["title"] == "PE is high against AAA (only 1 peer)"


def test_years_with_fewer_peers_are_mentioned():
    late = [peer(t, 0.03, years=range(2020, 2026)) for t in ("BBB", "CCC")]
    got = score(peers=[peer("AAA", 0.03), *late])
    assert "Some years have only 1 peer." in got["Operating margin against peers"]["numbers"]


def test_only_flags_that_use_suggested_peers_are_provisional():
    got = score(peers=THREE, confirmed=False)
    assert got["PE against peers"]["provisional"]
    assert not got["PE against its own history"]["provisional"]
    assert not any(r["provisional"] for r in score(peers=THREE).values())


def test_misleading_pe_leaves_ev_ebit_in_place():
    got = score(peers=THREE, value={"pe": 40.0, "ev_ebit": 13.0}, pe_warning="Peak profits.")
    for name in ("PE against peers", "PE against its own history"):
        assert got[name]["kind"] == "unchecked" and "Peak profits." in got[name]["numbers"]
    assert got["EV/EBIT against peers"]["kind"] == "concern"
    cheap = score(peers=THREE, value={"pe": 40.0, "ev_ebit": 7.0})
    assert cheap["EV/EBIT against peers"]["kind"] == "strength"


def growing(rate, last=2025):
    return [{**r, "revenue": 100 * (1 + rate) ** (r["year"] - 2015)}
            for r in table(0.05) if r["year"] <= last]


@pytest.mark.parametrize("rate, kind", [(0.10, "strength"), (0.02, "concern"), (0.08, "neither")])
def test_growth_against_peers(rate, kind):
    peers = [{**p, "rows": growing(0.06)} for p in THREE]
    assert score(growing(rate), peers=peers)["Revenue growth against peers"]["kind"] == kind


def test_growth_uses_the_same_years_for_everyone():
    peers = [{**p, "rows": growing(0.06, last=2024)} for p in THREE]
    got = score(growing(0.10), peers=peers)["Revenue growth against peers"]
    assert got["numbers"] == "10.0% a year against 6.0%, 2019 to 2024."
