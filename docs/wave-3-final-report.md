# Wave 3: final delivery report

20 Dec 2026, after the user's scope alignment ("Wave 3 — Final Acceptance and Scope Alignment"). Scope: the marketing
automation platform and its SEO, AEO and GEO capabilities, not the existing website's general security or
modernisation.

**Status:**
- Platform committed on `wave-3` and pushed to GitHub.
- Website integration committed locally on `wave-3`, not pushed.
- Nothing deployed; the live website and GA4 settings are unchanged; no paid service used.

Detail lives in the existing documents:
- `production-deployment-plan.md`
- `seo-growth-runbook.md`
- `architecture-deviations-wave-3.md`
- `ga4-configuration.md`
- `integrations.md`
- the website's `docs/ROBOTS-AI-CRAWLERS-LLMS.md`, `docs/LIVE-DRIFT-RECONCILIATION.md` and `docs/OPEN-ITEMS.md`

## 1. Completed marketing automation functionality

- **Growth agent in the existing portal, run every week:**
  - reads Search Console, GA4 and Bing (US focus);
  - crawls the live site read-only (≤ 400 pages, 2 s apart);
  - scores niche-first opportunities and competitor and content gaps;
  - raises tickets for approval.
- **Ticket preview:** every ticket carries the site's current value, the exact change and a Google-result preview.
- **Content gaps** go to the existing blog agent's topic list; there is no second content system.
- **Portal views:** executive summary, growth agent, site health, search & AI visibility (with the manual AI answer
  panel), course demand, leads & funnel, content performance.
- **Learning:** 28-day results per change feed future scoring; lessons still need the owner's acceptance.

## 2. Final SEO capabilities

| Applied automatically after approval | Released to the site's developer as a ticket |
|---|---|
| **Course:** title, meta description, H1, image alt, FAQ block (+FAQPage JSON-LD), internal links, short section. **Blog:** title, description. **17 fixed pages:** title, meta description. **Redirects:** 301 from a dead course URL to a live course | Canonicals and robots meta, Course JSON-LD fields, templates (e.g. the state-list title on 58 pages), hub pages (new URLs), merging live URLs, anything replacing the guarantee wording, characters the live database cannot store |

Website changes in the release that support crawling and indexing:
- **robots.txt:** search, AI search and user-request crawlers allowed; training crawlers refused; private paths
  listed; nothing public blocked.
- **llms.txt.**
- **Sitemap:** blog posts with `lastmod`, all course URLs kept.
- **`.htaccess` snippet:** 301 from `/index.php…` duplicates.

Relevant performance work, on the bench with mobile lab measurements:
- home LCP 26.6 s → 7.4 s, page weight 7.5 MB → 2.0 MB;
- All courses LCP 9.5 s → 4.4 s.

The fixes are image recompression, lazy loading, priority hints, one font request and a click-to-play video, with no
design change. No live gain is claimed until it is measured after the deploy.

## 3. Automated execution and rollback

The sequence is approve → apply → verify → undo:
1. Approval binds to the exact version; only the marketing owner approves, and the agent only recommends.
2. At the scheduled time, a preflight compare-and-swap checks the whole ticket. If any field changed, nothing is
   written and a conflict is reported.
3. Writes use idempotent refs (`ca-seo-{item}-{version}-{n}`); a retried write is replayed, not repeated.
4. The worker reads the rendered page; if a check fails, the whole ticket is undone automatically.
5. Business rollback is a reverse ticket, approved like any other, and never delayed by the daily limit.

Safety controls: freeze, 10 releases a day, 10 URLs per ticket. Production gates: `CA_ENV=production` +
`CA_ALLOW_LIVE_SEO_EXECUTION` on the platform, and `ca_api_seo_writes` on the website.

Real runs on the local bench, through the portal and the worker:

| Tickets | Change | Result |
|---|---|---|
| #18–#23 | Redirect, course description, course title | Applied, verified, rolled back, restored identical |
| #26–#29 | About and home titles and descriptions | Applied, verified, rolled back, restored identical (#29 approved after the daily limit and still ran at once) |
| #25 | Page edited after approval | Wrote nothing |

Failure tests: network failure mid-ticket, lost lease, worker killed with a job half-done, duplicate requests. In each
case nothing was lost and nothing was written twice.

## 4. Analytics and indexing integrations

