---
name: editorial-planning
description: Plans CyberAscent's weekly blog - discovers trending and evergreen topics from search, community, vendor and labour-market signals, scores them, rejects overlaps, assigns each a course, an editorial template, a headline, a keyword and a publishing slot, and recommends the cadence. Use when building next week's editorial plan, evaluating a proposed blog topic, choosing which template suits a topic, finding what US learners care about now, or deciding how many posts a week to run.
license: Proprietary. CyberAscent internal use only.
metadata:
  version: "1.0"
  group: "blog-content"
  updated: "2026-12-20"
  sources: "app/research/topics.py; app/research/collectors.py; app/blog/plan.py; app/blog/templates.py; app/blog/cadence.py; knowledge/editorial_templates.json; knowledge/sources.csv; docs/editorial-research-2026-12.md"
---

# Editorial planning

## Purpose

Produce a weekly plan of blog topics that US learners are searching or talking about, that CyberAscent can write
accurately, and that lead naturally to a course, then put it to the marketing owner for approval (Gate 1).
Writing is `blog-writing`; this skill decides **what** to write and **in which shape**.

## When to use

- The weekly planning run (one batch of topics for next week's slots).
- Judging a topic someone suggests, or a content-gap candidate from `seo-opportunity-analysis`.
- Choosing a template for a topic; recommending the posting cadence.

## Inputs

| Input | Source |
|---|---|
| Promotable courses with categories | `cyberascent-course-catalogue` |
| Research signals | Search Console queries (US), Stack Exchange tag activity, Wikipedia pageviews, vendor release-note feeds, competitor sitemaps, Bing keyword stats and US job postings when configured, BLS/O*NET for career topics |
| Curated sources per course | `knowledge/sources.csv` (seeds, vendor documentation, feeds) |
| Existing topics and published posts | To reject overlaps |
| Templates | `knowledge/editorial_templates.json` |
| Accepted lessons | From the weekly review (learning loop) |
| Cadence and calendar | Posts per week, booked slots, holidays |

## Procedure

1. **Generate candidates:** each promotable course × its seeds and observed queries; content-gap candidates from
   SEO; release notes behind timely topics. Classify intent: comparison, career, commercial, explainer, news.
2. **Exclude** candidates that overlap an existing topic or published post, that have no vendor documentation
   source yet, or fewer than two sources (they wait; say why).
3. **Score** each candidate (0–100) with [references/topic-scoring.md](references/topic-scoring.md); state every
   component and the confidence (high / medium / low).
4. **Pick the week:** the number of posts the cadence allows, highest scores first, at most one per course and a
   mix of intents and pillars. Prefer Tier-1 families when scores are close.
5. **Assign a template** with [references/template-selection.md](references/template-selection.md), avoiding the
   templates used most recently.
6. **Draft the card:** working headline (informs, never advertises), angle, reader, keyword, tags, course, template,
   slot, signals and reasons. Headline rules are in `blog-writing`.
7. **Slot it:** preferred US Eastern days (1 post: Tue; 2: Tue and Thu; 3: Mon, Wed, Fri), at least 48 hours
   apart, weekdays only, moving past holidays.
8. **Cadence advice** (monthly): recommend keep, reduce or increase from the rules in the reference. The owner
   decides.
9. **Submit the batch** for Gate 1 approval. Nothing is drafted for an unapproved topic.

## Decision criteria

- **Evidence over hunches.** Every topic shows the signals behind it with source and date; search volume is never
  claimed unless a source gives it.
- **Writable from primary sources.** No vendor documentation, no topic.
- **Useful and on-path.** The topic answers a real learner question and connects honestly to a promotable course.
- **No overlap.** One topic per keyword and intent; an existing page on the subject means "refresh it" instead.
- **Variety.** Different templates and pillars across the week so posts do not read alike.
- **Trends are framing, not facts.** Market trends (AI, cybersecurity, cloud demand) may motivate a topic; any
  figure used in an article must come from that article's evidence pack.

## Output

A JSON array of topic cards matching [assets/topic-card.schema.json](assets/topic-card.schema.json):

```json
{"title": "Tosca vs Selenium: Which One Fits Your Test Team?",
 "angle": "A decision guide for testers choosing between codeless and coded automation",
 "keyword": "tosca vs selenium", "intent": "comparison", "timing": "evergreen",
 "template": "comparison", "course_id": 152, "pillar": "Test automation",
 "score": 71.0, "components": {"business_fit": 22.5, "us_demand": 12, "intent": 15, "gap": 15, "momentum": 0, "evidence": 6, "cluster": 5, "penalties": 0},
 "confidence": "medium",
 "signals": [{"source": "Search Console", "label": "US impressions, 90 days", "value": 40}],
 "slot": "2027-01-05T14:00:00Z", "reasons": ["Comparison intent ranks at 24 with no article answering it"]}
```

## Quality acceptance

- [ ] Every card has signals with sources, a score with components, a confidence and a reason.
- [ ] No card overlaps an existing topic or post; excluded candidates listed with their reason.
- [ ] Every course is promotable; every topic has a vendor documentation source.
- [ ] The week mixes templates and pillars; slots respect the cadence and spacing rules.
- [ ] Headlines inform, with no hype, course or enrolment wording.

## Example

Candidate "power bi embedded licensing" (news feed: a licensing change announced this week). Intent news, timing
timely → template `trend`. Evidence: the release note plus vendor documentation (2 sources) → evidence 6, momentum
from the feed. Headline: "Power BI Embedded Licensing Is Changing: What It Means for Your Apps". Course: Power BI
Embedded (Tier 1).

## Limitations

- Search Console only shows queries the site already appears for; Bing and job-posting sources need free keys not
  yet configured.
- Scores order topics; they do not predict traffic. The monthly check reports how well scores predicted results.
- No machine learning until about 100 posts exist; lessons are small, capped adjustments.

## References

- [references/topic-scoring.md](references/topic-scoring.md): score components, exclusions, penalties, confidence,
  cadence rules.
- [references/template-selection.md](references/template-selection.md): the six templates and which topic gets
  which.
- [assets/topic-card.schema.json](assets/topic-card.schema.json): output schema.
