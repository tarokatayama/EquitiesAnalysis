# Design

## Agreed decisions

| Area | Decision |
|---|---|
| Purpose | Vet one US-listed company at a time, for holding several years; one user |
| Output | Evidence and rule-based flags; no buy/sell rating or overall score |
| Form | Local web page in Python; $0 a month |
| Data | Yahoo for prices, current ratios and forward PE; SEC filings for 10-year history and ROIC; show sources and flag large disagreements |
| Peers | 5 to 8 suggested, editable and remembered |
| Valuation | Trailing PE against peers and own history, EV/EBIT, free cash flow yield; warn when PE misleads |
| Business | Growth, profitability, capex, cash, financial health, shareholder returns |
| Moat | Numerical signs plus a checklist the user fills in: brand, switching costs, network effects, cost advantage, scale |
| Decision record | Reasons to buy, what would prove them wrong, and price to pay; stored only on the user's computer |
| Report order | Summary and flags, valuation, profitability, capex and cash, financial health, moat, decision notes |
| Refresh | Prices daily, filings weekly, plus a manual button |
| Left out for now | Screening, portfolio tracking, AI analysis, ETFs, foreign companies; banks, insurers and REITs get a warning |

## Definitions

- **ROIC:** operating income after tax / average of (equity + minority interests + debt - cash and
  short-term investments). Operating leases are left out of every year for consistency.
- **Debt:** borrowings and finance leases, without operating leases.
- **Free cash flow:** operating cash flow - capex.
- **Last 12 months:** last full year + this year to date - the same part of last year.
- **Historical PE:** split-adjusted price on the day the annual report was filed / that year's
  diluted earnings per share. Blank if the report came over 180 days after the year ended.
- **PE is called misleading** when earnings are negative, or net margin is above 1.75 times or
  below half its usual level.
- **Flag thresholds** are in `equities/flags.py`. They are starting points, open to change.

## Known limits

- **Declared but unpaid dividends** are not counted as debt. Costco owed $13.3 billion at
  November 22, 2026, so its cash looks larger, and EV/EBIT lower, than after payment.
- **Interest** is the company's own line. Costco's is before interest income; the four peers'
  latest figures are after it, so their interest coverage looks a little better.
- **Finance leases** are often disclosed once a year. The latest debt figure then uses the last
  year-end amount, and the report says so.
- **Small short-term borrowings** that a company mentions only in its notes, as Costco does, are missed.
- **Last 12 months** is blank for an item the quarterly report leaves out, such as Walmart's stock
  compensation.

## Next

1. Finish checking real data. Costco, Walmart, Target, BJ's and Kroger match their latest 10-Ks and
   10-Qs; the Status section of the README lists exactly what was compared. Still to do:
   - Walmart's market value, EV/EBIT and the 5% comparison, once Yahoo returns its quote;
   - older years against the older 10-Ks;
   - companies from other industries.
2. Add the moat checklist and links to 10-K sections.
3. Add the decision record.
