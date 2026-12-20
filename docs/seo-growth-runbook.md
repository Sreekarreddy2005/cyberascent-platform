# Growth agent: operating instructions

For: the marketing owner (Uma, Srinivas) and the developer who runs the platform.
Wave 3, 20 Dec 2026 (automated execution added the same day). Local build: automated changes run against the local
test bench only. The live site is refused until the client's written approval opens the production gate.

## What it does every week

Every Monday at 02:00 US Eastern, the worker runs one job, `seo.weekly`. It has five stages, and each stage commits before the next one starts.

1. **Collect.** It pulls Search Console data: query × page, pages, queries, countries and a 180-day daily series, US-filtered where it matters. It pulls GA4 data: landing pages by channel, tracked events by page, sources (with AI assistants flagged), countries and key events. Everything is stored as one snapshot.
2. **Crawl.** It reads cyberascent.com, read-only:
   - one request every 2 s, up to 400 pages;
   - it obeys robots.txt and follows no redirects automatically;
   - it uses an honest user agent (`CyberAscent-SiteAudit/1.0`);
   - it stops at the first 403/429 or firewall challenge and says so.
3. **Audit.** It runs 33 deterministic checks: titles, descriptions (including stray backslashes), canonicals, redirects, sitemap, duplicates, Course structured data, thin content, speed, AI-crawler policy, and template drift. A URL that redirects is judged only as a redirect, and pages that already point their canonical at another URL are not counted as duplicates.
   - Findings are stored once and updated on later runs.
   - A finding that is gone on the next crawl is marked resolved.
4. **Opportunities.** It turns the data and findings into scored recommendations. The score combines fit, demand, intent, winnability, conversion and confidence, minus effort and risk. Each recommendation goes into a bucket: Critical, Quick win, Growth, Authority, Long-term or Experimental.
5. **Verify.** It reads every page a ticket touched. This also runs every day at 06:00 ET.

Other scheduled jobs:

| Job | When | What |
|---|---|---|
| `seo.site_intel` | weekly | Bing (read-only, cyberascent.com only), PageSpeed for the priority pages (mobile and desktop, cached 7 days, only missing or stale pages re-measured), and the crawl and indexing assessment (robots, AI crawlers, llms.txt, sitemap, X-Robots-Tag, soft 404s, structured data, Google URL Inspection, Bing index, IndexNow). Results: **Site health** |
| `content.publish` | when an approved ticket is due | Automated execution of the approved version (step 4 below) |
| `seo.indexnow` | daily 06:30 ET | Sends the queued IndexNow notifications (simulated until enabled) |
| `seo.measure` | daily 07:00 ET | Compares search numbers 28 days after each verified change |

The worker runs this on its own (`CA_SEO_AUTORUN=true`). To run any stage now, use **Growth agent → Run now**. Manual runs are limited to one per kind every 15 minutes.

## The weekly routine (about 20 minutes)

1. **Executive summary.** Look at the headline numbers and any red alert.
2. **Growth agent.** The ranked list and the 30-day backlog show what to do first. Open a recommendation to see:
   - the evidence (queries, impressions, position, GA4 visits);
   - the before and after for each change;
   - a Google result preview.

   Then choose one:
   - **Create ticket.** Titles, descriptions and H1s can be edited first. The ticket goes to the normal Approvals queue.
   - **Send to blog topics** (content gaps only). The question goes to Gate 1, and the blog agent writes it.
   - **Dismiss**, with a reason. The reason is kept for the next review.
3. **Approvals.** Approve or reject the ticket like any other item.
   - Approval binds to that exact version. Editing it afterwards sends it back to pending.
   - Compliance runs on the new text: no prices, no banned claims, no HOLD/INACTIVE courses.
   - Optionally set **Apply on (US Eastern)** on the ticket page *before* approving; the approval then covers that
     time. Without a time it is applied right after approval.
4. **Execution (automatic).** For the fields the website's SEO API supports, the platform applies the approved
   version by itself. The ticket page says, per change, **Automatic** or **Developer** (with the reason).
   - Just before writing, every field is read from the site again. If anything differs from the approved "before",
     **nothing is written**. The ticket shows **Conflict** and an alert is raised.
   - After writing, the rendered page is fetched and checked. If any check fails, **every change in the ticket is
     undone automatically**. The ticket shows **Failed check, rolled back automatically**.
   - Only a verified change counts as applied: **Applied and verified**.
   - Everything else (template-level fields, canonicals, robots meta, sitemap, hub pages, merges of two live URLs,
     pages whose text is in the code) is released to the developer. **Export .md** for a person, **.json** for a
     tool, as before.
