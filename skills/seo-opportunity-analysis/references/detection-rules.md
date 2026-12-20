# Detection rules

How each opportunity type is recognised, from `app/seo/intel.py`, `app/seo/opportunities.py` and
`app/blog/learning.py`.

## Opportunity types

| Type (`kind`) | Rule | Typical action |
|---|---|---|
| Striking distance | Non-branded US query, at least 10 impressions in 90 days, average position about 8–30 | Sharper title and description; stronger section answering the query; internal links |
| CTR shortfall | Impressions at least 100 and CTR well below the expected CTR for the position | Title and description that match the query and promise the answer |
| Metadata defect | Audit finding on title or description (length, duplicate, state-list title, missing) on a page that matters | Fix only the field with the issue |
| Content gap | Informational, career or comparison query (at least 10 impressions) with no blog article answering it | Blog topic candidate |
| Cannibalisation | Two or more of our URLs ranking for one query | Consolidate or differentiate |
| Decliner | Page or query impressions down by more than about a third against the previous 90 days, with enough data | Diagnose (below) before acting |
| Conversion leak | Page with organic landings or form starts but no form submits | `conversion-optimisation` |
| Internal link | Tier-1 course page with few inbound links from related pages | Links from related courses and articles |
| Answer block | Question-style queries on a course page | Answer-first FAQ from verified facts (`ai-search-visibility`) |
| Hub | A family with at least 4 courses and a family-level query | Hub page proposal (long term; website approval) |
| Authority | Missing or inconsistent entity data, no reviews | `ai-search-visibility` |

Expected CTR by position is a rough curve, used only to flag shortfalls, never to forecast clicks.

## Diagnosing a page that under-performs

Compare a page with our own pages of the same age and type, never with invented targets. Name the cause so the fix
matches the problem:

| Symptom | Likely cause | Fix |
|---|---|---|
| Few impressions | Topic demand, or the page is not indexed | Check indexing; otherwise a different topic or query |
| Impressions but few clicks | Title and description | Rewrite the snippet for the query it already shows for |
| Ranking 8–20 | Depth or relevance | Expand the section that answers the query; internal links |
| Clicks but little engagement | Opening and structure | Answer earlier; tighter headings |
| Engagement but no course visits | Call to action | Clearer, more relevant course recommendation |

Thresholds: a post is "too early" before 28 days; "too little data" under about 100 impressions. One page's result
makes a low-confidence lesson at most; lessons change nothing until the marketing owner accepts them.

## Measuring an applied change

- Window: 28 days before vs 28 days after (56 for slow pages), starting from the verified date the change went
  live.
- Compare with matched unchanged pages over the same windows.
- Note algorithm updates, seasonality and other site changes in the window.
- Report "improved", "no clear change" or "worse", with the numbers. Never claim causation from one page.
