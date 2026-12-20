# Audit check catalogue

Generated from `CHECKS` in `app/seo/audit.py` (33 checks, 20 Dec 2026). The code wins on any difference.

## Thresholds used by the checks

| Check | Flags when |
|---|---|
| `title_length` | Title under 25 or over 65 characters (target 30–60) |
| `description_length` | Description under 70 or over 170 characters (target 120–160) |
| `thin_content` | Course page or blog post with under 250 words of visible text |
| `slow_response` | Median time to first byte over 800 ms across at least 5 pages |
| `location_stuffed_title` | Title names two or more US states |
| `escaped_quotes` | A backslash before a quote mark in the title or description |

## Checks

| Check | Severity | Meaning | Fix |
|---|---|---|---|
| `firewall_blocked` | critical | The host firewall blocked the audit crawler | Whitelist the platform address in Imunify360, then re-run the audit. |
| `broken_url` | high | Page answers with an error | Restore the page or 301-redirect it to its replacement, and fix the links that point to it. |
| `canonical_broken` | high | Canonical points to a page that does not answer 200 | Point the canonical at the page itself or at a working URL. |
| `duplicate_content` | high | Identical content on more than one URL | Pick one URL; redirect or canonicalise the others to it. |
| `duplicate_course` | high | Two URLs serve the same course | Keep one URL, 301-redirect the other to it, and link only the kept URL. |
| `jsonld_invalid` | high | Structured data is not valid JSON | Fix the JSON-LD block; invalid blocks are ignored by search engines. |
| `missing_title` | high | Page has no title | Add a unique title of 30–60 characters. |
| `noindex_in_sitemap` | high | Sitemap lists a page that asks not to be indexed | Remove it from the sitemap, or drop the noindex if the page should rank. |
| `sitemap_missing` | high | No sitemap.xml | Publish a sitemap and reference it in robots.txt. |
| `canonical_missing` | medium | Indexable page has no canonical tag | Add a self-referencing canonical. |
| `course_schema_missing` | medium | Course page has no Course structured data | Add Course JSON-LD from verified catalogue facts. |
| `course_schema_weak` | medium | Course structured data is thin | Use the real course description and a provider in the Course JSON-LD. |
| `duplicate_title` | medium | Same title on several pages | Give each page its own title that names what the page offers. |
| `h1_missing` | medium | Page has no H1 | Add one H1 that names the page topic. |
| `index_php_duplicate` | medium | /index.php/ URL serves a page instead of redirecting | 301-redirect /index.php/… to the clean URL (a rewrite rule in .htaccess). |
| `location_stuffed_title` | medium | Title lists US states instead of the page topic | Use a title that names the page's topic; location lists read as spam. |
| `missing_description` | medium | Page has no meta description | Add a description of 120–160 characters that states what the visitor gets. |
| `not_in_sitemap` | medium | Indexable pages missing from the sitemap | Add them to sitemap.xml (with lastmod). |
| `redirect_chain` | medium | Redirect chain (two or more hops) | Redirect straight to the final URL. |
| `robots_missing` | medium | No robots.txt | Publish robots.txt with the sitemap line. |
| `sitemap_redirect` | medium | Sitemap lists a URL that redirects | List the final URL instead. |
| `slow_response` | medium | Server response is slow | Server-side caching for anonymous visitors (LiteSpeed cache) would cut the wait. |
| `template_change` | medium | The page template changed since the last crawl | Confirm the change was intended; it may have been made outside this project. |
| `ai_crawler_policy` | low | AI crawler access is not stated in robots.txt | Decide which AI assistants may read the site; write it down in robots.txt. |
| `description_length` | low | Description too short or too long | Aim for 120–160 characters. |
| `duplicate_description` | low | Same meta description on several pages | Write one per page. |
| `escaped_quotes` | low | Title or description shows a backslash | Remove the backslash in the site admin; the site's save adds one before quote marks. |
| `h1_multiple` | low | More than one H1 | Keep one H1; demote the others to H2. |
| `images_no_alt` | low | Images without alt text | Describe each meaningful image in its alt text. |
| `orphan_page` | low | Sitemap pages that no crawled page links to | Link them from a related page (hub, course or blog post). |
| `sitemap_no_lastmod` | low | Sitemap has no lastmod dates | Add lastmod so changes are picked up sooner. |
| `thin_content` | low | Very little text on the page | Add the facts a learner needs to decide. |
| `title_length` | low | Title too short or too long | Aim for 30–60 characters. |

## Facts as of 20 December 2026 (first live audit)

271 pages, no firewall block. 259 findings: 18 high, 82 medium, 159 low. Main items: 15 course and blog URLs
answer 404 (9 still linked); 56 titles list US states (home and All Courses included); `/blog.html` and
`/main/blog` serve the same page; 5 `/index.php/` course copies; median time to first byte about 1.1 s; 2 course
descriptions show a backslash. The live site already carries Organization and Course JSON-LD, added by its
maintainer: do not propose a second copy.
