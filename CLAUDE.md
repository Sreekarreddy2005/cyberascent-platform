# CLAUDE.md — CyberAscent platform

The AI marketing platform for cyberascent.com: approval portal, job engine, model gateway, knowledge base,
analytics. The website itself lives in the separate `cyberascent-site` repository (`~/Projects/cyberascent`);
its `CLAUDE.md` holds the client context, the authorisation boundary and the website rules. **Read both.**

**Keep this file current.** Every change to code, schema, setup or a decision is recorded here
(*Work log* and wherever else it applies) in the same piece of work.

## Hard rules (from the project; never relax them)

1. **No prices, ever.** No agent, prompt, template or message may state a price, fee, discount or payment
   term. `app/compliance.py` blocks them on every content version; the knowledge loader refuses rows with them.
   One exception (approved 8 Dec 2026): a US-dollar figure inside a sentence that is an attributed official salary
   statistic (salary word + BLS/O*NET/OEWS + no promise wording). Salary or placement guarantees stay banned.
2. **Nothing publishes without human approval.** Approval binds to the exact version (id + SHA-256).
   Editing creates a new version and returns the item to pending. The publish job re-checks the approval
   inside its own transaction. Only `marketing_owner` decides.
3. **Every write is idempotent.** Jobs have unique business keys; publishing uses `external_ref`.
4. **Never commit secrets.** `.env` and `secrets/` are ignored. The Google key is
   `secrets/google-service-account.json`. If a secret is committed: say so, purge history, rotate.
5. **No production or paid infrastructure** without the client's written approval. Runs locally until
   hosting is decided (decision D1). **Local Ollama models only**; hosted providers are disabled in the gateway
   (`ProviderDisabled`) until the hosted benchmark and production model are approved.
9. **Two approval gates for the blog.** Gate 1: the marketing owner approves a topic before any drafting.
   Gate 2: the exact package version **and its publish time** (`approvals.scheduled_for`). The worker publishes
   only that version, never early, and only within the grace window (12 h evergreen, 3 h time-sensitive).
10. **The live website is refused** by the connector unless `CA_ENV=production` and
   `CA_ALLOW_LIVE_PUBLISH=true`, both of which need the client's written approval.
6. **Ask before adding dependencies.** Approved list is `pyproject.toml`. Charts are hand-written SVG
   (`app/web/static/charts.js`), no chart library.
7. **US market only; no payments.** Client decisions of 8 Dec 2026: content, timing and SEO target US
   learners only. No payment integration (Razorpay is out); price or enrolment questions go to an advisor
   call. Nothing is removed from the existing course pages on the website.
8. **Only cyberascent.com.** The GA4 property is 535352480 (`G-ENJ51X9R99`); Search Console must be the
   main property (`sc-domain:cyberascent.com` or `https://www.cyberascent.com/`), never a subdomain funnel.
   Keep the client's GA4 property and settings as they are (client instruction, 4 Dec 2026).

## Stack

Python 3.12 · FastAPI + Jinja (server-rendered, no build step) · PostgreSQL 17 (also the job queue) ·
Docker Compose (`db`, `migrate`, `web`, `worker`) · Ollama for free local open-weight models in development.

