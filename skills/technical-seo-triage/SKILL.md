---
name: technical-seo-triage
description: Interprets technical SEO audit and crawl findings for cyberascent.com - separates real defects from crawler artefacts, ranks them by impact, groups them into fixable tasks, writes developer-ready fixes, and says how the next crawl will verify each fix. Use when reading a site audit, a crawl export or a Search Console coverage problem, when a finding looks wrong, or when preparing technical tasks for the site developer.
license: Proprietary. CyberAscent internal use only.
compatibility: Works from audit findings and stored crawl data; it never needs to fetch the live site itself.
metadata:
  version: "1.0"
  group: "seo-growth"
  updated: "2026-12-20"
  sources: "app/seo/audit.py (33 checks); app/seo/crawl.py; docs/seo-growth-runbook.md; cyberascent/docs/LIVE-DRIFT-RECONCILIATION.md; first live audit 20 Dec 2026"
---

# Technical SEO triage

## Purpose

Turn a list of audit findings into a short, correct, prioritised set of technical tasks. Most of the value is in
**not** passing on false findings and in grouping many symptoms into one fix.

## When to use

- After each weekly crawl, to review new and changed findings.
- When a finding looks surprising or too numerous to be true.
- When preparing technical tasks or a ticket for the site developer.
- When Search Console reports a coverage or indexing problem.

## Inputs

| Input | Notes |
|---|---|
| Open findings | Check id, severity, URL(s), detail, evidence, first and last seen |
| Crawl pages | Status, redirects, final URL, canonical, robots, title, description, H1s, JSON-LD types, links, timing |
| Previous crawl | For changes and template drift |
| Search Console data | Impressions per URL, to weigh impact |

## Procedure

1. **Check the crawl itself first.** If the crawl was blocked (403/429 or a challenge page) or stopped early, the
   absence of findings means nothing. Report the block (`firewall_blocked` is critical) and stop.
2. **Rule out artefacts** with [references/false-positives.md](references/false-positives.md). Typical ones: a
   redirected URL judged as a page, a canonicalised copy counted as a duplicate, a network error counted as a
   broken page, a page type the check was not meant for.
3. **Look up each real finding** in [references/check-catalogue.md](references/check-catalogue.md): what it means,
   its default severity and the standard fix.
4. **Adjust impact by evidence.** Raise priority when the URL has search impressions, is a Tier-1 course page, or
   is linked from many pages; lower it for pages nobody can reach (job-application forms, test pages).
5. **Group into tasks.** One task per root cause, not per URL: "15 course URLs answer 404" is one redirect plan;
   "56 titles list US states" is one template fix.
6. **Write the fix for the site developer:** what to change, where (template, controller, `.htaccess`, admin
   field), which URLs, how to test, and the risk. Respect the constraints below.
7. **State the verification:** the finding resolves on the next crawl; for redirects and canonicals, name the URL
   and expected status.

## Decision criteria

- **Severity order:** critical (the audit or indexing is blocked) → high (errors, duplicates, invalid data that
  split or lose signals) → medium → low. Within a level, pages with impressions first.
- **Someone else also changes this site.** A `template_change` finding, or a difference between the live site and
  the project's snapshot, must be confirmed with the client before any fix; never propose overwriting live files
  with older copies.
- **Protected URLs never change:** `/blog.html`, `/blog-details/{id}`, `/main/blog/{page}`. New URLs may be added;
  others move only through an approved 301 plan.
- **Nothing is removed from course pages** (client decision), including wording we would not write ourselves.
- **No guessing at causes.** If the evidence does not show why, say what to check, not what is wrong.
- **One fix, one owner.** The platform never edits the site; every task is applied by the site developer after
  approval.

## Output

A list of tasks, each a recommendation in the shared format (`seo-opportunity-analysis`,
`assets/recommendation.schema.json`) with `kind` set to `technical` or `consolidate`, plus a triage note for every
finding set aside:

```json
{"tasks": [{"kind": "technical", "title": "Page answers with an error (15 URLs)",
            "issue": "/course/oracle-xstore: 404, linked from 1 page. /course/mulesoft: 404. ...",
            "action": "301-redirect each to its current course page (map attached); remove or update the 9 internal links.",
            "effort": "M", "risk": "low", "measurement": "Next weekly crawl: each URL answers 301 to a 200 page.",
            "bucket": "critical"}],
 "set_aside": [{"check": "duplicate_content", "urls": ["/course/accelq", "/course/accelq-training-online"],
                "reason": "The first URL 301-redirects to the second: a redirect, not a duplicate."}]}
```

## Quality acceptance

- [ ] Crawl completeness checked before any conclusion.
- [ ] Every set-aside finding has a stated reason.
- [ ] Tasks grouped by root cause; each names the files or settings to change and the test.
- [ ] No task changes a protected URL, removes course-page content or overwrites live work.
- [ ] Each task says how the next crawl proves it fixed.

## Example

Findings: 11 `duplicate_content` groups. Triage: 3 groups are a URL that 301-redirects to its target (artefact);
4 are `/index.php/course/x` copies whose canonical already points at `/course/x` (handled by the
`index_php_duplicate` task, not a separate one); 1 is `/` and `/index.php` with the canonical on `/` (consolidated);
3 are real (`/blog.html` = `/main/blog`; two groups of identical job-application pages). Output: 1 task for the
real duplicates, the `.htaccess` rewrite task for `/index.php/`, and 7 set-aside notes.

## Limitations

- The crawl reads up to a page limit and honours robots.txt; pages beyond it are not audited.
- Response times are measured from wherever the platform runs, not from US visitors; use them as a trend.
- The audit sees the HTML the server sends; content added by JavaScript after load is not seen.

## References

- [references/check-catalogue.md](references/check-catalogue.md): all 33 checks with severity, meaning, fix and
  thresholds.
- [references/false-positives.md](references/false-positives.md): artefacts and how to recognise them.
