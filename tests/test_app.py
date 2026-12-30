import json
import time

import pytest
from fake import raw_company, raw_prices
from equities import market, report, sec, store
from equities.app import clean, create_app

COMPANIES = {"MAIN": (1, 1.0, 0.05), "AAA": (2, 2.0, 0.03), "BBB": (3, 0.5, 0.04)}

INDUSTRY = [["MAIN", 0.5], ["AAA", 0.3], ["BBB", 0.1], ["FOREIGN", 0.1]]


@pytest.fixture
def client(monkeypatch):
    store.save_settings(sec_contact="Test test@example.com")
    by_cik = {cik: raw_company(t, cik, s, m) for t, (cik, s, m) in COMPANIES.items()}
    monkeypatch.setattr(sec, "ticker_map", lambda refresh=False: {t: c[0] for t, c in COMPANIES.items()})
    monkeypatch.setattr(sec, "company_facts", lambda cik, refresh=False: (by_cik[cik], time.time(), None))
    monkeypatch.setattr(sec, "industry_code", lambda cik, refresh=False: {"sic": "5331", "description": "Retail"})
    monkeypatch.setattr(market, "history", lambda t, refresh=False: (raw_prices(), time.time(), None))
    monkeypatch.setattr(market, "quote", lambda t, refresh=False: (
        {**dict.fromkeys(market.FIELDS), "quoteType": "EQUITY", "currentPrice": 110.0, "marketCap": 1.1e10, "trailingPE": 5.0,
         "forwardPE": 17.0, "industryKey": "x"}, time.time(), None))
    monkeypatch.setattr(market, "industry_companies", lambda k, refresh=False: INDUSTRY)
    return create_app().test_client()


def test_report_suggests_peers_and_shows_disagreement(client):
    page = client.get("/stock/MAIN").text
    assert 'value="AAA, BBB"' in page
    assert "Our figures and Yahoo&#39;s differ" in page or "Our figures and Yahoo's differ" in page
    assert "consistently above the midpoint of AAA and BBB (only 2 peers)" in page
    assert "provisional</span>" in page and "Scorecard: all 10 rules" in page


def test_saved_peers_are_remembered(client):
    client.post("/stock/MAIN/peers", data={"peers": "bbb, MAIN <script>, bbb"})
    assert store.get_peers("MAIN") == ["BBB"]
    page = client.get("/stock/MAIN").text
    assert 'value="BBB"' in page and "provisional</span>" not in page


def test_report_survives_yahoo_failing(client, monkeypatch):
    def down(*a, **k):
        raise RuntimeError("blocked")
    for name in ("history", "quote", "industry_companies"):
        monkeypatch.setattr(market, name, down)
    r = client.get("/stock/MAIN")
    assert r.status_code == 200 and "Yahoo data is unavailable" in r.text
    assert "No price graph" in r.text and "Peers could not be suggested." in r.text
    assert "No true competitors" not in r.text


def suggest(monkeypatch, companies, ticker="MAIN", known=None):
    if known:
        monkeypatch.setattr(sec, "ticker_map", lambda refresh=False: known)
    monkeypatch.setattr(market, "industry_companies", lambda k, refresh=False: companies)
    return report.suggest_peers(ticker)


def test_tiny_companies_are_not_suggested(client, monkeypatch):
    tiny = [["MAIN", 0.99], ["AAA", 0.0099], ["BBB", 0.0098]]
    assert suggest(monkeypatch, tiny) == (["AAA"], ["BBB"])


def test_no_true_competitors_is_said(client, monkeypatch):
    monkeypatch.setattr(market, "industry_companies",
                        lambda k, refresh=False: [["MAIN", 0.999], ["AAA", 0.0005]])
    page = client.get("/stock/MAIN").text
    assert "No true competitors found in Yahoo&#39;s industry list." in page
    assert "less than 1% of MAIN: AAA." in page


def test_other_share_classes_are_not_peers(client, monkeypatch):
    known = {"GOOG": 1, "GOOGL": 1, "META": 2, "FOX": 3, "FOXA": 3, "TINY": 4}
    companies = [["GOOG", 0.6], ["META", 0.3], ["FOXA", 0.1], ["FOX", 0.1], ["TINY", 0.001]]
    assert suggest(monkeypatch, companies, "GOOGL", known) == (["META", "FOXA"], ["TINY"])


def test_an_empty_list_is_remembered_until_suggesting_again(client):
    client.post("/stock/MAIN/peers", data={"peers": " "})
    page = client.get("/stock/MAIN").text
    assert "You recorded that there are no true competitors." in page and store.get_peers("MAIN") == []
    client.post("/stock/MAIN/peers/suggest")
    assert store.get_peers("MAIN") is None and 'value="AAA, BBB"' in client.get("/stock/MAIN").text