```
app/
  config.py        settings (env vars, prefix CA_)
  models.py        all tables; changes need an Alembic migration (migrations/versions)
  security.py      argon2id passwords, TOTP 2FA (no code reuse), server-side sessions, lockout
  permissions.py   the permission matrix — one place
  audit.py         append-only audit trail (DB trigger rejects UPDATE/DELETE)
  compliance.py    the guard: prices, banned claims, catalogue loaded
  approvals.py     versions, approve/reject/reopen/batch, re-check
  jobs/            queue (SKIP LOCKED, leases, backoff, dead letter, replay), worker, handlers
  gateway/         model gateway: tasks → roles (planner, writer, verifier, structured) → models (CA_MODEL_ROLES);
                   one local model resident at a time (unload on switch, warm between consecutive calls, memory
                   budget, truncation flag, one retry); USD prices, metering, monthly + per-article caps
  secretbox.py     AES-256-GCM for TOTP secrets (keys in secrets/totp-keys.json, rotation by key id)
  net.py           SSRF-safe fetcher: https, allow-list, public IPs pinned (no DNS rebinding), redirects, caps
  research/        collectors (GSC, Stack Exchange, Wikipedia, RSS, competitor sitemaps, BLS; Bing/USAJOBS/O*NET
                   need keys) and topic scoring + Gate 1
  blog/            evidence pack (seed vendor docs + related pages found from their links, headed passages),
                   staged pipeline (plan → write → edit → verify → repair → metadata, checkpointed), validators,
                   Markdown render + nh3, branded images, editorial calendar (US ET), cadence, performance;
                   learning.py (weekly review → causes → lessons → revisions) and revise.py (revisions of live posts)
  connectors/      website.py: the signed publishing API (media, draft, publish, verify, unpublish, in-place revise)
  knowledge/       CSV loaders for courses, claims, brand
  baseline/        Search Console + GA4 read-only capture, tracking-gap check
  analytics.py     dashboard read model (range vs previous range)
  web/             FastAPI app, templates, static (app.css, charts.js, app.js)
  cli.py           operator commands
knowledge/         client knowledge files (committed, reviewed): claims.csv, brand.csv, course_decisions.csv,
                   sources.csv (curated research sources), brand/logo.png (from the website's site/images)
scripts/           build_course_csv.py: client course workbook -> data/knowledge/courses.csv (offline step)
tests/             pytest against a real PostgreSQL (ca_platform_test)
```

## Roles (HLD §9.5)

`admin` (configuration, users, jobs, caps; does not decide content) · `marketing_owner` (decides content,
no lead contact details) · `sales` (leads with contact details) · `executive` (aggregates only) ·
`delivery_support` (time-boxed 14 days, audited). Matrix: `app/permissions.py`, proven by `tests/test_web.py`.

## Knowledge base (client inputs)

| File | Source | Loaded with |
|---|---|---|
| `knowledge/claims.csv` | Brand kit pp. 2–3: 15 approved claims, 11 banned claims (regex) with their "use instead" | `load-knowledge claims` |
| `knowledge/brand.csv` | Brand kit p. 1 + client decisions (US only, advisor call for price questions) | `load-knowledge brand` |
| `data/knowledge/courses.csv` | **Generated, not committed.** `CyberAscent_Course_Master_Sreekar.xlsx` (in the website repo `docs/`, not in Git) + `knowledge/course_decisions.csv` | `load-knowledge courses` |

Course status comes from the client: **REVIEW** (agents may write about it, approval still required),
**HOLD** (never), **INACTIVE** (never). `Course.usable` is true only for REVIEW. "Not recorded" values are
stored as missing. Learning text is an excerpt, not a syllabus. `review_notes` is internal and must never
reach a prompt or published copy. `course_decisions.csv` records every change to the workbook data with its
reason: client-confirmed text recovered from the website DB (`course_short_description` is TINYTEXT, 255
bytes, which is what cut the text off), same-name de-duplication (keep one), and flags.

Rebuild after a new workbook or a new decision:
```bash
uv run --no-project --with openpyxl==3.1.5 python scripts/build_course_csv.py \
    ../cyberascent/docs/CyberAscent_Course_Master_Sreekar.xlsx knowledge/course_decisions.csv data/knowledge/courses.csv
docker compose exec web python -m app.cli load-knowledge courses data/knowledge/courses.csv   # or upload in the portal
```
openpyxl is used only by this offline step, never by the platform (no runtime dependency).

Compliance rules on every content version (`app/compliance.py`): no money amounts anywhere; no price/payment
words, except "price/pricing" inside a recognised course-topic phrase (e.g. "Catalog, Pricing, Inventory");
no banned claim; a usable catalogue must be loaded; no HOLD or INACTIVE course named (whole-name match).

