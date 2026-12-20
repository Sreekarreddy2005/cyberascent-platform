---
name: conversion-optimisation
description: Improves how CyberAscent visitors move from reading to enquiring - funnel analysis from GA4, calls to action on course pages and articles, enquiry and demo paths, event tracking and campaign tags, and honest before/after measurement when numbers are too small for A/B tests. Use when asked why visitors do not enquire, which CTA to use, what to track, how to tag campaign links, or whether a page change improved enquiries.
license: Proprietary. CyberAscent internal use only.
metadata:
  version: "1.0"
  group: "seo-growth"
  updated: "2026-12-20"
  sources: "docs/proposals/2026-12-20-wave-3-growth-strategy.md section 12; site js/ca-track.js (website repo); app/seo/utm.py; app/blog/pipeline.py (cta, recommendation); knowledge/brand.csv"
---

# Conversion optimisation

## Purpose

Turn the visitors CyberAscent already has into qualified enquiries, by measuring the funnel correctly, finding
where it leaks, and proposing small, approved changes with an honest way to tell whether they worked.
Prerequisites: `cyberascent-marketing-foundations` (conversion ladder) and `marketing-compliance` (privacy, CTAs).

## When to use

- A page gets visits or form starts but few enquiries.
- Choosing the call to action for a page, article or campaign.
- Deciding what to track, how to tag links, which events count as conversions.
- Judging whether a change improved enquiries.

## Inputs

| Input | Notes |
|---|---|
| GA4 by landing page and event: sessions, engaged sessions, `course_view`, `intent_click`, `blog_read`, `form_start`, `form_submit` | Bot traffic filtered where possible |
| GA4 key events configuration | Which events count as conversions |
| Page content and CTAs | As crawled |
| Change log | Dates of changes made |

## Procedure

1. **Check measurement first.** Is the enquiry (`form_submit`) a key event? Are `course_view`, `intent_click` and
   `blog_read` arriving? If not, the first recommendation is to fix measurement; conclusions wait.
2. **Build the funnel** per Tier-1 family: search → landing → engaged → course view → intent click → form start →
   form submit. Use counts, not only rates, so small numbers stay visible.
3. **Find the largest leak** with enough volume to matter, using [references/funnel-and-tracking.md](references/funnel-and-tracking.md).
4. **Propose the change** that addresses that leak from the patterns in the reference: clearer above-the-fold CTA,
   shorter form, visible advisor option, current demo information, better blog → course links.
5. **Choose the CTA** with the rules below.
6. **Plan the measurement:** before/after over 28 days against matched unchanged pages; A/B tests only when volume
   allows (see reference).
7. Output a recommendation in the shared format (`kind` `conversion`), with the tracking it relies on.

## Decision criteria

- **One CTA per piece**, matched to the reader's stage: articles → the relevant course page (then the catalogue and
  a demo or advisor); course pages → demo booking or advisor call; price questions → advisor call, always.
- **Approved offers only:** "free demo classes" only where offered; no urgency, no seat counts, no discounts.
- **Measurement changes need permission.** Marking `form_submit` as a key event changes GA4 settings; the client
  asked to keep settings, so it needs the client's OK. Never create a new GA4 property.
- **Privacy:** no personal data in events or tags; honour Global Privacy Control.
- **Small numbers:** under about 100 conversions per variant, do not run or read A/B tests; use before/after with
  caveats.

## Output

A recommendation in the shared schema (`seo-opportunity-analysis/assets/recommendation.schema.json`), with the
funnel evidence:

```json
{"kind": "conversion", "target_url": "/course/ab-initio-etl-training-online",
 "title": "Shorter enquiry form on the Ab Initio page",
 "issue": "18 form starts, 5 submits in 90 days (19 Sep–19 Dec) [V]: 72% of starts abandon.",
 "action": "Reduce the form to name, email, phone and course; move other questions to the advisor call.",
 "measurement": "Submits per start, 28 days before vs after, against the Actimize page (unchanged).",
 "effort": "M", "risk": "low", "bucket": "growth", "confidence": "medium"}
```

## Quality acceptance

- [ ] Measurement checked before any conclusion; gaps reported as the first action.
- [ ] Funnel shown with counts and the date window.
- [ ] One CTA; approved offers only; no price or urgency.
- [ ] Measurement plan names the comparison group and window; no A/B test on small numbers.
- [ ] No personal data in any proposed event or tag.

## Example

GA4 counts three key events (`qualify_lead`, `close_convert_lead`, `purchase`) but not `form_submit`; the site takes
no payments. Output: critical recommendation "Mark enquiry submissions as a GA4 key event" (client permission
required), plus a question to the client about why `purchase` is a key event. Funnel conclusions wait until
enquiries are counted.

## Limitations

- GA4 sampling, consent and bot traffic make small counts unreliable.
- Website changes need the client's approval and the site developer; the platform does not edit the site.
- Lead quality (did the enquiry become a learner?) is not visible to the platform yet.

## References

- [references/funnel-and-tracking.md](references/funnel-and-tracking.md): events, campaign tags, leak patterns,
  experiment thresholds.
