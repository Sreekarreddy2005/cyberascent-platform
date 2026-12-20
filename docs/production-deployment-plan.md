# Production deployment plan (website + platform)

Scope: the marketing automation release only. Legacy website security findings are outside it (separate
confidential note; user decision of 20 Dec 2026) and none is a deployment dependency of our integration.

**Status: prepared, not started.** Nothing here may run until (1) the client's written approval of the production
deployment itself (approval of the functionality is not that), (2) a verified backup, and (3) the user's explicit word.
Each step says who does it: **[A]** can be scripted or done by Claude on the user's instruction, **[U]** needs the
user's own access or decision, **[C]** needs the client or the site's maintainer.

## Architecture in production

| Part | Where | Notes |
|---|---|---|
| Website | Existing cPanel host (LiteSpeed, PHP, MariaDB), cyberascent.com only | Unchanged architecture. Files changed by patch, never by uploading our snapshot copies |
| Platform | One Linux server (decision D1, not yet bought: paid infrastructure needs approval) running Docker Compose: `db`, `web`, `worker`, `migrate` | `compose.yml` + `compose.prod.yml`. Portal behind a TLS reverse proxy (Caddy or nginx) on the same host |
| Models | Local Ollama on the same server, or a separate model host (D1) | Hosted providers stay disabled in the gateway until approved |
| Backups | Platform: nightly `scripts/backup_platform.sh`, copied off the server. Website: cPanel backup of cyberascent.com files + database only | Never a full-account backup (13 domains) |

### Resources

Measured on the local bench (20 Dec 2026, idle and during the end-to-end run):

| Item | Measured |
|---|---|
| Worker memory | 67.5 MiB (limit 1 GiB) |
| Web memory | 85 MiB (limit 512 MiB) |
| Database memory | 54 MiB (limit 1 GiB); database size 27 MB after four weeks of local data |
| Images | platform image 568 MB; postgres:17 696 MB |
| Logs | capped at 50 MB per service by rotation |
| One local model loaded | 5.3–6.6 GB (`qwen3.5:9b` writer/planner, `ministral-3:8b` verifier); budget 9 GB, one resident at a time |
| Article generation | about 16 minutes per article on a 16 GB laptop with swap (earlier report) |

Estimated (not measured on a server):

| Configuration | CPU | Memory | Disk | Fits |
|---|---|---|---|---|
| **Minimum**, models elsewhere (separate model host or an approved hosted model) | 2 vCPU | 4 GB | 40 GB SSD | Portal, worker, database, crawling, SEO execution, backups (14 kept) |
| **Recommended**, models on the same server, CPU only | 8 vCPU | 32 GB | 120 GB SSD | Above plus one 9B model resident (about 7 GB) with room for the database cache. CPU decoding is slower than the laptop's GPU: expect 30-60 minutes per article, acceptable for 3 posts a week (estimate; measure on the server before committing) |
| Faster generation | GPU server or approved hosted model | — | — | Paid; needs a budget decision |

Network: outbound HTTPS only (Google APIs, Bing, PageSpeed, the website, IndexNow); inbound 443 for the portal.
External API use per week (measured on the bench): Bing about 40 calls, PageSpeed 24 calls, Search Console and GA4
a few dozen calls; all free quotas. Worker concurrency: one worker, one job at a time (enough: the busiest week has a
few hundred short jobs); a second worker is safe (row locks, leases) if ever needed.

## The 15 steps

### 1. Pre-deployment checks [U][C][A]

- [C] Client's written approval of the production deployment, CR-001 on live, and separately CR-002 + automated SEO
  execution (`OPEN-ITEMS.md` 1.9). WhatsApp: out of this release.
- [U] Host PHP version confirmed (CodeIgniter 3.0.0 sessions; `CLAUDE.md` known conditions).
- [C] Live source files obtained read-only (list in `cyberascent/docs/LIVE-DRIFT-RECONCILIATION.md` §6) and merged
  (§4 there). [A] merge, re-test on the bench, show the merged diff to the maintainer.
- [A] Final test run on the merged tree: `local/test_api.py`, `local/test_track.js`, platform `pytest`.
- [U] Production server bought and reachable (D1), DNS name for the portal, Imunify360 allow-listing of the server's
  address and `/api/v1/*` (host support ticket).

### 2. Maintenance window and change freeze [U][C][A]

- [C] Agree a low-traffic window (US night: early morning IST) and tell the maintainer: **no edits to the site during
  the window**.
- [A] In the platform: Growth agent → Safety → **freeze on** before starting; blog schedule empty for the day.
- No maintenance page is needed: each website file changes in seconds and is independently reversible.

### 3. Backup and restore verification [U][A]

