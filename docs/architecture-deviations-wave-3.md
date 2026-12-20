# Wave 3: deviations from the HLD/LLD

For: the project owner and the client's reviewers. Each entry gives what the design said, what was built, why, the
trade-offs and the benefits. No client-promised capability was removed. 20 Dec 2026.

## D-W3-1. Approved SEO changes are applied automatically (HLD 7.5)

- **Design:** the growth agent produces tickets and a developer applies them on the website.
- **Built:** for supported fields, the platform applies the approved version itself, through a signed, field-level
  website API (`/api/v1/seo/*`, CR-002). Everything else is still released to the developer as before.
- **Why:** the client's instruction of 20 Dec: "The client approves. The agent executes, verifies, monitors and
  improves." Manual application was the bottleneck; most SEO fixes are small text changes.
- **Trade-offs:**
  - A new website write path, protected like the publishing API (HMAC over method, path and body, 300 s window,
    idempotent by reference).
  - One new table pair on the website (CR-002), which needs the client's approval before going live.
  - The website code must be merged with the live drift before deploy.
- **Benefits:**
  - Changes go out at the approved time.
  - Every change is verified on the rendered page and undone automatically if the check fails.
  - Every change is recorded on both sides with the same reference.

## D-W3-2. Field-level storage instead of template or file edits

