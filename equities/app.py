"""The local web page. It listens on this computer only."""
import re
from urllib.parse import urlsplit

from flask import Flask, abort, redirect, render_template, request, url_for

from . import facts, flags, metrics, report, sec, store

TICKER = re.compile(r"^[A-Z][A-Z0-9]{0,5}(-[A-Z]{1,2})?$")
LOCAL = {"127.0.0.1", "localhost"}


def clean(text):
    """Normalise a ticker, or return None. BRK.B and BRK-B are the same company."""
    t = (text or "").strip().upper().replace(".", "-")
    return t if TICKER.match(t) else None


def money(x):
    if x is None:
        return "–"
    sign, x = ("-" if x < 0 else ""), abs(x)
    for size, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if x >= size:
            return f"{sign}${x / size:,.1f}{unit}"
    return f"{sign}${x:,.0f}"


def create_app():
    app = Flask(__name__)
    app.jinja_env.filters.update(
        money=money,
        pct=lambda x: "–" if x is None else f"{x:.1%}",
        num=lambda x: "–" if x is None else f"{x:,.1f}",
        price=lambda x: "–" if x is None else f"${x:,.2f}",
        millions=lambda x: "–" if x is None else f"{x / 1e6:,.0f}M")

    @app.before_request
    def local_only():
        # Stops other websites open in the browser from driving this page.
        if urlsplit(f"//{request.host}").hostname not in LOCAL:
            abort(403)
        origin = request.headers.get("Origin")
        if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
            abort(403)

    @app.errorhandler(sec.NeedsContact)
    def needs_contact(_):
        return redirect(url_for("settings"))

    @app.errorhandler(facts.UnsupportedCompany)
    @app.errorhandler(sec.SecError)
    def failed(e):
        return render_template("home.html", error=str(e)), 422

    @app.get("/")
    def home():
        if not store.get_settings().get("sec_contact"):
            return redirect(url_for("settings"))
        if "ticker" in request.args:
            t = clean(request.args["ticker"])
            if t:
                return redirect(url_for("show", ticker=t))
            return render_template("home.html", error="That doesn't look like a ticker."), 422
        return render_template("home.html")

    @app.route("/settings", methods=["GET", "POST"])
    def settings():
        error = None
        if request.method == "POST":
            contact = " ".join(request.form.get("contact", "").split())
            if "@" in contact and contact.isascii() and len(contact) <= 200:
                store.save_settings(sec_contact=contact)
                return redirect(url_for("home"))
            error = "Enter a name and an email address."
        return render_template("settings.html", error=error, folder=store.data_dir(),
                               contact=store.get_settings().get("sec_contact", ""))

    def ticker_or_404(text):
        t = clean(text)
        return t if t else abort(404)

    @app.get("/stock/<ticker>")
    def show(ticker):
        r = report.build(ticker_or_404(ticker))
        main = r["main"]

        def comparison(key):
            found = {y["year"]: [] for y in main["rows"]}
            used = [p["ticker"] for p in r["compared"]
                    if any(row[key] is not None and row["year"] in found for row in p["rows"])]
            for p in r["compared"]:
                for row in p["rows"]:
                    if row[key] is not None and row["year"] in found:
                        found[row["year"]].append(row[key])
            label = flags.peer_label(used).removeprefix("the ")
            return {"name": label[:1].upper() + label[1:],
                    "values": [metrics.med(v) for v in found.values()]}
        charts = [
            {"id": key, "title": title, "years": [x["year"] for x in main["rows"]],
             "format": "percent",
             "series": [{"name": main["ticker"], "values": [x[key] for x in main["rows"]]},
                        comparison(key)]}
            for key, title in (("roic", "Return on invested capital"),
                               ("operating_margin", "Operating margin"),
                               ("capex_to_revenue", "Capex as a share of revenue"))]
        charts.insert(0, {"id": "pe", "title": "PE when each annual report came out",
                          "years": [h["year"] for h in main["pe_history"]], "format": "number",
                          "series": [{"name": main["ticker"],
                                      "values": [h["pe"] for h in main["pe_history"]]}]})
        return render_template("report.html", r=r, m=main, charts={c["id"]: c for c in charts})

    @app.post("/stock/<ticker>/peers")
    def peers(ticker):
        t = ticker_or_404(ticker)
        typed = [x for x in re.split(r"[\s,]+", request.form.get("peers", "")) if x]
        chosen = [x for x in dict.fromkeys(map(clean, typed)) if x and x != t][:12]
        if typed and not chosen:   # only an empty box means that there are no competitors
            return render_template("home.html", error=f"No usable peer tickers were entered, so "
                                   f"the peers of {t} were not changed."), 422
        store.save_peers(t, chosen)
        return redirect(url_for("show", ticker=t))

    @app.post("/stock/<ticker>/peers/suggest")
    def suggest_again(ticker):
        t = ticker_or_404(ticker)
        store.forget_peers(t)
        return redirect(url_for("show", ticker=t))

    @app.post("/stock/<ticker>/refresh")
    def refresh(ticker):
        t = ticker_or_404(ticker)
        report.build(t, refresh=True)
        return redirect(url_for("show", ticker=t))

    @app.get("/stock/<ticker>/check")
    def check(ticker):
        c = report.load(ticker_or_404(ticker))
        years = list(c["company"].year_ends)
        year = request.args.get("year", years[-1], type=int)
        if year not in years:
            abort(404)
        return render_template("check.html", c=c, year=year, years=years[-10:],
                               end=c["company"].year_ends[year],
                               items=report.audit(c["company"], year),
                               used=next((r for r in c["rows"] if r["year"] == year), None))
    return app
