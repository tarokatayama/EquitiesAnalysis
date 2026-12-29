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
- **Free cash flow:** operating cash flow - capex.
- **Last 12 months:** last full year + this year to date - the same part of last year.
- **Historical PE:** split-adjusted price on the day the annual report was filed / that year's
  diluted earnings per share.
- **PE is called misleading** when earnings are negative, or net margin is above 1.75 times or
  below half its usual level.
- **Flag thresholds** are in `equities/flags.py`. They are starting points, open to change.

## Next

1. Check Costco against its latest 10-K, using the "Check the figures" page: revenue, operating
   income, net income, diluted EPS, operating cash flow, capex, cash and debt. Then check Walmart,
   Target, BJ's and Kroger. Likely trouble spots:
   - which revenue label each uses, since some include membership fees and some don't;
   - Walmart's 3-for-1 split in 2024;
   - debt labels, which vary most between companies.
2. Add the moat checklist and links to 10-K sections.
3. Add the decision record.