## Run it

```bash
cp .env.example .env                       # once; set CA_APP_DB_PASSWORD to a random value
uv run python -m app.cli init-totp-key     # once: secrets/totp-keys.json (mode 600)
docker compose up -d --build               # db, migrations, portal on http://localhost:8000, worker
docker compose exec web python -m app.cli create-user you@example.com "Your Name" admin
docker compose exec web python -m app.cli baseline all     # queue Search Console + GA4 capture
uv run pytest                              # needs the db container running
```

Local development without containers for web/worker: `uv sync`, `docker compose up -d db`,
`uv run alembic upgrade head`, `uv run uvicorn app.web.main:app --reload`, `uv run python -m app.jobs.worker`.

## Known conditions

| Item | State |
|---|---|
| Search Console | **Live since 8 Dec**: Restricted on `sc-domain:cyberascent.com`. A domain property includes `ai-ba.cyberascent.com`, so every query filters to `https://www.cyberascent.com/` pages |
| GA4 history | Data from 30 Apr 2026 (≈4.8k sessions, 99.9% www.cyberascent.com). Comparisons reaching before that are marked partial |
| Tracking gap | Receiving: page_view, form_start, form_submit. Missing: course_view, intent_click, blog_read (added by the tracking snippet, Wave 3). Key events set: close_convert_lead, qualify_lead, purchase — none fired in the period |
| TOTP secrets | Encrypted at rest since 8 Dec (AES-256-GCM, `v1:<kid>:…`, user id as associated data). Key file `secrets/totp-keys.json`; back it up in the client's password manager. Rotate: `rotate-totp-key`, then `retire-totp-key OLD_ID`. Lost key: `reset-2fa EMAIL` per user |
| Database roles | Web and worker connect as `ca_app` (DML only; `audit_log` and `approvals` append-only; no DDL). Migrations run as the owner `ca`. Set `CA_APP_DB_PASSWORD` in `.env` |
| Research keys | Bing, USAJOBS, O*NET not configured (`docs/integrations.md`); Stack Exchange and BLS run without keys. Contact email for USAJOBS/Wikimedia not chosen yet |
| Models | Roles (`CA_MODEL_ROLES`, defaults in `config.py`): planner + writer `qwen3.5:9b`, verifier + structured output `ministral-3:8b` (an independent family from the writer). Both Apache 2.0, Q4_K_M, ~5.6–6.0 GB resident; one loaded at a time. Also installed, not routed: `qwen2.5`, `qwen3:8b`, `llama3.1`, `granite4.1:8b` (passed a planted false claim as verifier), `gemma4:e4b`, `phi3:mini`. Ollama 0.32.1 already has flash attention and a q8 KV cache (`~/Library/LaunchAgents/homebrew.mxcl.ollama.plist`). **Speed depends on power**: on battery with Low Power Mode decode is ~5–9 tokens/s |
| Knowledge base | Loaded 8 Dec: 197 courses (165 REVIEW, 9 HOLD, 23 INACTIVE), 15 approved + 11 banned claims, 18 brand keys |
| Course data gaps | Duration missing for 175 of 176 active courses, audience for 151 (+3 whose audience field held topics). Big Data Analytics (60) text still looks cut off (ends ";"), not yet confirmed. Overlaps kept by rule: Data Science 61 / DS with R 63 / R Programming 90 share one syllabus; SQL 4 / 51, DW&BI 7 / 151, SDET 183 / 195, CCNP 10 / 132 |
| HOLD detection | Matches the full course name only. Describing a held course in other words is not caught; Wave 2 agents must pick courses from REVIEW records, not free text |
| Approver logins | Uma and Srinivas (marketing_owner) created 8 Dec; each enrols 2FA at first sign-in. Change a password with `set-password EMAIL` |
| Learning loop | Weekly autoplanning **on** since 12 Dec (user decision; `CA_BLOG_AUTOPLAN=true` in the local `.env`). Tue trend check → **Wed weekly review** (`blog.weekly_review`) → Thu plan. Lessons change nothing until the marketing owner accepts them (Weekly review page); learned topic-score adjustment capped at ±10; at most 2 revisions a week, 28-day cooldown per post. Revisions are separate Gate 2 items (`kind = blog_revision`, `meta.revision_of`) and publish through the website API's `keep_live` (website change on its `wave-2` branch; **must be deployed before the first live revision**, otherwise the connector restores the original text and refuses). Details: `docs/blog-learning-loop.md` |
| Staged generation job | Fixed 12 Dec (was: one transaction for the whole run). `blog.generate` is a *staged* handler (`handlers.STAGED`): it commits "drafting" first, the pipeline commits before every model call (`before_call` hook in `gateway.generate`), and the package, the topic update and the job completion commit together at the end. The worker checks the lease again under lock before completing; a lost lease rolls the submission back. Any new long-running job should follow the same pattern |
| Connectors | Blog: `app/connectors/website.py`, local test bench only (`CA_WEBSITE_API_URL=http://host.docker.internal:8080` in compose). Social: Wave 4 (out of scope now) |

