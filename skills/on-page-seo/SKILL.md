---
name: on-page-seo
description: Designs exact on-page changes for cyberascent.com - page titles, meta descriptions, headings, structured data text, internal links and hub pages - keeping the client's own wording where it is sound and changing only what has a problem. Use when a recommendation needs its before/after text, when writing or reviewing titles and descriptions for course or blog pages, when planning internal links or topic clusters, or when a hub page is proposed.
license: Proprietary. CyberAscent internal use only.
metadata:
  version: "1.0"
  group: "seo-growth"
  updated: "2026-12-20"
  sources: "app/seo/opportunities.py (metadata builders); app/blog/pipeline.py (seo_meta, meta_problems, naturalize); app/seo/tickets.py (allowed fields, limits); docs/proposals/2026-12-20-wave-3-growth-strategy.md sections 8 and 10"
---

# On-page SEO

## Purpose

Produce the **exact text** of an on-page change, with its before and after, so an approver can see precisely what
will appear on the page and in Google. Prerequisites: `cyberascent-marketing-foundations`,
`cyberascent-course-catalogue`; finish with `marketing-compliance`.

## When to use

- A recommendation (from `seo-opportunity-analysis` or `technical-seo-triage`) needs its change written.
- Titles and descriptions for a course page, a page-type page (home, blog, all courses) or a blog post.
- Internal links between courses and articles; planning a topic cluster; a hub page proposal.
- Structured data text (Course description, FAQ block) that must match the visible page.

## Inputs

| Input | Notes |
|---|---|
| Current page values | Title, description, H1s, canonical, JSON-LD, links, as crawled |
| The finding(s) on the page | Which field has which issue |
| Top non-branded US queries for the page | With impressions and position |
| Verified course record | From `cyberascent-course-catalogue` |
| Existing titles on the site | To avoid creating a duplicate |

## Procedure

1. **List what is wrong, per field.** Title issues: missing, too long or short, duplicate, lists US states, lacks
   a word people search for that the verified course name contains. Description issues: missing, too long or
   short, duplicate, visible artefacts. A field with no issue is **left unchanged**.
2. **Repair before replacing.** For a title that is only too long, shorten the client's own title (brand written
   as one word, "Course" dropped from middle segments, then middle segments dropped). For a description that is
   only too long, drop trailing sentences or trailing list items. Replace only when repair cannot reach the
   target, or the text is generic, duplicated or broken.
3. **When writing new text**, follow [references/metadata-rules.md](references/metadata-rules.md): target length,
   query first, brand suffix, verified facts only, no numbers or claims the page does not support.
4. **Check uniqueness** against existing titles; vary if needed.
5. **Internal links and hubs:** follow [references/linking-and-hubs.md](references/linking-and-hubs.md).
6. **Structured data:** text in JSON-LD must match what the page shows and come from verified facts. Never add a
   second copy of markup the page already carries.
7. **Write the change** as `proposal.changes` entries (field, url, before, after) inside a recommendation, at most
   10 URLs per change, using only allowed fields.
8. **Run `marketing-compliance`** on every `after` value.

## Decision criteria

- **Minimum change that fixes the problem.** Sound copy stays. The client's wording is kept where possible.
- **Query match over cleverness.** The words a searcher uses (and the course actually covers) go first.
- **Vendor names exactly as the vendor writes them** (ACCELQ, SAP S/4HANA, Power BI).
- **No promise the page does not keep.** A description must describe what is on the page.
- **Allowed fields only:** title, meta_description, canonical, h1, robots_meta, redirect_301,
  jsonld_course_description, faq_block, internal_link, hub_page, sitemap, task.
- **New URLs** (hub pages) need a website-change approval; existing protected URLs never change.

## Output

One or more `proposal.changes` entries inside a recommendation (schema in `seo-opportunity-analysis`), and a
one-line reason per change:

```json
{"changes": [{"url": "https://www.cyberascent.com/course/accelq-training-online", "field": "title",
              "before": "ACCELQ Training Online | Codeless Automation Course | Cyber Ascent",
              "after": "ACCELQ Training Online | Codeless Automation | CyberAscent"}],
 "reasons": ["Title was 65 characters (cut off); shortened in the client's own words, vendor capitals kept."],
 "unchanged": ["meta_description: no issue"]}
```

## Quality acceptance

- [ ] Every changed field has a stated issue; unchanged fields listed as such.
- [ ] Lengths within target (title 30–60, course description 120–160, blog description 130–150 characters).
- [ ] Title contains the primary query's core words and is unique on the site.
- [ ] Only verified facts; no price, superiority, guarantee or number not supported by the page.
- [ ] Vendor names correctly written; US English.
- [ ] At most 10 URLs per change; only allowed fields; compliance passed.

## Example

**Page:** Oracle Xstore course. **Issue:** description 171 characters. **Title:** no issue (contains "POS", which
searchers use). **Change:** description only, the client's text shortened to 153 characters by dropping the last
list item: "Learn Oracle Xstore with retail POS concepts, store operations, configuration awareness, support scenarios,
real-time examples and interview preparation."

## Limitations

- Search engines may rewrite titles and snippets; a better title improves the odds, it does not control the
  result.
- Character limits approximate pixel widths; very wide letters can still be cut.
- Hub pages and FAQ blocks need course facts the client has not yet supplied for most courses.

## References

- [references/metadata-rules.md](references/metadata-rules.md): titles, descriptions, headings, structured data.
- [references/linking-and-hubs.md](references/linking-and-hubs.md): internal links, clusters, hub pages.