def test_a_typing_mistake_does_not_wipe_the_peers(client):
    client.post("/stock/MAIN/peers", data={"peers": "AAA"})
    assert client.post("/stock/MAIN/peers", data={"peers": "123"}).status_code == 422
    assert store.get_peers("MAIN") == ["AAA"]


def test_price_periods_start_on_or_before_their_first_day():
    hist = raw_prices()
    got = report.price_chart(hist)
    # 2025-12-24 less a month, a year and 5 years; all three are weekdays
    assert [got["dates"][p["start"]] for p in got["periods"]] == ["2025-11-24", "2024-12-24", "2020-12-24"]
    assert got["periods"][1]["change"] == pytest.approx(0.08, abs=0.001)
    assert not any(p["short"] for p in got["periods"])


def test_recent_listing_is_marked_short():
    dates = ["2025-01-31", "2025-02-27", "2025-02-28", "2025-03-31"]
    got = report.price_chart({"dates": dates, "closes": [10.0, 11.0, 12.0, 15.0]})
    assert [(p["start"], p["short"]) for p in got["periods"]] == [(2, False), (0, True), (0, True)]
    assert got["periods"][2]["change"] == 0.5
    assert report.price_chart(None) is None


def test_financial_company_gets_a_warning(client, monkeypatch):
    monkeypatch.setattr(sec, "industry_code", lambda cik, refresh=False: {"sic": "6021", "description": "Banks"})
    assert "Not well supported" in client.get("/stock/MAIN").text


def test_unknown_ticker_explains(client):
    r = client.get("/stock/ZZZ")
    assert r.status_code == 422 and "not in the SEC" in r.text


def test_check_page_links_to_filings(client):
    assert "sec.gov/Archives" in client.get("/stock/MAIN/check?year=2020").text


def test_other_sites_cannot_drive_it(client):
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/stock/MAIN/peers", data={"peers": "AAA"},
                       headers={"Origin": "https://evil.example"}).status_code == 403


def test_contact_is_asked_for_first(tmp_path):
    assert create_app().test_client().get("/").headers["Location"] == "/settings"


def test_tickers():
    assert clean("brk.b") == "BRK-B" and clean("../x") is None


def test_old_copy_is_used_when_a_download_fails():
    def fail():
        raise RuntimeError
    store.cached("k", 60, lambda: 1)
    value, _, error = store.cached("k", 60, fail, refresh=True)
    assert value == 1 and isinstance(error, RuntimeError)
    with pytest.raises(RuntimeError):
        store.cached("never", 60, fail)


def test_saved_filings_without_newly_added_labels_are_downloaded_again(monkeypatch):
    calls = []
    monkeypatch.setattr(sec, "_get", lambda url: calls.append(url) or raw_company())
    store.cached("facts_1", 60, lambda: {"cik": 1, "facts": {}})
    assert "Revenues" in sec.company_facts(1)[0]["facts"]["us-gaap"]
    sec.company_facts(1)
    assert len(calls) == 1


def test_partial_quote_is_retried_and_not_kept_for_the_day(monkeypatch):
    import yfinance
    partial = {"quoteType": "EQUITY", "trailingPE": 15.0}
    full = {**partial, "currentPrice": 10.0, "marketCap": 1e9, "industryKey": "x"}
    answers = [partial, partial, partial, full]
    monkeypatch.setattr(market, "RETRY_AFTER", 0)
    monkeypatch.setattr(market, "_yfinance", lambda: yfinance)
    monkeypatch.setattr(yfinance, "Ticker", lambda t: type("T", (), {"info": answers.pop(0)}))
    assert market.quote("X")[0]["currentPrice"] is None
    assert market.quote("X")[0]["currentPrice"] == 10.0
    assert market.quote("X")[0]["marketCap"] == 1e9 and not answers


def test_price_is_the_last_close_before_a_weekend():
    price_on = market.price_lookup({"dates": ["2024-01-05"], "closes": [10.0]})
    from datetime import date
    assert price_on(date(2024, 1, 7)) == 10.0 and price_on(date(2024, 3, 1)) is None


def test_yahoo_cookie_comes_from_the_price_host(monkeypatch):
    from yfinance import data
    asked, saved = [], []

    class Session:
        cookies = {}

        def get(self, url, **k):
            asked.append(url)
            self.cookies = type("Jar", (), {"get": lambda self, name, domain: "x"})()

    class Data:
        _cookie, _session = None, Session()

        def _load_cookie_curlCffi(self):
            return bool(saved)

        def _save_cookie_curlCffi(self):
            saved.append(True)
    fake = Data()
    monkeypatch.setattr(data, "YfData", lambda: fake)
    market._yfinance()
    market._yfinance()
    assert asked == [market.COOKIE_URL] and saved == [True]