## Work log

**12 Dec 2026 — Blog learning loop; weekly autoplanning switched on** (branch `wave-2`)
- User decisions: weekly autoplanning on; lessons need the marketing owner's acceptance; the website may get an
  in-place update for approved revisions (built and tested locally only).
- Autoplanning on: the missed W51 plan ran at once (its 3 slots were already filled, so nothing added); the W50 trend
  check found no topic at 55 or more.
- `app/blog/learning.py` (new): scorecards per published post at 7/28/56 days (same window for every post); rule-based
  causes (not indexed, little demand, seen-not-clicked, close to page one, readers leave, no course visits, doing
  well); lessons from results (by intent+pillar, by template) and from Gate 2 feedback (rejection reasons, approver
  headline rewrites, removed sentences); accepted lessons → topic score (`learned` component, ±10), template
  preference, writer instructions (max 4, recorded as `meta.lessons_applied` and `topic.evidence.lessons`); revision
  proposals; score-vs-results check (Spearman, 5+ posts, report only).
- `app/blog/revise.py` (new): headline-and-description revision (one structured call) or full rewrite (the marketing
  pipeline with a brief from the cause and the post's US queries, same slug). Overlong descriptions are cut like a
  new package's (the live check showed `ministral-3:8b` overshooting 155 characters).
- `performance.py`: also stores each post's top US queries (`blog_url_query`) and blog → course-page visits
  (`blog_url_course`, GA4 page referrer); revisions are not counted as posts.
- `pipeline.generate_marketing(..., revision=)`; jobs `blog.revise` (staged) and `blog.weekly_review`;
  `website.revise` (keep_live; a site without it gets the original text back and the revision is refused);
  `learning.apply_revision` gives the live post's record the approved text as a new version.
- Migration `0004`: table `blog_lessons`. Setting `CA_BLOG_REVIEW_DAY` (default `Wed 10:00`).
- Portal: **Weekly review** page (`/learning`: scorecards, lessons to accept/dismiss/retire, revisions, next week,
  score check, run now); package page shows a revision's before/after and hides preview, reschedule and regenerate.
- Tests: `tests/test_learning.py` (17). Full suite 408 passed.
- Live check (local stack, real models, test bench): e2e copy of item 14 published as item 16 → revision job drafted
  item 17 (first try failed on a 176-character description: fixed, see above) → approved → website updated the same
  row in place (id 42, still live, same slug and published_at, new updated_at), platform record v2 → item 16
  unpublished afterwards (404). The weekly review on local data proposed no lessons, correctly: the 5 rejections are
  "superseded" housekeeping on pre-template drafts, and there is one approver edit (two needed).

**12 Dec 2026 — Wave 2 closed: staged generation job** (branch `wave-2`)
- Fix for the 9 Dec report §8 finding: a `blog.generate` job no longer holds a transaction or row lock while a model
  works. Stages: claim the topic ("drafting", committed) → draft (commit before every model call) → submit (package,
  topic and job completion in one transaction). On an error the topic returns to "approved", as before.
  - `app/jobs/handlers.py`: `handler(kind, staged=True)`, `STAGED`; `blog_generate` rewritten in stages.
  - `app/jobs/worker.py`: `_run_staged` (lease checked at the start and under lock at the end).
  - `app/gateway/__init__.py`: `generate(..., before_call=)` runs after the spend checks, before the model call.
  - `app/blog/pipeline.py`: `generate(..., before_call=)` passed to the writer.
- Tests: 3 new in `tests/test_phase2a_blog.py` (no lock while the model works, model failure, lost lease). The
  lock test fails on the old code (`LockNotAvailable` on `topics`). Full suite 391 passed.
- Live check (local stack, real model): retry of topic 17 → item 15 pending, 0 failed checks, 1 min 46 s. 26
  samples every 4 s: no session idle in transaction, no row lock on `topics` or `jobs` during the run.
- Open decisions (not blocking Wave 2): weekly autoplanning stays off (`CA_BLOG_AUTOPLAN=false`); the hosted
  writer comparison (< $1) awaits approval; the client to confirm the trend threshold (55) and cadence (3 a week).

**12 Dec 2026 — Wave 2 committed and pushed** to branch `wave-2` (from `wave-1`), with the user's approval.
The entries below marked "not committed" are in that commit. `.vscode/` stays local. Nothing deployed.

**9 Dec 2026 (afternoon) — Phase 2A revision: marketing blog, editorial templates, weekly calendar** (local; not
committed). Design: `docs/phase-2a-design-addendum.md` §7. Research: `docs/editorial-research-2026-12.md`. Report:
`docs/phase-2a-final-editorial-report.md`.
- **Generation is one focused writer call** (`pipeline.generate_marketing`, `CA_BLOG_GENERATION_MODE=single`; the
  old section-by-section path stays as `sections`). The writer gets about 7,000 characters of the most relevant facts,
  the selected template and the style rules once, and returns the article plus META_TITLE / META_DESCRIPTION / TAGS /
  QUESTION / VISUAL lines. Then:
  - only material claims (names, capabilities, numbers, prices) go to the verifier, six per call;
  - failures get one batched repair call, and anything still failing is removed;
  - code adds the diagram, natural inline links (an anchor is a product or component name from the source title,
    never a clause), "Further reading", the course recommendation (one or two REVIEW courses, Explore all courses, a
    demo or advisor link) and a closing question that invites comments.
  - Measured: 2–3 minutes, 6–7 model calls and 7–9k input tokens per article. Before: about 16 minutes and 135k.
- **No AI footer in articles.** Provenance is stored in the version's meta. A sitewide "How we create content" page
  is recommended (it needs a website change).
- **Editorial templates:** `knowledge/editorial_templates.json` (trend, explainer, career, how_to, comparison,
  mistakes) and `app/blog/templates.py`. Selected automatically by intent, timing and keyword, with variety over
  21 days. Switch templates on or off at Knowledge → Editorial templates (setting `editorial_templates`; audited).
- **Weekly planning** (`app/blog/plan.py`):
  - `blog.weekly_plan` tops up the next week's free slots;
  - `blog.trend_check` adds timely topics mid-week without rebuilding the week;
  - the worker queues both when `CA_BLOG_AUTOPLAN=true` (default off), on `CA_BLOG_PLAN_DAY` and
    `CA_BLOG_TREND_CHECK_DAY`.
- **Editorial calendar** at `/calendar` (week and list views) in the existing portal. It is a derived view, with no
  new tables:
  - statuses come from topics, items and jobs;
  - batch Gate 1 goes through `/topics-batch/approve`;
  - batch Gate 2 goes through `/approvals/batch` with `item:version` pairs.
- **Publish day:** a timely package whose sources no longer answer is refused (`publish.refused_stale_sources`, plus
  an alert). Publishing still uses the exact approved version; nothing is regenerated.
- **Fixes from the live runs:**
  - the title repeated as a heading and sections written as H3 (`normalize_outline`);
  - "U.S." splitting a salary sentence from its BLS attribution;
  - clause anchors ("from Grid, you can");
  - source-title junk in "Further reading";
  - a news topic's headline used as the keyword;
  - "AWS - DevOps" shown as "AWS";
  - the meta-description fallback leading with a hypothetical;
  - META lines omitted by the writer: filled by one `blog.meta` JSON call (structured role, no extra model switch),
    and tried again before the rule fallback if the writer's own lines fail;
  - a regenerated package moved to a later week because its own slot counted as taken (`_slot_for`);
  - "platform", "framework", "tool"… are search modifiers for the keyword-in-opening check.
- **Found by the end-to-end audit (9 Dec):**
  - **Characters the website can't store:** the first package with a diagram had "→" in the alt text, and the
    website refused it at publish time (HTTP 422, latin1 tables).
    - Now a blocking check ("Characters the website can store", `validators.storable_check`) runs on generation
      and on approver edits.
    - Diagram alt text joins steps with commas.
  - **Retry after a failed regeneration:** it queued a no-op that left the topic stuck, so Regenerate was refused.
    - A retry on a topic with a package is now a regeneration.
    - The handler never leaves a topic waiting.
    - Topic 18 was repaired in the local database (audited).
  - **Long transaction:** a generation job held one transaction for its whole run. Fixed 12 Dec (see above).
- Local data: items 4 and 6–9 rejected as superseded (audited); topic 8 expired; cadence 3 a week (audited).
- Tests: `tests/test_marketing_blog.py` (30). The full suite passes (388).

**9 Dec 2026 — Phase 2A: fixes from the first real packages, validation run** (local; not committed)
- Fixed after reading the HDFS package (item 7):
  - model citation variants (`[[S1]]`, `[]`, `[SOURCE S3]`, `[S1, S2]`) are normalised in code, at write time and
    after repair;
  - restated sentences (content-term overlap ≥ 60%) are caught in repair and in de-duplication;
  - repairs see their paragraph and may not repeat it;
  - seed pages must share a term with the keyword (an off-topic YARN page had been used for HDFS);
  - the keyword is written as cased in the title, never bold;
  - the meta-description fallback never ends mid-clause;
  - writer usage survives a resume.
- Fixed after reading the Tableau package (item 8):
  - a table's header row was checked as a claim, failed, and was "repaired" into prose, which broke the table.
    Header rows are no longer checked, failing rows are removed whole, and an emptied table goes with its lead-in;
  - "The following table…" lead-ins count as navigation, not claims;
  - the meta-description fallback prefers sentences that stand alone (not "These …") and drops the space a removed
    citation left before the full stop;
  - repeated citations (53 markers, nearly all to one page) are shown once per run of sentences citing the same
    sources. This is presentation only, after verification.
- Fixed after reading the Power BI package (item 9):
  - citation tidying removed the space before ".NET" ("the.NET"). It now removes it only before punctuation that
    ends a word;
  - a model meta description that is too long is trimmed to whole sentences or a clause and then validated
    (it failed on every live package so far), with the same 70–155 range as the fallback.
  - Both are tested; neither was in the image used for the 9 Dec regeneration runs (items 7 v2 and 6 v2).
- Fixed after the Tableau regeneration (item 8 v2):
  - diagram labels match by their content words, not the exact phrase;
  - a comparison with no usable column names becomes a labelled list diagram, rather than no diagram (no live
    package had a diagram);
  - the reason a diagram is dropped is stored in the claim report;
  - `[S2], [S1]` and `,.` debris is cleaned up.
  - Verified by rendering item 8's real brief on the final code (`docs/proposals/2026-12-08-benchmark/`), not by a
    new generation.
- Validation 9 Dec: 5 runs (jobs 15–19), 5 of 5 reached Gate 2 with no blocking failure, about 16 minutes per
  article, one model resident throughout, peak swap 11.3 GB. Results and the GO/NO-GO are in the completion report.
- Meta description: 70–155 characters blocks; 120–155 is now a warning, not a block (a whole sentence is better
  than a cut one).
- Test isolation: an autouse fixture keeps every test away from the developer's real Ollama (one old test had
  unloaded real models). New tests: a product claim needs a vendor source; tables; meta fallback; citation runs; dotted names; diagrams. 358 tests pass.
