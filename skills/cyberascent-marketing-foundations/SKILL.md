---
name: cyberascent-marketing-foundations
description: Defines CyberAscent's brand, US audience, tone of voice, writing style, content quality standard and business and conversion objectives. Use before writing, reviewing or recommending any CyberAscent marketing content (blog articles, page titles and descriptions, course copy, social posts, emails), and whenever a task asks whether something fits the brand, who the reader is, or which business outcome a piece should serve.
license: Proprietary. CyberAscent internal use only.
metadata:
  version: "1.0"
  group: "shared"
  updated: "2026-12-20"
  sources: "knowledge/brand.csv; knowledge/claims.csv (approved rows); docs/editorial-research-2026-12.md; docs/proposals/2026-12-20-wave-3-growth-strategy.md sections 1, 12 and 20"
---

# CyberAscent marketing foundations

## Purpose

Give every marketing task the same picture of who CyberAscent is, who it speaks to, how it sounds and what it is
trying to achieve. Other CyberAscent skills assume this one. It holds no compliance rules (see
`marketing-compliance`) and no course facts (see `cyberascent-course-catalogue`).

## When to use

- Before producing any text a prospective learner will read.
- When judging whether a draft, a headline or a recommendation fits the brand.
- When a task needs the target reader or the business goal made explicit.

Do not use it to decide whether a claim is allowed: that is `marketing-compliance`, and compliance wins any
conflict with style or persuasion.

## Inputs

| Input | Where it comes from |
|---|---|
| Brand facts | `knowledge/brand.csv` (or the same facts supplied in the task) |
| Approved claims | Rows of `knowledge/claims.csv` with `kind = approved` |
| The task brief | Channel, purpose, reader, the page or course concerned |

If brand facts are not supplied, use the summary in [references/brand-and-audience.md](references/brand-and-audience.md)
and say that you did.

## Procedure

1. **Name the reader.** Pick the audience segment from [references/brand-and-audience.md](references/brand-and-audience.md)
   that the piece is for. One piece, one primary reader.
2. **Name the outcome.** Pick the one business outcome the piece should move, from
   [references/business-objectives.md](references/business-objectives.md): usually a course-page visit, a demo
   booking, an advisor call or an enquiry.
3. **Apply the voice.** Write or judge against the voice rules below.
4. **Apply the quality standard.** Check the piece against the content quality standard below.
5. **Hand off.** Run `marketing-compliance` on anything customer-facing before it goes to approval.

## The brand in brief

- **CyberAscent** offers live, instructor-led online IT training. Positioning: premium, practical and
  career-focused.
- **Market: United States only.** US English (en-US spelling), US Eastern and Pacific time, US examples.
- **Delivery:** live online with an instructor. The certificate is a **CyberAscent completion certificate**, never
  described as a vendor certification, accreditation or exam pass.
- **One clear call to action per piece.** Price, fee and enrolment questions go to an advisor call. Prices are
  never stated.
- **Niche first.** The company wins on specialised enterprise tools (financial-crime platforms, retail POS, ETL
  and data governance, test automation, Salesforce development) where vendor training is gated and other
  providers are generic. Broad, vendor-dominated topics are not the focus.

## Voice and style

- Natural, conversational and professional; friendly and confident; aspirational about the reader's career
  without hype.
- Speak to the reader as "you". Never label the reader in the text ("US professionals", "learners").
- Short paragraphs (2–4 sentences), one idea per sentence, plain words. Explain a technical term the first time
  it appears, in everyday language.
- Open with the reader's situation or problem, not a definition. Explain why something matters before how it
  works.
- Headings promise something to the reader ("Running many tests without waiting all day"), never documentation
  labels ("Overview", "Key Features", "Conclusion").
- Examples are clearly hypothetical ("Say your team…"). Never invent people, stories, testimonials or personal
  experience. No first person singular.
- Avoid filler and hype: "in today's fast-paced world", "delve", "unlock the power", "game-changer",
  "seamless", "cutting-edge", "revolutionise", "in conclusion", "look no further".

## Content quality standard

A piece is good enough to put before an approver when it is:

1. **Helpful:** it answers what the reader came for, early, and leaves them able to act.
2. **Accurate and specific:** every factual detail has a source; specific names, steps and limits beat general
   statements.
3. **Honest:** no promises of jobs, salaries, rankings or outcomes; no false urgency.
4. **Readable:** scannable headings, short paragraphs, lists and tables where they help.
5. **On brand:** the voice above, one CTA, US English.
6. **Proportionate:** length follows the purpose. Concise and complete beats long and repetitive.

## Decision criteria

- **Conflicts resolve in this order:** client decisions and compliance → factual accuracy → reader usefulness →
  brand voice → persuasion and SEO.
- **When the reader is unclear,** choose the working professional who already uses or will soon use the tool.
- **When a fact about the company is missing** (a duration, a schedule, a trainer's background), leave it out
  and list it as a gap. Never fill it with a plausible guess.

## Output

This skill is guidance; it produces no artefact of its own. When asked for a brand-fit check, return JSON:

```json
{"fits": false,
 "reader": "working professional adopting the tool",
 "outcome": "course_page_visit",
 "issues": [{"rule": "voice.opening", "text": "Tosca is a leading test automation tool...",
             "fix": "Open with the reader's problem: slow manual regression before each release."}]}
```

## Quality acceptance

- [ ] One named reader and one named outcome.
- [ ] US English throughout.
- [ ] No price, no invented fact about the company, no unlabelled hypothetical.
- [ ] One call to action.
- [ ] Every issue reported with the rule it breaks and a concrete fix.

## Example

**Draft headline:** "Best Collibra Training — Unlock Your Data Governance Career Today!"
**Assessment:** breaks voice (hype: "unlock", exclamation), quality (vague), and compliance ("best … training" is
a banned superiority claim).
**Better:** "Collibra for Data Stewards: What the Work Looks Like and How to Start".

## Limitations

- The brand facts are those supplied by the client on 8 December 2026; colour codes and typeface are sampled, not
  confirmed.
- Audience segments are drawn from search and analytics evidence and from competitor practice, not from customer
  interviews. Treat them as working assumptions.

## References

- [references/brand-and-audience.md](references/brand-and-audience.md): brand facts, audience segments, what each
  reader needs.
- [references/business-objectives.md](references/business-objectives.md): objectives, conversion ladder, KPIs.
