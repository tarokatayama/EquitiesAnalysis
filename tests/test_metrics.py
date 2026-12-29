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


def test_valuation():
    ttm = metrics.last_12_months(Company(raw_company()))
    v = metrics.valuation(ttm, 90.0, 9e9)
    assert not ttm["mixed_periods"]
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


def test_flags_against_peers():
    def table(m):
        return metrics.annual_table(Company(raw_company(margin=m)))
    c = Company(raw_company(margin=0.08))
    found, _ = flags.evaluate(table(0.08), metrics.last_12_months(c), {"pe": 40.0},
                              [table(0.03), table(0.04)], [20.0, 22.0], [30.0] * 10)
    titles = {f["title"]: f["kind"] for f in found}
    assert titles["Return on invested capital consistently above peers"] == "strength"
    assert titles["PE is high against the peer median"] == "concern"
    assert titles["PE is high against its own history"] == "concern"
    assert all(f["rule"] and f["numbers"] for f in found)


def test_rules_without_data_are_listed_not_passed():
    c = Company(raw_company(years=range(2024, 2026)))
    _, unchecked = flags.evaluate(metrics.annual_table(c), metrics.last_12_months(c),
                                  {"pe": 20.0}, [], [], [])
    assert len(unchecked) >= 6