- Docker Desktop stopped once mid-generation under memory pressure (8 Dec, ~21 GB swap). On restart the job
  resumed from its checkpoint without repeating finished stages.
- Docs: proposal v2 §2 rows 22–27, §15.4, §19.5 and §22 evidence; the completion report.

**8 Dec 2026 — Phase 2A: content quality, specialised models, previews** (local; not committed). Details and
evidence: `docs/phase-2a-completion-report.md`.
- Root cause of the thin first article (313 words): evidence starvation (2 sources; 21% of the one vendor page
  reached the model; a true claim was removed because the excerpt had cut it), identical excerpts for every section,
  a planner that saw 500 characters per source. Context and output limits were not the cause (13% of the window
  used; no truncation).
- `blog/evidence.py`: related-page discovery from the seed pages' links (same host and documentation section,
  ranked by topic terms, ≤ 4 pages, robots.txt honoured); headed passages (≤ 6,000 characters a page);
  `allocate()` per section; BLS figures only for career/commercial intent. Links are stored with cached pages.
- `blog/pipeline.py`: staged by model role (plan → write → editorial pass → verify all → batched repair/re-check →
  metadata). Evidence map for the planner; outline-aware sections with a style guide and table/list hints;
  verifier sees the cited sources' best passages; de-duplication; cut-off answers lose their last sentence;
  metadata from the structured role with validation and rule fallback; checkpoint per stage (resume after a
  failed attempt, cleared on a blocking failure or regeneration); per-stage usage in `meta.run`.
