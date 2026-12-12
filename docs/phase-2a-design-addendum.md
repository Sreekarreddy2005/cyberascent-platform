# HLD / LLD addendum: Phase 2A (blog and SEO agent)

**Applies to:** CA-AIMA HLD v0.9 and the LLD v1.0 design supplement (PDFs in the website repository's `docs/`).
**Date:** 8 December 2026. **State:** implemented and tested locally; not committed, not deployed.
Where this addendum and the PDFs differ, this addendum is current for the blog agent.

## 1. Changes to the HLD

| HLD topic | Was | Now |
|---|---|---|
| Market | India first | **US only** (client decision, 8 Dec). Slots, holidays, spelling and data sources are US |
| Agent channels in scope | Blog, social, WhatsApp | **Blog only** for Phase 2A. Social and messaging are out of scope |
| Approval | One gate (content) | **Two gates**: Gate 1 topic, Gate 2 exact package version **and publish time** |
| Authorship | Named trainers | **CyberAscent Editorial Team** (Organization) plus a disclosure line; named authors optional later |
| Models | One model per environment | **Roles through one gateway**: tasks map to planner, writer, verifier and structured roles; each role names a model in configuration. Development: `qwen3.5:9b` plans and writes, `ministral-3:8b` verifies and writes metadata. **One model resident at a time**, unloaded on switch. Hosted providers disabled until approved |
| Spend | Monthly cap per module (INR) | **USD**, monthly per module (blog $5 default) and total, **per-article $0.50**, checked against worst case **before** each call; at the cap generation pauses until next month, approved publishing continues |
| Data stores | One database role | Owner role for migrations; **`ca_app`** (DML only, append-only audit and approvals) for web and worker |
| Secrets at rest | TOTP in plain text | **AES-256-GCM** with key ids; key file outside the database |

## 2. Components added (LLD)

```
app/net.py              SSRF-safe fetcher (https, allow-list, public IPs pinned, manual redirects ≤ 3, 5 MB, timeouts)
app/research/           collectors → research_signals; topic scoring → topics (Gate 1)
app/blog/evidence.py    evidence pack per topic: seed vendor docs + related pages found from their links (same host
                        and documentation section, robots.txt), headed passages ≤ 6,000 chars/page, release note,
                        Wikipedia summary, BLS OEWS figure (career/commercial intent only); per-section allocation
app/blog/pipeline.py    staged by model: plan (planner) → write + editorial pass (writer) → verify every sentence
                        (verifier) → batched repair (writer) / re-check (verifier), 2 rounds → metadata (structured);
                        checkpoint per stage; de-duplication; per-stage usage in meta.run
app/blog/validators.py  SEO, links, first person, filler, copying (10-word shingles), readability, US spelling
app/blog/render.py      Markdown (HTML disabled) → nh3 allow-list; https or site-relative URLs only
app/blog/images.py      featured 1200×630 + diagrams (process, layers, comparison), PNG ≤ 200 KB, alt text
app/blog/schedule.py    US Eastern slots, federal holidays with observance, 48 h spacing, weekly cadence
app/blog/cadence.py     rule-based cadence recommendation (never applied automatically)
app/blog/performance.py per-URL US clicks (Search Console), engaged sessions (GA4), index checks, refresh tickets
app/connectors/website.py  signed client for the website API: media, draft, preview link, publish, verify, unpublish
app/gateway/__init__.py roles → models, Residency (one local model at a time, memory budget, keep-alive, release),
                        truncation flag, one transient retry, USD metering and caps
app/secretbox.py        TOTP encryption, key rotation and retirement
```

## 3. Data model (migration `20261208_0003_phase_2a`)

| Table / column | Purpose |
|---|---|
| `topics` | Gate 1 proposals: keyword, angle, course, score (components in `evidence`), confidence, timing, expiry, decision, link to the drafted item. Unique (batch, keyword) |
| `research_signals`, `collector_runs` | Every observation with its source, run, `simulated` flag; run status `ok / partial / failed / not_configured` |
| `platform_settings` | Settings the marketing owner changes in the portal (cadence) |
| `login_failures` | Per-address throttling |
| `approvals.scheduled_for` | The approved publish time; the publish job requires it to equal the item's time |
| `model_usage.task`, `work_ref`, `cost_usd` (14,6) | Per-task routing, per-article ceiling, USD metering |
| `spend_caps.monthly_cap_usd` | Caps in USD |
| `users.totp_secret` (255) | Encrypted value `v1:<kid>:<base64>` |

## 4. Flows

**Research (weekly job `research.weekly`):** collectors → candidates (seed list, US Search Console queries mapped to
the best-matching course, release news) → score (business fit 25, US demand 20, intent 15, gap 15, momentum 10,
evidence 10, cluster 5, minus penalties) → exclusions (course not REVIEW, no vendor documentation, overlap with a
recent topic or post) → at most 2 per course → titles (model proposes, code validates) → `topics` with a proposed
slot.

**Gate 1:** approve (title may be edited; it is re-validated) → `blog.generate` job; reject needs a reason.
A failed draft can be retried (at most 3 times).

**Generation (`blog.generate`), one model resident at a time:**
1. Evidence pack (code).
2. Planner: brief (JSON schema) from an evidence map.
3. Writer: intro, sections and FAQ, each from its own allocated passages and aware of the outline; then an editorial
   pass, kept only if facts, citations and numbers survive.
4. Verifier: every sentence. Code rules come first: copying, price, numbers in the cited sources, a vendor source
   for product claims. Then a model verdict on the cited sources' best passages.
5. Writer repairs every failing sentence and the verifier re-checks them; 2 rounds, then removal.
6. De-duplication.
7. Structured role: metadata, validated, with a rule fallback.
8. Links, CTA, sources list and disclosure added by code.
9. Validators + compliance guard. A blocking failure stops here: the topic fails with an alert, and the checkpoint
   is cleared.
10. Images.
11. Package to Gate 2 at the next free slot.

A transient failure (model, network) retries the job, which resumes from the last checkpoint. All models are
released when the job ends.

**Gate 2:** the package page shows the exact HTML, images, search preview, JSON-LD, sources, fact-check report,
every check and the run's model usage. The approver may:
- open a **website preview** (the version saved as a draft on the site, signed noindex link; refused for a post
  that is live, because saving a draft would take it offline);
- change the slot (rules re-checked);
- edit the text (new version, back to pending);
- **regenerate** (a fresh draft from the same topic as a new version; pending, rejected or withdrawn packages only,
  at most 3 times);
- reject;
- or approve, which binds version, hash and time.

**Publish (`content.publish`, `run_after` = approved time):** valid approval (version, hash, time) → compliance
re-check against today's knowledge base → not earlier than the time → within the grace window, else back to
pending with an alert → upload images (stored hash and path must equal the approved ones) → draft → publish →
verify (state, content hash, page 200, canonical, BlogPosting JSON-LD, sitemap).

**Unpublish:** returns the post to draft on the website; nothing is deleted; item status `withdrawn`.

**Performance (`blog.performance`, weekly):** per-URL daily US clicks and impressions, GA4 engaged sessions,
URL Inspection on day 3 and 10; decay ≥ 30% over 28 days (with ≥ 100 prior impressions, ≥ 8 weeks old) raises one
refresh ticket per post per month.

## 5. Website interface addition

`POST /api/v1/media` (signed like every other endpoint): one image per call, stored at a deterministic path
`uploaded/blogs/ca-media-<sha1(external_ref|name)[:20]>.<ext>`. See the website repository's `CLAUDE.md`.

## 6. Security controls (tested)

SSRF (private, link-local, CGNAT and mixed answers; rebinding; redirects; size; type), prompt injection (source
text is quoted data, cannot close its block, cannot add links, prices, courses or change the time), XSS (allow-list
renderer; event attributes and unsafe schemes removed), link policy (https, sources or cleared course pages,
no IP hosts or shorteners), secrets (not in images, not in logs, not in prompts: `review_notes` never reaches a
model), least-privilege database role, per-address throttling, encrypted 2FA secrets, live-site refusal outside
production.

---

## 7. Revision of 9 December: marketing blog, weekly planning, editorial calendar

**Trigger:** the review of the Phase 2A articles. They were accurate, but read as documentation. The revision keeps
every control and changes:
- how an article is written;
- how the week is planned;
- where it is reviewed.

There are no new services, tables, dependencies or separate applications.

### 7.1 HLD changes

```
Weekly (worker tick, CA_BLOG_AUTOPLAN; or "Plan this week" in the portal)
  blog.weekly_plan: collectors (GSC US, GA4, Stack Exchange, Wikipedia, RSS, competitor sitemaps, BLS)
    → scored candidates (seeds, GSC queries, career angles, release news by course name)
    → N topics for next week's slots (N = cadence; Mon/Wed/Fri for 3, Tue/Thu for 2, Tue for 1)
    → each with template, headline, audience, keyword, course, planned slot   → Gate 1 (one weekly batch)
Mid-week: blog.trend_check (RSS only) → at most one extra time-sensitive topic if score ≥ 55
Per approved topic: blog.generate → generate_marketing (below) → Gate 2 at the planned slot
Editorial calendar (portal /calendar): a view over topics + content items; batch Gate 1 and Gate 2
Publish (unchanged): exact approved version + hash + time → compliance and course re-check
  → freshness check (time-sensitive packages) → website → verify → audit
```

### 7.2 Generation (LLD): `app/blog/pipeline.py::generate_marketing`

| Step | Who | What |
|---|---|---|
| Evidence | code | `ev.build` (seed vendor docs, 2 related pages, Wikipedia, BLS for career intent) → `compact_facts`: the most relevant passages, ≈7,000 characters in total |
| Write | writer role, **1 call** (`blog.article`) | Template guidance + facts + style rules → the whole article in Markdown, plus `META_TITLE`, `META_DESCRIPTION`, `TAGS`, `QUESTION` and optional `VISUAL` lines |
| Outline | code | `normalize_outline`: a heading that repeats the title is dropped; sections written as H3 become H2 (both seen in live runs) |
| Triage | code | Every sentence gets the deterministic checks: price (before any shortcut), numbers present in the sources, 10-word copying, vendor source for product claims. **Material** sentences (cited, numeric, or a claim about a named product) go to the verifier. Hooks, questions, advice and clearly hypothetical examples don't |
| Verify | verifier role, **batches of 6** (`blog.verify_batch`) | JSON verdict per sentence; a missing verdict counts as unsupported |
| Repair | writer role, **1 call** (`blog.repair_batch`) + 1 batched re-check | Rewrite, or DELETE; anything still failing is removed |
| Assemble | code | De-duplication; diagram from `VISUAL` (labels must appear in the text); citations turned into ≤ 4 natural links plus a "Further reading" list (`naturalize`); ending from `recommendation`: course, related course in the same category, all courses, demo or advisor, closing question |
| Metadata | structured role, **1 call only if the writer omitted its META lines** (`blog.meta`, JSON; the verifier model is still loaded, so no model switch) + code | Title and description validated (`meta_problems`); a long description is cut at a whole clause; otherwise rule fallback. Tags are internal topic words (the website has no tags; no meta keywords) |
| Checks | code | SEO (length band from the template), links (sources, cleared course pages, `site_urls`), text checks, claim limits, ending present, image checks, compliance guard |
| Slot | code | The topic's planned slot if still allowed, else the next free one |

`generate_sections` is the earlier multi-stage path. It is kept for long guides (`CA_BLOG_GENERATION_MODE=sections`),
with the same ending and no footer.

### 7.3 Editorial templates

- **Where:** `knowledge/editorial_templates.json`, loaded and validated by `app/blog/templates.py`.
- **The six templates:**
  - What's changing;
  - Beginner-friendly explainer;
  - Career and skills guide;
  - Practical problem-solver;
  - Decision guide;
  - Common mistakes and learning tips.
- **Selection:** by intent, timing and keyword, preferring templates not used in the last 21 days.
- **Settings:** the marketing owner can switch templates off under Knowledge base → Editorial templates
  (`platform_settings.editorial_templates`; audited). At least one stays on.
- **Evidence:** `docs/editorial-research-2026-12.md`.

### 7.4 Calendar statuses (`app/blog/plan.py::status_of`)

| Status | Derived from |
|---|---|
| Planned | Topic `proposed` with a planned slot |
| Drafting | Topic `approved` or `drafting` (first draft or regeneration) |
| Ready for review | Item `pending`, checks pass |
| Changes requested | Item `rejected`, or `pending` with a failing check |
| Approved / Scheduled | Item `approved`; Scheduled when its time is in the future |
| Published | Item `published` |
| Failed | Topic `failed`, or the item's publish job is dead |
| Unpublished | Item `withdrawn` |

Batch Gate 2 posts `item:version` pairs. `approvals.batch_approve` refuses anything that changed or fails a check, so
each approval binds the exact version and its time.

### 7.5 Removed

The per-article footer "Researched and drafted with AI assistance…".
- **Byline:** "CyberAscent Editorial Team".
- **Provenance:** in the package meta (`provenance`), model usage and the audit log.
- **Reasoning:** `docs/editorial-research-2026-12.md` §6.
