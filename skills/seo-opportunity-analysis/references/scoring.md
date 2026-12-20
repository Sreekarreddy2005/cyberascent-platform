# Opportunity score and buckets

The formula in `app/seo/opportunities.py` (`score`, `bucket`). Weights are configurable in code and audited; do
not re-weight by judgement.

## Score (0–100)

| Component | Points | How |
|---|---|---|
| Business fit | 25 / 12 / 3 | Tier 1 / Tier 2 / Tier 3 course family; 15 for site-wide (non-course) work |
| Demand | 0–20 | `4 × log10(1 + US impressions) + 6 × log10(1 + organic sessions)`, capped at 20 |
| Intent | 15 / 11 / 6 / 10 | Transactional / commercial / informational / site-wide |
| Winnability | 15 / 12 / 6 / 2 (5 if unknown) | Average position ≤ 10 / ≤ 20 / ≤ 50 / beyond |
| Conversion | 0–10 | `10 × log10(1 + form starts)`, capped at 10 |
| Confidence | 10 / 6 / 3 | High / medium / low confidence in the evidence |
| Effort penalty | 0 / −5 / −10 | Effort S / M / L |
| Risk penalty | 0 / −3 / −8 | Risk low / medium / high |

The score is never below 0. Show every component with the total.

## Buckets

Applied in this order:

1. **Critical fix:** the underlying finding is critical or high severity (it blocks crawling, indexing or
   measurement).
2. **Low value:** Tier 3.
3. **Authority:** kind is authority.
4. **Long term:** hub pages.
5. **Experimental:** answer-engine (AEO) work.
6. **Quick win:** score at least 55 and effort S.
7. **Growth:** score at least 35.
8. **Low value:** everything else.

## First-30-days order

Critical fixes, then quick wins, then the best-scoring growth work; Tier-1 families first within each group;
at most about 15 items, so the list stays doable.

## Recommendation fields

Every recommendation states: page or area; issue; evidence with source and date window; proposed action;
expected benefit; effort; risk; dependencies; measurement method; approval requirement; rollback.
