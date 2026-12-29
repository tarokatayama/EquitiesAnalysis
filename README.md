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

The first milestone is built and was checked on December 29, 2026 against the filing documents on
www.sec.gov, not only the SEC data feed the tool reads.

**Checked, and matching the filings after fixes:**

- Costco: 10-Ks for the years ended August 2026 and September 2023, which cover 2021 to 2026.
- Walmart, Target, BJ's and Kroger: the 10-K for the year ended January 2026. Its earlier
  comparison years were checked too.
- Revenue, cost of revenue, operating and pretax income, tax, net income, interest, diluted EPS and
  shares, operating cash flow, capex, buybacks, dividends, stock compensation, cash, debt, equity.
- Each 10-K shows three years of income and cash flow but two balance sheets, so cash, debt and
  equity were compared for two years per filing (Costco: 2022, 2023, 2025 and 2026).
- Last-12-month figures for all five, recalculated from the latest 10-K and 10-Q.
- Trailing PE against Yahoo for Costco, Target, BJ's and Kroger; revenue and gross margin for all
  of those but Target. No difference was over 5%.

**Not checked:**

- Years before 2021 for Costco and before 2023 for the others, against the filing documents.
- Walmart against Yahoo. Yahoo limited requests from the test machine: Walmart's quote never
  arrived and Target's was incomplete. Price history worked for all five.
- Historical PE against another source: Yahoo's library doesn't supply one.
- Any other company. Different industries may use labels the tool doesn't know yet.

See [docs/design.md](docs/design.md) for the design, known limits and what comes next.

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```