- `gateway`: tasks → roles → models (`CA_MODEL_ROLES`); `Residency` keeps one local model in memory (unload on
  switch, warm between consecutive calls, 9 GB budget → `ModelTooLarge`), `release_models()` after each job,
  truncation flag, load time, one retry on a dropped connection; timeout 300 s.
- Gate 2: **Preview on website** (draft on the test bench + signed noindex link; refused for a live post, since
  saving a draft would unpublish it; needs decide rights) and **Regenerate** (new version from the same topic;
  pending/rejected/withdrawn only; ≤ 3; double click refused; fails fast while the topic is being drafted).
  CLI `preview ITEM_ID`.
- Topic titles: US headline case ("Level of Detail"), plural template ("How They Work").
- Models selected (published evidence + a 24-sentence verifier check): `qwen3.5:9b` planner and writer,
  `ministral-3:8b` verifier and structured output. `granite4.1:8b` rejected as verifier (passed a planted false
  claim). Downloaded with approval: granite4.1:8b, ministral-3:8b, gemma4:e4b.
- Environment finding: the Mac ran on battery in Low Power Mode with ~20 GB swap in use; decode was a third of the
  chip's normal speed. Not changed (user's machine settings).

**8 Dec 2026 — further fixes from the Wave 2 proposal revision** (local; not committed)
- Guard: links to `cyberascent.com/course/<slug>` (absolute or relative) must lead to a REVIEW course; links to
  on-hold, inactive or unknown course pages fail; other sites' `/course/` paths are ignored. Course names now
  match with spaces, hyphens and dashes interchangeable ("Cyber-Security" was slipping through), in prose only
  (URLs are left to the link check).
