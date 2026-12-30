import json
import time

import pytest
from fake import raw_company, raw_prices
from equities import market, sec, store
from equities.app import clean, create_app

COMPANIES = {"MAIN": (1, 1.0, 0.05), "AAA": (2, 2.0, 0.03), "BBB": (3, 0.5, 0.04)}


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
    monkeypatch.setattr(market, "industry_companies", lambda k, refresh=False: ["MAIN", "AAA", "BBB", "FOREIGN"])
    return create_app().test_client()


def test_report_suggests_peers_and_shows_disagreement(client):
    page = client.get("/stock/MAIN").text
    assert 'value="AAA, BBB"' in page
    assert "Our figures and Yahoo&#39;s differ" in page or "Our figures and Yahoo's differ" in page
    assert "Return on invested capital consistently above peers" in page


def test_saved_peers_are_remembered(client):
    client.post("/stock/MAIN/peers", data={"peers": "bbb, MAIN <script>, bbb"})
    assert store.get_peers("MAIN") == ["BBB"]
    assert 'value="BBB"' in client.get("/stock/MAIN").text


def test_report_survives_yahoo_failing(client, monkeypatch):
    def down(*a, **k):
        raise RuntimeError("blocked")
    for name in ("history", "quote", "industry_companies"):
        monkeypatch.setattr(market, name, down)
    r = client.get("/stock/MAIN")
    assert r.status_code == 200 and "Yahoo data is unavailable" in r.text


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
