# Artefacts and false positives

Recognise these before passing a finding on. Several were found in the first live audit (20 Dec 2026) and are now
guarded in code; keep checking for them, because a new check can reintroduce them.

| Looks like | Actually | How to tell |
|---|---|---|
| Duplicate content or duplicate title between URL A and URL B | A 301-redirects to B; the crawler stored B's content under A | A has a redirect hop and a final URL equal to B |
| Duplicate content between a page and its `/index.php/` copy | The copy's canonical already points at the clean URL | Canonical of the copy = the clean URL. The real issue is `index_php_duplicate` (should redirect), reported once |
| Broken page | A network error or timeout during the crawl | Status 0 with an error note; retry before reporting |
| Whole site "clean" | The firewall challenged the crawler | 403/429 or a challenge page early in the crawl; `firewall_blocked` |
| Hundreds of H1 or title issues | One shared template | Same value on many URLs; report as one template task |
| Missing Course structured data on a non-course URL | Page-type detection mismatch | URL pattern is not `/course/…`; set aside |
| `noindex` page listed as having no description | Checks that only apply to indexable pages | Indexable = no noindex and canonical to itself |
| Orphan page | Linked only from pages beyond the crawl limit, or from JavaScript menus | Crawl stopped at the page limit; check the menu HTML |
| Slow response | A slow moment on the host, or distance from the measuring location | One crawl; check the median and 75th percentile over several crawls |
| Template change | A deliberate change by the site's other developer | Confirm with the client; never "fix" it back |
| Text artefacts in a description (a backslash before quotes, a cut-off last word) | Real, visible defects from the site's save routine and its 255-character column | Report them; they show in search results |

When in doubt, set the finding aside with the reason and the check that would settle it.
