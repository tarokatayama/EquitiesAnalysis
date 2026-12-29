# EquitiesAnalysis

Vet one US-listed company at a time before buying. Enter a ticker to see its valuation,
profitability, capex, cash flow and financial health against its peers and its own 10-year history.
It shows evidence and flags, not a buy or sell rating, and it is not investment advice.

## Run it

Needs Python 3.11 or later.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m equities
```

On Windows, use `.venv\Scripts\` in place of `.venv/bin/`. Then open http://127.0.0.1:5000. The
first visit asks for a contact name and email, which the SEC requires from automated tools.

Peer lists, settings and downloads stay in `~/.equities-analysis` on your computer, never in this
repository. Set `EQUITIES_DATA_DIR` to use another folder.

## Where the numbers come from

- **SEC filings:** 10-year history, 12-month figures, ROIC, and the ratios built on them.
- **Yahoo Finance**, through the unofficial `yfinance` library: prices, market value, forward PE,
  stock splits and peer suggestions. For personal use only. If it fails, the report still opens.

Each report has a **Check the figures** page listing every filing figure, the SEC label it came
from, and a link to the filing. Differences of more than 5% from Yahoo are shown on the report.

## Status

The first milestone is built and passes its tests on invented data. **It has not yet been checked
against real filings.** See [docs/design.md](docs/design.md) for the design and what comes next.

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```
