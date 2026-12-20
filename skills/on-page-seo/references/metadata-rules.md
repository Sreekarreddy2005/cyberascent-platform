# Metadata, headings and structured data

From `app/seo/opportunities.py`, `app/blog/pipeline.py` (`seo_meta`, `meta_problems`) and the Wave 3 strategy.

## Titles

| Page | Pattern | Length |
|---|---|---|
| Course page | `{Course} Training Online \| Live Instructor-Led \| CyberAscent`, falling back to `{Course} Training Online \| CyberAscent`, then `{Course} Training \| CyberAscent` | 30–60 |
| Course page, searched term missing | `{Course} {term} Training Online \| CyberAscent` (term only if the verified course name contains it, e.g. "POS") | 30–60 |
| Blog post | Keyword first, no brand name, no hype; the site adds its own suffix | 30–55 before suffix; 20–60 in total |
| Page-type pages | Plain description of the page (see below) | 30–60 |

Page-type titles in use (replacing the shared US-states title):
- Home: "Live Online Enterprise Software Training | CyberAscent"
- Blog: "CyberAscent Blog: IT Skills and Career Guides"
- All courses: "All Courses: Live Online IT Training | CyberAscent"

Rules: brand as "CyberAscent"; separator " | "; no state lists; no "best", "No. 1", "top"; no year stamps unless the
page is genuinely dated content.

## Descriptions

- Course page: 120–160 characters. Built from verified facts: "Live, instructor-led {Course} training online for
  US professionals. Includes a CyberAscent completion certificate. Book a demo or talk to an advisor." (certificate
  sentence only where the record has it).
- Blog post: 130–150 characters; tells the searcher what they will learn, using only what the opening and sections
  cover; **no number that is not in the introduction**; no price, filler or first person.
- Repair first: drop trailing sentences, then trailing list items (only a real list of short items; never cut at a
  comma inside a sentence), keeping 110–160 characters. Remove stray backslashes and unmatched quote marks.

## Headings

- One H1 per page, naming the page topic. Demote extra H1s (for example a form title) to H2.
- H2s promise something to the reader; no "Overview", "Introduction", "Key Features", "Conclusion".

## Structured data

- JSON-LD text must match visible content and come from verified facts.
- Course: real description (not "Introduction"), provider = CyberAscent. Duration, schedule and prerequisites only
  when the course record has them.
- FAQ blocks: answer-first, verified facts only; emit markup only where real questions and answers are on the page.
- Do not add a second copy of markup the page already carries.

## Facts as of 20 December 2026

- Google retired FAQ rich results (7 May 2026) and the Course info rich result (September 2025). Markup remains
  machine-readable; no visual result is promised.
- The live site already carries Organization and Course JSON-LD and per-course titles and canonicals, added by its
  maintainer.
