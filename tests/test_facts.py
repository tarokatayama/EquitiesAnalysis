from datetime import date

import pytest
from fake import raw_company
from equities.facts import Company, UnsupportedCompany, year_label


def rows(raw, tag, unit="USD"):
    return raw["facts"]["us-gaap"][tag]["units"][unit]


def test_restated_figure_wins_and_first_filing_date_is_kept():
    raw = raw_company()
    old = next(r for r in rows(raw, "Revenues") if r["end"] == "2020-08-31")
    rows(raw, "Revenues").append({**old, "val": 123.0, "filed": "2021-10-10", "fy": 2021})
    f = Company(raw).annual("revenue", 2020)
    assert (f.value, f.filed, f.first_filed) == (123.0, date(2021, 10, 10), date(2020, 10, 10))


def test_split_adjusts_only_figures_filed_before_it():
    raw = raw_company()
    plain, split = Company(raw), Company(raw, [["2021-01-15", 3.0]])
    assert split.annual("eps", 2020).value == pytest.approx(plain.annual("eps", 2020).value / 3)
    assert split.annual("shares", 2020).value == 3e8
    assert split.annual("eps", 2021).value == plain.annual("eps", 2021).value


def test_quarter_inside_a_10k_is_not_taken_for_the_year():
    raw = raw_company()
    rows(raw, "Revenues").append({"start": "2025-06-01", "end": "2025-08-31", "val": 1.0,
                                  "form": "10-K", "filed": "2025-10-11", "accn": "x"})
    assert Company(raw).annual("revenue", 2025).value > 1e10


def test_last_12_months_rolls_the_year_forward():
    c = Company(raw_company())
    total, end, used = c.ttm("revenue")
    assert end == date(2025, 11, 30) and len(used) == 3
    assert total == pytest.approx(c.annual("revenue", 2025).value + 0.5e9)


def test_last_12_months_is_the_full_year_when_no_quarter_follows():
    c = Company(raw_company(quarters=False))
    assert c.ttm("revenue")[:2] == (c.annual("revenue", 2025).value, date(2025, 8, 31))


def test_other_label_is_used_for_years_the_first_one_lacks():
    raw = raw_company()
    r = rows(raw, "Revenues")
    moved = [x for x in r if x["end"] <= "2018-08-31"]
    raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"] = [x for x in r if x not in moved]
    raw["facts"]["us-gaap"]["SalesRevenueNet"] = {"units": {"USD": moved}}
    c = Company(raw)
    assert c.annual("revenue", 2018).tag == "SalesRevenueNet"
    assert c.annual("revenue", 2019).tag == "Revenues"


def test_retail_years_ending_early_belong_to_the_previous_year():
    assert year_label(date(2025, 1, 31)) == year_label(date(2024, 12, 31)) == 2024
    assert year_label(date(2024, 2, 3)) == 2023


def test_company_without_10k_figures_is_refused():
    with pytest.raises(UnsupportedCompany):
        Company({"cik": 1, "entityName": "Fund", "facts": {}})


def test_link_points_at_the_filing():
    assert Company(raw_company(cik=909832)).filing_url("0000909832-25-000101") == (
        "https://www.sec.gov/Archives/edgar/data/909832/000090983225000101/0000909832-25-000101-index.htm")