5. **Next morning.** The daily verify reads every page a ticket touched, for automatic and developer changes alike:
   - **Applied and verified**;
   - **With the developer** / **Not applied yet**;
   - **Conflict**: the page shows something else, so someone changed it in the meantime. Review it before doing anything.
6. **Rolling back.** On a ticket with applied changes, **Create rollback ticket** makes a reverse ticket with the old
   values. It needs approval like any ticket, and runs with the same compare-and-swap rule: if someone changed the
   page after our change, the rollback stops with a conflict rather than overwrite their work.
7. **Results.** 28 days after a verified change (`CA_SEO_MEASURE_DAYS`), the platform compares US Search Console clicks
   and impressions for that page with the numbers saved at execution time. **Growth agent → Results after changes.**

## Safety controls

| Control | Where | What it does |
|---|---|---|
| Change freeze | Growth agent → Safety | Approved tickets wait (rechecked hourly) until the freeze is lifted. Use it during a site release or a traffic incident |
| Daily limit | `CA_SEO_RELEASE_DAILY_LIMIT` (10) | At most 10 tickets released per day; the rest wait for the next day. An approved **rollback** ticket is never held back by the limit (the freeze still applies) |
| Blast radius | `CA_SEO_MAX_URLS_PER_TICKET` (10) | A ticket touching more URLs is refused; a sitewide change must be a template ticket |
| Before-check | automatic, just before writing | Every field is compared with the approved "before". One difference and nothing is written (conflict, alert) |
| Allow-list | website `Api.php` `SEO_FIELDS` | Only course title, description, H1, image alt text, FAQ block, internal links, a short section; blog title and description; title and meta description of 17 fixed pages (home, about, all courses, blog list, contact, demos, success stories, enrol, privacy, terms, six service pages); redirects from dead course URLs. Plain text only (no HTML, no emoji), no prices, links only to the site's own pages |
| Separate key | `secrets/website-seo-api.json` (`seo-1`) | The SEO key cannot publish blog posts and the publishing key cannot change SEO fields |
| Site switch | `ca_api_seo_writes` in the site's `api_keys.php` | Off by default on the website: the site owner can stop all SEO writes without touching the platform |
| Production gate | `CA_ENV=production` **and** `CA_ALLOW_LIVE_SEO_EXECUTION=true` | Without both, the platform refuses to write to cyberascent.com (blog publishing approval does not open it) |
| Verification | automatic, after writing | The rendered page must show every new value; otherwise the whole ticket is undone |
| Idempotency | `ca-seo-{ticket}-{version}-{n}` references | A retried job never applies a change twice; the website answers "replayed" from its own change log |
| Audit | platform audit log + website `tbl_ca_seo_changes` | Every write is recorded on both sides with the same reference, the key id, and before and after values |
| Rollback | ticket page → Create rollback ticket | A reverse ticket (old values become the new ones), approved like any ticket, compare-and-swap like any change |
| Roles | Permissions | Executives and delivery support can view. Only admin and marketing owner can run, raise tickets or freeze. Approving stays with the marketing owner only (admin cannot approve: separation of duties) |

## Pages

| Page | Answers |
|---|---|
| Executive summary | How is the site doing, what needs attention |
| Growth agent | What to do next, ranked; tickets; safety |
| Site health | Every open technical finding by severity, with the affected URLs. Ignore a false positive or reopen it |
| Search & AI visibility | US clicks, impressions and position trend; branded vs non-branded; AI-assistant referrals; the AI answer panel |
| AI answer panel | 40 fixed buyer questions. Record what ChatGPT, Gemini, Perplexity, Copilot or Google AI answers, and the platform scores whether CyberAscent was mentioned, cited or recommended, and which competitors were |
| Course demand | Demand by course family (Tier 1 niche courses first) |
| Leads & funnel | Visits → course views → intent clicks → form starts → leads, and pages with organic visits but no form starts |
| Content performance | Blog posts by search performance |
| Webinar & follow-up | Placeholder for Wave 4 |