- [U] cPanel: back up cyberascent.com's `public_html` and its database only (download both; never a full-account
  backup). Record sizes and the time.
- [A] Restore test of that backup on the bench (`local/backup_restore_check.sh` method: restore into a throwaway
  MariaDB, compare row counts and checksums). Do not continue until it passes.
- [A] Platform: `scripts/backup_platform.sh` then `scripts/restore_check_platform.sh` (tested 20 Dec: 32 tables,
  alembic 0006, restore identical).

### 4. Database migration (website) [U]

- CR-001 files 001-005 through phpMyAdmin (cyberascent.com database only); 006 only after the staging comparison.
- CR-002 (two new tables) only with the SEO approval. Each file is repeatable (`IF NOT EXISTS`); each has a down file.
- Verify with the queries in `migrations/cr-001/README.md` and `migrations/cr-002/README.md`.

### 5. Website deployment [U]

From `release/wave-3/` (built by `sh local/build_release_package.sh`; every patch applies to the 2 Dec baseline and
reproduces our files byte for byte):

1. Upload the **merged** files (never our snapshot copies) and the new files: `Api.php`, `Ca_html_sanitizer.php`,
   `ca-track.js`, `llms.txt`; the SEO files only with CR-002.
2. `robots.txt` (live still equals the snapshot: check on the day).
3. The `/index.php` 301 snippet pasted into the live `.htaccess`.
4. Optimised images (same names), after backing up the originals.
5. In the live `config.php`: add `api/.*` to `csrf_exclude_uris` (edit in place).

### 6. Platform deployment [U][A]

- [U] Server: Docker Engine + Compose plugin, `systemctl enable docker` (services come back after a reboot:
  `restart: unless-stopped`), a non-root deploy user, firewall: 22 (restricted), 80/443 only.
- [A] Copy the repository at the approved commit (Git clone of the reviewed branch); no `.env`, `secrets/`, `data/`
  or `backups/` travel with it.
- [U] TLS reverse proxy to `127.0.0.1:8000` (Caddy: two lines with automatic certificates).
- [A] `docker compose -f compose.yml -f compose.prod.yml up -d --build`; `migrate` runs first.
- [A] Cron (deploy user): `scripts/backup_platform.sh` nightly at 02:30 UTC, then copy the newest dump off the server
  (the user's choice of storage); weekly `docker image prune -f`.

### 7. Production secrets [U][A]

- [U] On the server: `python scripts/prepare_production_secrets.py /srv/ca-secrets-<date>` (new values only, mode
  600, nothing printed). Move: `platform.env.secrets` into `.env`; the three JSON files into `secrets/`;
  `api_keys.php` to the website's `application/config/` over SFTP/cPanel (scopes separated,
  `ca_api_seo_writes = FALSE`); the IndexNow key file is kept for step 12.
- [U] New Google service-account key; Bing key from the CyberAscent-only Microsoft account; production PageSpeed key
  restricted to the API and the server's address (`docs/integrations.md`). Then disable the development keys.
- [A] Check: `.env` and `secrets/*` mode 600, owned by the deploy user; `git status` clean of secrets.
- Live flags at this step: `CA_ALLOW_LIVE_PUBLISH=false`, `CA_ALLOW_LIVE_SEO_EXECUTION=false`,
  `CA_INDEXNOW_ENABLED=false`.

### 8. Health checks [A]

- `docker compose ps`: `db`, `web`, `worker` healthy (web `/healthz` checks the database; worker heartbeat).
- `https://<portal>/healthz` through the proxy; HSTS and secure cookies present (`CA_ENV=production`).
- Website, from the server's address: `GET /api/v1/health` answers 200 (open by design, SPEC-001 item 12; shows
  only ok/time/db), so the WAF lets the server through. A **signed** `GET /api/v1/seo/pages/page/home` with the new
  SEO key answers 200; the same request unsigned answers 401, and signed with the publishing key answers 403 (scope).
- Jobs page: no dead jobs; the "Background work is behind" banner absent.

### 9. Initial smoke tests [A][U]

- Signed API checks from `local/test_api.py` against the live site, read-only ones first (health, GET post, GET SEO
  page snapshot).
- [U] With `CA_ALLOW_LIVE_PUBLISH=true` (blog approval): one end-to-end post published and unpublished; then false
  again until the first scheduled post.
- Public pages: home, a course page, a blog post, `/blog.html`, `/blog-details/{id}`, `/main/blog/2` (protected
  URLs) answer 200 and look the same; contact form success lands on `/contact-us.html`; admin login still works;
  `/index.php/all-courses` answers 301 to `/all-courses`.

### 10. GA4 tracking verification [U]

