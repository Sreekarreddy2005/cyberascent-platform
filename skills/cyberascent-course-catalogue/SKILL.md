---
name: cyberascent-course-catalogue
description: Interprets the CyberAscent course master - course status, families and priority tiers, verified course facts, page URLs - and chooses which courses may be named, linked or recommended. Use when a task mentions a course, needs course facts for copy or structured data, recommends a course at the end of an article, maps a search query to a course, or decides which course families to prioritise.
license: Proprietary. CyberAscent internal use only.
metadata:
  version: "1.0"
  group: "shared"
  updated: "2026-12-20"
  sources: "courses table (client course master); knowledge/course_decisions.csv; app/seo/families.py; app/compliance.py; app/blog/pipeline.py (related_course, recommendation)"
---

# CyberAscent course catalogue

## Purpose

Turn the course master into safe, correct marketing decisions: which course a topic or query belongs to, whether
it may be promoted, what may be said about it, and which course to recommend next.

## When to use

- A draft names, links or recommends a course.
- Copy, metadata or structured data needs course facts.
- A search query, topic or page has to be mapped to a course or a course family.
- Priorities are set across course families.

## Inputs

| Input | Notes |
|---|---|
| Course records | Fields: `source_id`, `name`, `category`, `review_status`, `duration`, `mode`, `audience`, `outcomes`, `prerequisites`, `certification`, `vendor_exam_note`, `page_url`, `flags`. In the platform: the `courses` table, loaded from the client course master |
| Course decisions | `knowledge/course_decisions.csv`: duplicates dropped, statuses changed, flags added |
| Family definitions | `app/seo/families.py`, summarised in [references/course-families.md](references/course-families.md) |
| The text, query or topic being mapped | |

Never use the internal `review_notes` field as a source of facts. It holds reviewers' remarks, not client-confirmed
information.

## Procedure

1. **Find the course.** Match on the course name, then the page URL, then the family pattern. Prefer the record
   whose `page_url` matches the page in question. If two records share a name, use the one kept in
   `course_decisions.csv`.
2. **Check the status.**
   - `REVIEW`: may be named, linked and recommended.
   - `HOLD` or `INACTIVE`: must not be named in a promoting sentence or linked. Stop and report.
   - A course flagged `generic_name` (its name is also a technology or role, such as "Cyber Security") may be
     mentioned in passing as a technology, never in a sentence that promotes training.
3. **Collect only verified facts.** Use the record's fields as given. A field that is empty is unknown: say
   nothing about it. Most records have no duration, schedule or prerequisites yet.
4. **Clean the display name.** Drop marketing tails such as "Training Online | … | Cyber Ascent". Keep the vendor's
   own capitalisation (ACCELQ, SAP, AWS). Do not change a name that is only shouted (ALL CAPS) beyond
   title-casing words longer than three letters.
5. **Assign the family and tier** using [references/course-families.md](references/course-families.md). Courses
   outside any family are Tier 2.
6. **Choose a recommendation** (when asked) with the rules below.

## Decision criteria

**Course to recommend after an article**
1. The course the topic was planned for, if it is `REVIEW` and has a page.
2. At most one second course, only when it is genuinely related: same category, `REVIEW`, has a page, and either
   shares a core term with the topic or is a curated research seed for that area. Otherwise recommend one course
   only.
3. Then the catalogue (`/all-courses`) and a demo or advisor option. Nothing else.

**Which family to prioritise**
- Tier 1 first, then Tier 2 by evidence; Tier 3 is not chased now, even with high impressions.

**What may be said about a course**
- Delivery: "live online, instructor-led" (confirmed for the catalogue).
- Certificate: "CyberAscent completion certificate" only where `certification` is filled.
- Vendor exam preparation only where `vendor_exam_note` says the course offers it.
- Anything else must be in the record. If it is not, list it as a missing fact.

## Output

For a course lookup, return JSON matching [assets/course-decision.schema.json](assets/course-decision.schema.json):

```json
{"query": "oracle xstore pos training",
 "course": {"source_id": 154, "display_name": "Oracle Xstore",
            "page_url": "https://www.cyberascent.com/course/oracle-xstore-training-online-oracle-x-store-pos-course-cyber-ascent",
            "status": "REVIEW"},
 "promotable": true,
 "family": "xstore", "tier": 1,
 "facts": {"mode": "Online – live instructor-led", "certification": "CyberAscent completion certificate"},
 "missing_facts": ["duration", "schedule", "prerequisites", "audience"],
 "second_course": null,
 "reasons": ["Name and page URL match", "Tier 1: vendor training is partner-oriented"]}
```

## Quality acceptance

- [ ] Status checked for every course named or linked; no HOLD or INACTIVE course promoted.
- [ ] Every fact traceable to a field of the record; empty fields reported as missing, not guessed.
- [ ] Links use the record's `page_url`, never a guessed or duplicate URL.
- [ ] At most two courses recommended, the second only with a stated reason.

## Example

Topic: "Tosca vs Selenium: which to learn first". Planned course: Tricentis Tosca (REVIEW, page exists).
Candidates for a second course in QA/Testing: Selenium Java (REVIEW, shares "selenium" with the topic) → recommend
it. API Testing (REVIEW, no shared term, not a seed) → do not.

## Limitations

- The course master is a client spreadsheet that changes; a stale load gives stale decisions. Check the load date
  when it matters.
- Families and tiers reflect evidence from December 2026 and are meant to be re-scored when search-volume data
  exists.
- The website may carry several URLs for one course; the catalogue names one. URL clean-up is an SEO task
  (`technical-seo-triage`).

## References

- [references/course-families.md](references/course-families.md): families, tiers, patterns and the reason for
  each.
- [assets/course-decision.schema.json](assets/course-decision.schema.json): output schema.