- Banned-claim patterns: the loader refuses back-references, nested unbounded repetition such as `(a+)+` and
  patterns over 400 characters (`compliance.unsafe_pattern`). A pattern stored before this check, or one that
  no longer compiles, now fails the check closed instead of silently becoming a literal match.
- Gateway: Ollama gets `num_ctx` (`CA_MODEL_CONTEXT_TOKENS`, default 8192). Ollama's default had silently cut a
  ~14k-token prompt to ~2k tokens with no error. Prompts estimated too long are refused (`PromptTooLong`, not
  retried) instead of sent.
- Gateway: when the configured model is priced and the module has no spend cap, calls are refused and an alert
  is raised. No caps were set at all, so a paid model would have run without limit.
- Tests: 166 pass (20 new). Lint unchanged (82). Revised proposal:
  `docs/proposals/2026-12-08-blog-seo-agent-proposal-v2.md`.

**8 Dec 2026 — security fixes found during the Wave 2 assessment** (local; not committed)
- `approve()` now queues the publish job with `run_after = scheduled_for` (it used to publish immediately).
- The publish job re-runs the compliance guard on the approved text against today's knowledge base; on failure it
  refuses, writes `publish.refused_failed_recheck` to the audit log and raises a `publish_blocked` alert.
- Tests: 146 pass (4 new). Lint unchanged (82 findings that were already there).
- Wave 2 proposal: `docs/proposals/2026-12-08-blog-seo-agent-proposal.md` (awaiting approval).

