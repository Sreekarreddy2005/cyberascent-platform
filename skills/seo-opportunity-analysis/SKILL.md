---
name: seo-opportunity-analysis
description: Finds, scores and explains search growth opportunities for CyberAscent from Search Console, GA4, crawl and competitor evidence - keyword research and search-intent classification, striking-distance queries, content and competitor gaps, cannibalisation, declining pages, and the 28/56-day measurement of changes already made. Use when planning SEO work, deciding what to do next, turning search data into ranked recommendations, mapping queries to pages, or reviewing whether past changes worked.
license: Proprietary. CyberAscent internal use only.
metadata:
  version: "1.0"
  group: "seo-growth"
  updated: "2026-12-20"
  sources: "app/seo/opportunities.py (score, bucket); app/seo/intel.py; app/blog/learning.py (diagnosis rules); docs/proposals/2026-12-20-wave-3-growth-strategy.md sections 5, 6, 13, 18 and 20"
---

# SEO opportunity analysis

## Purpose

Decide **what to change next to win more US learners from search, and why**, as a ranked list of
recommendations, each with its evidence, expected benefit, effort, risk, measurement and rollback. This is the
strategy and research skill of the growth agent; the changes themselves are designed with `on-page-seo`,
`technical-seo-triage`, `ai-search-visibility` and `conversion-optimisation`.

## When to use

- Weekly or monthly planning of SEO work.
- A question such as "where are we close to page one?", "what should we fix first?", "which keywords should this
  page target?", "why did this page drop?", "did last month's title change work?".
- Turning raw search data into recommendations or blog topics.

## Inputs

| Input | Required | Notes |
|---|---|---|
| Search Console rows, US, non-branded: query × page with impressions, clicks, CTR, position, current and previous 90 days | Yes | The baseline source of demand. Never invent search volume |
| GA4 by landing page: organic sessions, engaged sessions, `form_start`, `form_submit` | Yes | Conversion evidence |
| Crawl data and open audit findings | Recommended | From the site audit |
| Course catalogue with families and tiers | Yes | `cyberascent-course-catalogue` |
| Competitor observations | Optional | `market-intelligence` |
| Paid keyword volumes or SERP snapshots | Optional | Only if the client has approved the paid source |
| Change log of applied changes with dates | For measurement | |

## Procedure

1. **Frame the universe.** Course name × modifiers (training, course, online, certification, tutorial, jobs, vs,
   how to learn), plus every query Search Console already shows. Exclude branded queries.
2. **Classify intent** for each query with [references/intent-and-page-mapping.md](references/intent-and-page-mapping.md)
   and map it to exactly one page type. One primary query per URL.
3. **Detect opportunities** with the rules in [references/detection-rules.md](references/detection-rules.md):
   striking distance, CTR shortfall, content gap, cannibalisation, decliners, conversion leaks, Tier-1 coverage.
4. **Score** each one with the formula in [references/scoring.md](references/scoring.md). Show the components.
   In the platform the score is computed by code (`opportunities.score`); do not re-weight by judgement.
5. **Bucket** it (critical fix, quick win, growth, authority, long-term, experimental, low value) and order the
   first-30-days list: critical fixes, then quick wins, then the best growth work, Tier 1 first.
6. **Write each recommendation** with all fields of
   [assets/recommendation.schema.json](assets/recommendation.schema.json). The proposed change is designed with
   the matching skill (metadata → `on-page-seo`, defects → `technical-seo-triage`, answers → `ai-search-visibility`,
   CTAs and tracking → `conversion-optimisation`, articles → `editorial-planning`).
7. **Measure what was done.** For changes applied at least 28 days ago, compare 28 days before and after, against
   matched unchanged pages, and diagnose with [references/detection-rules.md](references/detection-rules.md#diagnosing-a-page-that-under-performs).

## Decision criteria

- **Niche first.** Tier 1 families before everything else; Tier 3 is reported, not chased.
- **Winnable before big.** A Tier-1 query at position 11–30 beats a broad query at 60 with ten times the
  impressions.
- **Evidence or nothing.** Every recommendation cites data with its source and date window. No search volumes,
  traffic forecasts or ranking promises without a source. Label evidence [V], [R] or [J].
- **Do nothing is an answer.** A page with no issue and no realistic gain gets no recommendation. Never propose a
  rewrite of sound copy just to have something to do.
- **Content belongs to the blog.** Informational gaps become topic candidates for `editorial-planning`, not
  separate content work.
- **Small numbers.** Below about 100 impressions a CTR comparison is noise; say "too little data" rather than
  drawing a conclusion.

## Output

A JSON array of recommendations matching [assets/recommendation.schema.json](assets/recommendation.schema.json),
ranked by score, plus a short summary for the marketing owner: the top five, why they come first, and what is
blocked and on what.

```json
{"kind": "metadata", "family": "xstore", "target_url": "/course/oracle-xstore-training-online-...",
 "title": "Specific description for Oracle Xstore",
 "issue": "Description 171 characters (cut off in results). US search: 52 impressions, 0 clicks, position 17 for 'oracle xstore pos training' (19 Sep–17 Dec) [V]",
 "action": "Shorten the page's own description to 153 characters; keep the title.",
 "benefit": "A complete snippet for a Tier-1 query already near page two.",
 "effort": "S", "risk": "low", "dependencies": "Applied by the site developer after approval",
 "measurement": "US CTR and clicks for this URL, 28 days before vs after",
 "approval": "Marketing owner approves the exact text; production needs the client's written approval",
 "rollback": "Restore the previous description",
 "score": 84.6, "components": {"business_fit": 25, "demand": 14.8, "intent": 15, "winnability": 12, "conversion": 7.8, "confidence": 10, "effort_penalty": 0, "risk_penalty": 0},
 "bucket": "quick_win", "confidence": "high"}
```

## Quality acceptance

- [ ] Every recommendation has all schema fields and at least one dated piece of evidence.
- [ ] Score components shown and consistent with the formula.
- [ ] No two recommendations target the same primary query with different pages.
- [ ] Tier-3 and low-value items are not in the first-30-days list.
- [ ] Nothing promises a ranking, traffic figure or AI citation.
- [ ] Measurement method states the window and the comparison group.

## Example

Data: "tosca vs selenium" shows on `/course/tosca-course-training` at position 24, 40 impressions, 0 clicks;
there is no blog article on it. Intent: comparison (commercial investigation). Mapping rule: "X vs Y" goes to a
blog decision guide, not the course page. Output: a `content_gap` recommendation routed to `editorial-planning`
(comparison template), and an `internal_link` recommendation from the future article to the Tosca and Selenium
course pages.

## Limitations

- Search Console reports only queries the site already appears for; true demand outside that set needs a paid
  volume source or Bing data.
- Positions are averages across days and devices; small samples swing widely.
- Attribution is approximate: algorithm updates, seasonality and other site changes interfere. Note Google update
  dates in any review.

## References

- [references/intent-and-page-mapping.md](references/intent-and-page-mapping.md): intent classes and which page
  owns each.
- [references/detection-rules.md](references/detection-rules.md): opportunity types and the under-performance
  diagnosis.
- [references/scoring.md](references/scoring.md): score formula, buckets, first-30-days order.
- [assets/recommendation.schema.json](assets/recommendation.schema.json): output schema (shared by the other SEO
  skills).
