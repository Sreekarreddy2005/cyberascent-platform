# Search intent and page mapping

From the Wave 3 strategy section 6 and `app/seo/opportunities.py` / `app/research/topics.py`.

## Intent classes

| Intent | Signals in the query | Example |
|---|---|---|
| Transactional | training, course, classes, online, institute, bootcamp | "oracle xstore pos training" |
| Commercial investigation | best, vs, versus, certification, compare, alternatives | "tosca vs selenium", "activematrix bpm alternatives" |
| Informational | what is, how to, how do, tutorial, guide, examples, roadmap, syllabus | "what is api testing in software" |
| Career | jobs, career, become, salary, interview, questions | "how to become an sdet" |
| News | new, latest, release, launch, deprecated, retired, change | "power bi embedded licensing change" |
| Navigational (branded) | cyberascent, cyber ascent | Excluded from demand analysis |

A query can carry two signals ("selenium certification course"); the transactional word decides the page.

## One page per intent

| Intent | Page that owns it | Skill that designs the change |
|---|---|---|
| "X training / course online" | The existing course page | `on-page-seo` |
| "X certification", "how to become X" | Blog career guide linking to the course | `editorial-planning`, `blog-writing` |
| "X vs Y", "X tutorial", "what is X" | Blog explainer, comparison or how-to | `editorial-planning`, `blog-writing` |
| Family level ("SAP finance training") | Hub page, only with at least 4 courses in the family and a distinct query | `on-page-seo` (needs website approval) |
| "X jobs", "X salary" | Career guide; salary only as attributed official statistics | `blog-writing`, `marketing-compliance` |

## Cannibalisation guard

- One primary query per URL. If two of our URLs rank for the same query, recommend consolidation (approved 301 and
  canonical) or differentiation, never a third page.
- Duplicate course URLs (several addresses for one course) are consolidated through an approved redirect plan,
  not by changing protected URLs (`/blog.html`, `/blog-details/{id}`, `/main/blog/{page}` stay).