**8 Dec 2026 — Wave 1 completion: client knowledge base** (not committed or pushed yet; awaiting review)
- Migration 0002: `kb_courses` gains `source_id`, `review_status` (REVIEW/HOLD/INACTIVE), `review_notes`,
  `vendor_exam_note`, `extraction_basis`, `flags`. Also creates the missing FK
  `content_items.current_version_id -> content_versions.id` (0001 declared it with `use_alter`, which Alembic
  skips). Round trip empty → head → base → head tested; `alembic check` clean.
- Loader: course master columns, missing-value handling, status validation, https://www.cyberascent.com/ URLs
  only, whole file refused on any problem. Price check on syllabus excerpts refuses money amounts only.
- Compliance: amounts vs price words split; course-topic phrases excused; new rule blocking HOLD/INACTIVE
  courses; catalogue check now requires a REVIEW course. Removed nothing.
- Knowledge files from the brand kit and course workbook; 197 courses verified field by field against the
  workbook (0 mismatches). Knowledge page shows status, flags, usable/held counts.
- CLI `set-password EMAIL`: new password typed twice (12+), clears lockout, ends all sessions, audited.
- Approver accounts created by the operator: Uma and Srinivas (marketing_owner); 2FA at first sign-in.
- Tests: 142 pass (47 existing + 95 new). Lint unchanged at the pre-existing 82 findings. pip-audit: none.

**4 Dec 2026 — Wave 1 foundation**
- Repo created (private). Schema (15 tables, append-only triggers on audit_log and approvals, frozen
  content in content_versions), migrations tested up/down/up.
- Portal: sign-in with mandatory TOTP enrolment, lockout, CSRF on every form, CSP and security headers,
  role-based pages, approval queue per the client wireframe (rules checked, why proposed, approve / edit
  → re-check / reject with reason / reopen / batch approve of passing items), knowledge base upload,
  jobs view with replay, AI usage & spend with caps and alerts, audit log, users and permission matrix.
- Dashboards with real GA4 data: overview (tiles vs previous period, visits trend with crosshair tooltip and
  table view, channels, funnel, top pages, tracking-plan check) and search visibility (ready for GSC).
- Job engine, model gateway (Ollama qwen2.5 locally, fake provider for tests), knowledge loaders,
  baseline capture (GA4 working; GSC waiting for access).
- 47 tests pass (approvals binding, job guarantees incl. concurrent claim, caps, price guard, append-only,
  2FA, every page × every role, CSRF, lockout, headers).
- Bugs found and fixed while testing: route parameter clash (`status`), DB commit racing the next request
  after a redirect, chart JSON HTML-escaped. Dropped two approved libraries as unnecessary
  (`itsdangerous`, `google-analytics-data`).