`docs/ga4-configuration.md` §4: Tag Assistant + DebugView; one real test enquiry gives exactly one `generate_lead`;
the six parameters only; GPC sends nothing. Then mark `generate_lead` as a key event (once per event). Internal
traffic filter in Testing state first.

### 11. robots.txt and sitemap verification [A][U]

- [A] `https://www.cyberascent.com/robots.txt` equals `site/robots.txt`; `sitemap.xml` lists the blog posts with
  `lastmod` and all course URLs; every sitemap URL answers 200 (the platform's weekly crawl does this).
- [U] Search Console: Sitemaps → resubmit `sitemap.xml`; robots.txt report shows the new file. Bing Webmaster: the
  same. URL Inspection on two pages: "URL is available to Google".

### 12. IndexNow activation [U][A]

Only after step 11 passes: upload the key file from the kit to the site root, check it answers exactly the key, set
`CA_INDEXNOW_KEY` and `CA_INDEXNOW_ENABLED=true`, restart the worker. Only URLs whose change was verified on the
rendered page are submitted (deduplicated, at most 100 a day). Indexing is never guaranteed.

### 13. Controlled automated SEO activation [U][C][A]

Only with the client's written approval of automated SEO execution and CR-002 applied.

| Phase | Duration | Scope | Gate to next phase |
|---|---|---|---|
| 0 | day 1 | Website `ca_api_seo_writes = TRUE`; platform `CA_ALLOW_LIVE_SEO_EXECUTION=true`; daily limit **2**; freeze off | — |
| 1 | week 1 | **3 tickets, low-risk only**: meta descriptions of fixed pages (about, contact, privacy), one at a time, approved by the marketing owner | Each applied, verified on the rendered page, nothing else on the page changed (crawl diff), one rollback exercised and verified |
| 2 | weeks 2-3 | Titles of fixed pages and course meta descriptions, up to 5 per week | No conflict or failed check that was not explained; Search Console shows no new errors |
| 3 | week 4+ | All supported types (H1, alt text, FAQ, internal links, sections, redirects), daily limit back to 10 | Weekly review of the 28-day results |

The freeze, the daily limit, compare-and-swap and automatic undo stay on in every phase.

### 14. Post-deployment monitoring [A][U]

- Platform alerts (portal): worker stalled, dead jobs, disk ≥ 85%, database size, stale weekly data; Docker restarts
  a stopped service; log rotation caps disk use.
- [U] Off-host check (free): an uptime monitor on `https://<portal>/healthz` and on the website home page that
  emails the user, because a dead server cannot raise its own alert.
- First week daily, then weekly: Jobs page, Growth agent → tickets, Site health, Search Console coverage, GA4
  `generate_lead` count vs the advisors' enquiry count.

### 15. Rollback criteria and sequence

**Roll back** (no discussion needed) if: a protected URL stops answering 200; a page renders an error or a broken
layout; the contact, demo or enrol form stops working; admin login stops working; the API accepts an unsigned write;
GA4 stops receiving `page_view`; a live SEO change shows anything other than its approved value.

**Sequence (reverse order, each step independent):**

1. Platform: freeze on; `CA_ALLOW_LIVE_SEO_EXECUTION=false`, `CA_ALLOW_LIVE_PUBLISH=false`; website
   `ca_api_seo_writes = FALSE`. Stops every write within a minute.
2. SEO changes: rollback tickets for applied changes (exempt from the daily limit), or restore `tbl_ca_seo_fields`
   from the backup. With the table empty every page renders exactly as before.
3. Website files: put back the backed-up copy of each changed file (all from step 3). `.htaccess`: remove the added
   lines. Images: restore the originals.
4. Database: CR-002 down file, then CR-001 down files in reverse order (each tested round-trip on the bench).
5. Platform: `docker compose down` (data volume kept); restore from the latest dump with `pg_restore` if needed.
6. Record what happened in `OPEN-ITEMS.md` and tell the client.

## What can be automated

| Automated (scripts in the repos) | Needs the user or the client |
|---|---|
| Release package and patch check (`local/build_release_package.sh`) | Written approvals; window agreement with the maintainer |
| Backup + restore check (`local/backup_restore_check.sh`, `scripts/backup_platform.sh`, `scripts/restore_check_platform.sh`) | cPanel backup download, phpMyAdmin migration, file upload (no deploy from the repository) |
| Secret generation (`scripts/prepare_production_secrets.py`) | Running it on the server, moving the files, rotating Google/Bing/PageSpeed keys |
| Platform start, health checks, smoke tests, sitemap/robots checks, monitoring alerts | Server purchase, DNS, TLS proxy, firewall, WAF allow-listing |
| SEO execution, verification, rollback, IndexNow (after the flags) | GA4 key event and filters; Search Console and Bing resubmission |