| Integration | State |
|---|---|
| GA4 | Snippet sends `course_view`, `intent_click`, `blog_read` and `generate_lead`. `generate_lead` fires once per accepted enquiry, using a per-page submission id that is never sent. Only the six dimensions you registered are used; no personal data; GPC respected. The contact-form 404 fix is included because a contact lead could not be counted without it. The bench never loads the live tag. Post-deploy steps (DebugView, key event, internal traffic filter in Testing state first): `ga4-configuration.md` §4 |
| Search Console, GA4 (read) | Real, read-only |
| Bing | Real, read-only, cyberascent.com only, no write method. Pacing and bounded retries; missing data is never counted as zero |
| PageSpeed | Real; lab and field data kept apart. No field data exists for the site yet |
| IndexNow | Queue only verified URLs, deduplicated, daily limit. Simulated until production with a matching key file |
| Indexing | Google 15/15 priority pages indexed; Bing 19/30 crawled. No Indexing API; indexing never promised |

## 5. Final test results (after scope separation)

| Suite | Result |
|---|---|
| Platform `pytest` | **492 passed**, 0 failed |
| Website `local/test_api.py` (bench) | **93/93**: publishing, media, keep_live, SEO incl. fixed pages, scopes, CAS, replay, rate limit |
| `local/test_track.js` | **35/35** |
| Release package | 24 site files; every patch rebuilds its file from the 2 Dec baseline; no legacy security change included |
| Backup and restore | Website (43 tables + files) and platform (32 tables) restored identically |
| Secret scan | No credential value in any committed file or the package |

Evidence types:
- **Local:** the bench and unit tests.
- **Simulated:** IndexNow, and the canned Bing/PageSpeed payloads in tests.
- **Real read-only:** GSC, GA4, Bing, PageSpeed and public pages.
- **Not yet verified:** staging and production.

## 6. Repository and commit details

| Repository | Branch | Contents | Remote |
|---|---|---|---|
| `cyberascent-platform` | `wave-3` (from `wave-2`) | Growth agent, automated execution, Bing/PageSpeed/IndexNow, ops monitoring, backups, secrets kit, `compose.prod.yml`, tests, docs, 12 skills (preserved, not loaded) | Pushed |
| `cyberascent` (website) | `wave-3` (from `wave-2`) | SEO API (page type, guards), CR-002, SEO helper/model/blocks, course page hooks, sitemap, robots.txt, llms.txt, tracking snippet + footer, header (stored page meta, GA4 bench guard, fonts), contact fix, performance edits, tests, release builder, docs | Local only |
| `cyberascent` (website) | `legacy-security-fixes` (from `wave-3`) | The out-of-scope fixes for the legacy findings and their checks, kept so the work is not lost | Local only, never to be merged into the release without approval |

Excluded from Git:
- `.env`, `secrets/`, `data/`, `backups/`, `.vscode/`;
- the website's credential configs, `db/`, `uploaded/`, `release/` and `confidential/`.

## 7. Deployment requirements for our platform

Full sequence: `docs/production-deployment-plan.md`.

1. The client's written approval of the production deployment, and separately of live SEO execution with CR-002.
2. A verified backup of cyberascent.com (files + database only).
3. Read-only copies of the current live files, so the patches are merged and the maintainer's work is kept.
4. A server for the platform (decision D1).
   - Minimum: 2 vCPU / 4 GB with models hosted elsewhere.
   - Recommended: 8 vCPU / 32 GB / 120 GB with one local model.
   - These are estimates; the measured idle use is under 0.25 GB without models.
5. Fresh production secrets from `scripts/prepare_production_secrets.py`.
6. A CyberAscent-only Bing account and a restricted PageSpeed key.
7. A TLS proxy, firewall, nightly backup copied off-host, and an uptime check.
8. Imunify360 allow-listing for the server and `/api/v1/*`; confirm the host PHP version.
9. Phased SEO activation: week 1, three fixed-page descriptions at a daily limit of 2; then titles and course
   descriptions; then the rest.

## 8. Legacy website findings (separate)

Security weaknesses in the existing website, unrelated to this project, are described in a **confidential technical
note for the client and the maintainer**. The note is in the website repo's `confidential/` folder: gitignored and not
on GitHub.

The fixes we had prepared are kept on the local branch `legacy-security-fixes` and are not in the release. None of
the findings is a deployment dependency of our integration: our APIs use their own signed keys and rendered-page
verification. We are not investigating or remediating them further.

## 9. Remaining client actions

1. Written approvals: production deployment; live SEO execution + CR-002.
2. The maintainer: read-only live files for the merge; receive the confidential note.
3. Hosting for the platform (D1) and WAF allow-listing.
4. Decisions:
   - search descriptions containing the guarantee wording (2.29);
   - four inactive courses that still render (2.30);
   - the third-party home video (2.31);
   - consent banner (2.33);
   - removing `/testing/` (2.26).
5. Course facts for about 25 priority courses (2.7).
6. After the deploy: the GA4 key-event and internal-traffic steps.

Not started (out of this release): Wave 4, skill integration, paid services.