- **Built:** course title and description use the existing columns (`course_meta_title`, `course_meta_description`;
  blog equivalents). H1, image alt text, FAQ, internal links and a short section are stored in `tbl_ca_seo_fields`
  as plain values and rendered by one escaped partial (`ca_seo_blocks.php`). Dead-URL redirects use the site's own
  slug-history table (the maintainer's mechanism).
- **Why:**
  - The client asked for no unrestricted file editing, no arbitrary SQL and no free HTML.
  - Values (not markup) can be checked, compared and restored exactly.
- **Trade-offs:** each new field type needs a small website change. Page types whose text lives in code (home, static
  pages) stay with the developer.
- **Benefits:**
  - The view change is five lines, and a page with no stored value renders exactly as before.
  - No HTML is accepted, so there is no injection path.

## D-W3-3. Separate key and scopes

- **Built:** the SEO key (`seo-1`) has only the `seo` scope; the publishing key only `posts`. The site can switch SEO
  writes off on its own (`ca_api_seo_writes`).
- **Why:** least privilege. A leaked SEO key cannot publish, and a leaked publishing key cannot change SEO fields.
- **Trade-off:** one more secret to deploy and rotate.

## D-W3-4. The approved version carries the site's current values (plan at ticket creation)

- **Built:** when a ticket is created, the platform reads each field from the website. That value becomes the change's
  "before" and the compare-and-swap `expected`, inside the version the approver signs off (content hash).
- **Why:** approval binds to the exact change, including what it replaces. If the site changes later, the execution
  stops with a conflict and overwrites nothing.
- **Trade-off:** a ticket made while the website is unreachable is planned as "developer" for those fields.
  Re-creating it later plans it again.

## D-W3-5. Execution reuses the content pipeline

- **Built:** an SEO ticket is a content item. Approval, scheduling, the freeze, compliance re-checks and the job
  queue are the same as for blog posts. The executor is the `seo` connector of the publish job.
- **Why:** one approval model and one audit trail; no second engine to maintain.
- **Trade-off:** SEO-specific states (verified, conflict, failed, rolled back) live on `seo_changes`, not on the
  content item. The dashboard combines them into one stage label.

## D-W3-6. Business rollback is a reverse ticket

- **Built:**
  - **Rollback after a failed check:** automatic and immediate.
  - **Business rollback:** a reverse ticket with the old values. It is approved like any ticket and runs with the same
    compare-and-swap, so it never overwrites a later change by someone else.
- **Why:** the client asked for rollback with approval that does not overwrite later changes.

## D-W3-7. Deterministic first, AI selectively

- **Built:** the crawl, the audit, scoring, titles and descriptions (from course facts and query data), dead-URL
  matching, PageSpeed, Bing and the discoverability verdicts are deterministic code. The only AI use in Wave 3 stays
  the existing blog agent.
- **Why:** reproducible results, no cost per run, and nothing invented.
- **Trade-off:** copy is plainer than a model would write. The approver can edit it before approval.

## D-W3-8. Bing read-only; IndexNow simulated; no Google Indexing API

- **Bing:** read methods only, from an allow-list, locked to `https://www.cyberascent.com/`. The account-wide
  `GetUserSites` is never called. No submission or other write calls.
- **IndexNow:** queued after a verified change or publication, with dedupe, a daily limit, retries and history.
  Submissions are recorded as *simulated* until the key file is on the website and production is approved.
- **Google Indexing API:** not used. Google limits it to job postings and livestreams.

## D-W3-9. Reusable skills preserved, not integrated

- `skills/` (12 skills) stays as files, as instructed.
- No loader, registry, gateway change or prompt replacement. Integration is listed as a future enhancement.

## D-W3-10. The SEO API resolves a course exactly as the page does

- **Built:** the API reads the course through the page's own model call (`Course_model::getAllCourses`, first row).
  It refuses (409) when two rendered rows share a slug.
- **Why:** found during the end-to-end test. Four slugs have a second, unrendered row in `tbl_courses`. A plain
  slug lookup read and wrote the wrong row; verification would have caught it, but the API must not guess.

## D-W3-11. Fixed site pages are a third SEO target (final pass, 20 Dec)

- **Built:** page type `page`: title (≤ 70) and meta description (≤ 170) of 17 fixed pages (home, about, all courses,
  blog list, contact, demos, success stories, enrol, privacy, terms, six service pages), each with a stable id that is
  never reused (self-service and current openings are left out: pricing and job pages). Stored in
  `tbl_ca_seo_fields`; `header.php` renders the stored value only where the controller sets none. Same CAS, log,
  rendered-page verification and rollback as courses and posts. 4-byte characters (emoji) are refused on both sides:
  the live connection is 3-byte `utf8`, so they would be cut.
- **Why:** the weekly audit found the generic state-list title on 58 pages and weak titles on fixed pages; without this
  every fix was a manual ticket.
- **Trade-off:** one more allow-listed target in `header.php` (a file the maintainer also edits). Still no file
  edits, SQL or free HTML from the platform.

## D-W3-12. An approved rollback is not held back by the daily limit

- **Built:** `guard_release` exempts rollback tickets from the daily execution limit (10). The freeze still stops
  everything.
- **Why:** found in the end-to-end test: a rollback approved late in the day waited until the next day, leaving a
  change the owner had rejected on the site. Undoing is always the safer direction.

## D-W3-13. Network failures are retried within bounds

- **Built:** `net.fetch_retrying`: up to 3 attempts for a network error or HTTP 429/500/502/503/504, 2 s then 8 s,
  `Retry-After` up to 60 s; refusals never retried. Used by the Bing and PageSpeed collectors. The SEO executor relies
  on the job queue instead (lease, retry, idempotent refs), tested with a network failure in the middle of a ticket:
  no write is doubled.

## D-W3-14. Operations monitoring inside the platform, not a separate tool

- **Built:** `app/ops.py`, run every 10 minutes by the worker: stalled worker (oldest due job 20 minutes late), dead
  jobs, disk ≥ 85%, database size, weekly jobs not run for 9 days, pruning of succeeded jobs after 90 days. Alerts are
  deduplicated and shown in the portal; a banner says when background work is behind. Container health checks (web
  `/healthz`, worker heartbeat file), memory limits and log rotation in `compose.yml`.
- **Why:** HLD assumed an external monitoring service; none is approved or paid for. Off-host alerting (email or
  uptime check) remains a production step (`docs/production-deployment-plan.md`).

## D-W3-15. Legacy website findings kept out of the release (scope alignment)

- **Decision (user, 20 Dec):** the project delivers the marketing platform and its SEO capabilities, not a security
  remediation or modernisation of the existing website.
- **Done:** security weaknesses of the existing site found during the assessment are documented in a confidential
  note for the client and the maintainer; the fixes prepared locally are kept on a local website branch
  (`legacy-security-fixes`, not pushed) and are **not** in the release package.
- **Kept in the release:** only what our integration needs: the signed, scoped APIs and their validation; the contact
  redirect fix (without it a contact enquiry can never count as a GA4 lead); the GA4 guard on the test bench.
- **Dependency check:** none of the findings affects our APIs, approvals, automated execution or analytics, which use
  their own keys and rendered-page verification.

## D-W3-16. Performance: targeted fixes, design unchanged

- **Built:** recompressed images with the same names, lazy loading below the fold, `fetchpriority` on the first slide
  and banner, one font request instead of several, and a click-to-play facade for the home video. No framework,
  library or design change; old jQuery/Bootstrap reported, not upgraded (that is the maintainer's call and a bigger
  test).
