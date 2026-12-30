# Design

## Agreed decisions

| Area | Decision |
|---|---|
| Purpose | Vet one US-listed company at a time, for holding several years; one user |
| Output | Evidence and rule-based flags; no buy/sell rating or overall score |
| Form | Local web page in Python; $0 a month |
| Data | Yahoo for prices, current ratios and forward PE; SEC filings for 10-year history and ROIC; show sources and flag large disagreements |
| Peers | Up to 8 suggested from Yahoo's industry list, editable and remembered; suggestions until the user saves them |
| Flags | Every rule that crosses its cutoff is shown, with a scorecard of all rules; same cutoffs for every company |
| Price graph | Split-adjusted closing price without dividends, over 1 month, 1 year or 5 years (default) |
| Valuation | Trailing PE against peers and own history, EV/EBIT, free cash flow yield; warn when PE misleads |
| Business | Growth, profitability, capex, cash, financial health, shareholder returns |
| Moat | Numerical signs plus a checklist the user fills in: brand, switching costs, network effects, cost advantage, scale |
| Decision record | Reasons to buy, what would prove them wrong, and price to pay; stored only on the user's computer |
| Report order | Price graph, summary and flags, valuation, profitability, capex and cash, financial health, moat, decision notes |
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
- **Suggested peers** are the largest companies in the same Yahoo industry, without the company's
  other share classes or anything worth less than 1% of it. If none are left, the report says so.
- **Provisional flags** compare with suggested peers. Saving the peer list confirms the peers; saving
  an empty list records that there are no true competitors.
- **Peer median:** one peer is enough. With one or two, flags name them and give the number.
- **Revenue growth rule:** average yearly growth over the same 5 years for every company, 3 points
  above or below peers. The 3 points is a guess that has not been tested.
- **Flag thresholds** are in `equities/flags.py`. They are starting points, open to change.

## Known limits

- **Suggested peers** are filtered by size, not by what a company sells. Yahoo's industries also miss
  rivals filed elsewhere, such as Kroger for Costco, so the list needs the user's judgement.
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