## AI answer panel (manual, free)

Asking the assistants through their APIs is paid, so it stays off until approved: `ask_via_api` refuses.

Instead, once a month:
1. Open each question.
2. Ask it in the assistant.
3. Paste the answer into **Search & AI visibility → AI answer panel**.

That is 40 questions × the assistants you check. Do it in a private browser window, signed out, with US location if possible.

## Settings that need a decision before they do anything

| Setting | State | Needed |
|---|---|---|
| `CA_ALLOW_LIVE_SEO_EXECUTION` | false | Client's written approval for automated changes on the live site, CR-002 applied, the merged website files deployed |
| `CA_INDEXNOW_ENABLED` / `CA_INDEXNOW_KEY` | off: submissions are recorded as **simulated** | A key file on the website (live change), production, and approval |
| `CA_PAGESPEED_API_KEY` | set (free quota) | A production key restricted to the API and the server (`docs/integrations.md` 2b) |
| `CA_BING_WEBMASTER_API_KEY` | set, read-only | A CyberAscent-only Microsoft account for production (`docs/integrations.md`) |
| `CA_DATAFORSEO_LOGIN` / `_PASSWORD` | empty, so off | Paid. Needs a budget decision. Everything works without it |
| AI answer panel by API | off | Paid per call. Needs approval |

## When something goes wrong

| Symptom | Meaning | Action |
|---|---|---|
| Critical finding "Audit crawler blocked by the host firewall" | Imunify360 challenged the crawler | Ask the host to whitelist the platform IP; the audit is partial until then |
| Alert "SEO ticket … was not released" | Live page changed since the ticket was made | Re-run the audit, review the recommendation, raise a fresh ticket |
| Job `seo.weekly` dead in Admin → Jobs | One stage failed after two attempts | The error is on the job. Collect errors do not stop the crawl |
| GA4 numbers zero | Service account lost access | Check GA4 → Admin → Property access for `ca-platform-reader@…` |
| Ticket "Conflict: the page changed, nothing overwritten" | Someone edited the page after the ticket was made | Look at "Now on the page" on the ticket; if the edit is right, dismiss; otherwise raise a fresh ticket from the recommendation |
| Ticket "Failed check, rolled back automatically" | The page did not show the new value after writing (cache, template change, site error) | The error is on each change; the site is back to the approved "before". Check the page, then raise a fresh ticket |
| A change says "The website refuses automated changes to this page" | Two course rows share the slug, so the site cannot tell which one the page shows | Released to the developer; the duplicate row should be cleaned up by the site owner |
| Banner "Background work is N minutes behind" | The worker is down or stuck (oldest due job 20+ minutes late) | Same as alert "Background jobs are N minutes overdue". `docker compose ps`; `docker compose logs worker --tail 100`; `docker compose restart worker`. Jobs resume where they stopped (leases expire, nothing runs twice) |
| Alert "Disk … is N% full" / "The platform database is N MB" | Disk ≥ 85% or the database above `CA_OPS_DB_ALERT_MB` | Delete old backups beyond the 14 kept, `docker system prune` (images only), check log rotation |
| Alert "No successful … run for 9+ days" | A weekly job is stuck or failing | Admin → Jobs: look at its last error; re-run it from there |
| A Bing or PageSpeed section shows "missing" | The call failed after its retries | Nothing is counted as 0. It is tried again on the next weekly run |
| Bing "not crawled" findings | Bing does not know the URL yet | Normal for new course URLs; IndexNow (once enabled) speeds this up |

## Where the code is

`app/seo/`:
- `crawl.py`, `audit.py`: the crawl and the audit;
- `intel.py`: the search data;
- `opportunities.py`: the scoring and the copy;
- `tickets.py`: the ticket, the release to the developer, the daily verify and the rollback ticket;
- `execute.py`: automated execution (plan, compare-and-swap, verification, automatic undo);
- `bing.py`, `pagespeed.py`, `discovery.py`: Bing site data, page speed, the crawl and indexing assessment;
- `indexnow.py`, `monitor.py`: search-engine notifications and the 28-day results;
- `geo.py`: the AI answer panel;
- `jobs.py`: the scheduled jobs.

Portal: `app/web/growth.py`. Tests: `tests/test_seo.py`, `tests/test_seo_execute.py`; website side: `local/test_api.py` in the website repository.
