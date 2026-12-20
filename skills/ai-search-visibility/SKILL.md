---
name: ai-search-visibility
description: Improves and measures how CyberAscent appears in AI answers and answer-style search (AEO and GEO) and builds legitimate brand authority - answer-first content blocks, AI crawler policy, entity consistency, genuine reviews and mentions, and the monthly AI question panel. Use when asked about ChatGPT, Perplexity, Gemini, Copilot or Google AI Overviews visibility, answer engines, llms.txt, FAQ blocks, brand mentions, reviews, directories, backlinks or reputation.
license: Proprietary. CyberAscent internal use only.
metadata:
  version: "1.0"
  group: "seo-growth"
  updated: "2026-12-20"
  sources: "docs/proposals/2026-12-20-wave-3-growth-strategy.md sections 9, 10 and 11; app/seo/geo.py; knowledge/geo_questions.csv; app/seo/opportunities.py (aeo, authority, course_faq)"
---

# AI search visibility and brand authority

## Purpose

Help AI assistants and answer-style search find, understand, trust and cite CyberAscent, using only tactics with
evidence behind them, and measure the result honestly. Rankings and AI citations are never promised.

## When to use

- Questions about visibility in AI assistants or AI search features.
- Proposing answer-first blocks (FAQ, "who is this for", definitions) for course pages or articles.
- Deciding the AI-crawler lines in robots.txt.
- Planning brand authority work: entity data, reviews, directories, mentions, linkable resources.
- Running or reading the monthly AI question panel.

## Inputs

| Input | Notes |
|---|---|
| Page content and structured data | As crawled |
| Verified course facts | `cyberascent-course-catalogue` |
| Question-style queries | From Search Console |
| AI-assistant referrals | GA4 sessions by source (chatgpt.com, perplexity.ai, gemini.google.com, copilot) |
| Question panel results | `knowledge/geo_questions.csv` questions with recorded answers: mentioned, recommended, cited, competitors |
| robots.txt | Current AI-crawler rules |

## Procedure

1. **Fundamentals first.** AI search features draw on the normal search index. Confirm the page is indexable,
   crawlable, has a clear title, one H1, and useful unique content (fixes go through `technical-seo-triage` and
   `on-page-seo`). There is no separate trick for AI answers.
2. **Answer-first blocks.** For question-style queries and panel questions, write short answers that lead with the
   answer in the first sentence, then the detail, using verified facts only. Format: a question as an H2 or FAQ
   item, a 40–80-word answer, a list or table where it helps. Where facts are missing (duration, prerequisites),
   leave the question out and list the missing fact.
3. **Crawler policy.** Recommend keeping AI *search* crawlers allowed; present AI *training* crawlers as a client
   policy decision with no expected visibility effect. See [references/evidence.md](references/evidence.md).
4. **Authority.** Choose actions from [references/authority-playbook.md](references/authority-playbook.md). The
   agent drafts; a human sends, posts, submits or creates accounts, after approval.
5. **Measure** with [references/measurement.md](references/measurement.md): GA4 AI referrals, Bing AI performance
   (once verified) and the question panel, reported as shares with their limits.
6. Output recommendations in the shared format (`kind` `aeo` or `authority`).

## Decision criteria

- Use the strength classes in [references/evidence.md](references/evidence.md): do **E** (established) first, **H**
  (helpful) next, **X** (experimental) only as labelled experiments, **N** (not recommended) never.
- **Verified facts only** in answers. An answer engine repeating a wrong fact is worse than no answer.
- **Never** fake reviews, incentivised reviews, bought links, link exchanges, private blog networks, automated
  outreach or community spam. Never create accounts or post on third-party sites.
- **No promises** of featured snippets, rich results, AI citations or rankings.
- **Panel numbers are trends, not market share:** a 40-question panel cannot support claims about the market.

## Output

Recommendations (shared schema), and for answer blocks the exact text:

```json
{"kind": "aeo", "target_url": "/course/actimize-training-cyberascent",
 "proposal": {"changes": [{"field": "faq_block", "before": null,
   "after": "Q: Who is NICE Actimize training for?\nA: It is for AML analysts, compliance staff and developers who work with, or will soon work with, NICE Actimize. The course is live, online and instructor-led..."}]},
 "missing_facts": ["duration", "prerequisites"],
 "bucket": "experimental", "confidence": "medium"}
```

## Quality acceptance

- [ ] Every tactic carries its strength class and the evidence for it.
- [ ] Every answer starts with the answer, uses only verified facts and passes `marketing-compliance`.
- [ ] No action sends, posts, submits or creates anything without a named human approver.
- [ ] Measurement states sources, windows and limits; no ranking or citation promise.

## Example

Panel result for "Where can I learn NICE Actimize AML online with a live instructor?": CyberAscent not mentioned in
3 of 3 runs; igmGuru and MindMajix cited. Response: (1) answer-first "who it's for / how it's taught" block on the
Actimize course page from verified facts [E/H]; (2) consolidate the four Actimize URLs so signals are not split
[E]; (3) a supporting article "Actimize SAM vs RCM" [H]; (4) entity consistency check across site, LinkedIn and
directories [E]. Not: an llms.txt file [N], or asking learners for reviews with an incentive [N].

## Limitations

- AI answers vary run to run and by location and account; API answers differ from consumer apps.
- Search Console includes AI Overviews and AI Mode traffic in its totals but does not separate it.
- Evidence for GEO techniques comes from benchmarks and correlation studies; effects are domain-dependent.

## References

- [references/evidence.md](references/evidence.md): what the evidence supports, by technique, with strength class.
- [references/authority-playbook.md](references/authority-playbook.md): legitimate authority and reputation work.
- [references/measurement.md](references/measurement.md): AI-visibility measurement and the question panel.
