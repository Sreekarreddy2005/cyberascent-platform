# Phase 2A final report: marketing blog, weekly calendar and performance (9 December 2026)

**Scope:** the directive "Phase 2A — Final Editorial Correction, Weekly Automation, Dashboard Integration and
Performance Optimisation". All work is local:
- nothing is committed, pushed, merged or deployed;
- no live article was published;
- no paid API or service was used;
- the live website was not touched.

**Labels:**
- **[V]** measured or tested here;
- **[R]** published source;
- **[E]** estimate;
- **[F]** future work.

**Related documents:**
- `docs/editorial-research-2026-12.md`: the research;
- `docs/phase-2a-design-addendum.md` §7: the HLD/LLD changes;
- `docs/proposals/2026-12-08-blog-seo-agent-proposal-v2.md`: §2 rows 28–32, §16.1 and §17;
- `docs/phase-2a-completion-report.md`: the earlier Phase 2A report, now superseded where the two differ.

## 1. Editorial problems found and how each was fixed

| Problem in the 8–9 Dec packages | Cause | Fix [V] |
|---|---|---|
| Read like product documentation | Section-by-section writing from documentation passages; headings such as "Overview" | One writer call with an editorial template, hook opening, conversational US English and engaging headings (`MARKETING_SYSTEM`, `knowledge/editorial_templates.json`) |
| Definition-first openings | No opening guidance | Each template defines its opening ("a relatable situation, then what it is"); hypothetical examples must read as hypothetical ("Say your team…") |
| Long, repetitive articles | Length treated as quality | Template ranges of 650–1,100 words; repeats removed; the length check is a warning, not a target |
| Numbered citations and a bibliography | Citation markers shown to readers | Up to 4 natural inline links (anchor = a product or component name in the source title) plus a short "Further reading". Numbered markers stay in the internal fact-check |
| Per-article AI footer | Earlier disclosure decision | Removed. Provenance kept internally; organisational byline (research §6) |
| Weak ending | One CTA line | "Where to go next": one or two verified courses with links, Explore all courses, a demo (approved claim) or advisor link, and a specific closing question inviting comments (the site has a comment form) |
| Every sentence sent to the verifier | Uniform verification | Only material claims (names, capabilities, numbers, prices) go to the verifier, six per call; one batched repair |
| Slips seen in today's live runs | Local model output | Title repeated as a heading and sections as H3 (`normalize_outline`); META lines omitted (one JSON call fills them, and is tried again before the rule fallback); "U.S." splitting a salary from its BLS attribution; clause anchors ("from Grid, you can"); slug-style tags and diagram labels; course name "AWS - DevOps" shown as "AWS"; a long description cut mid-phrase |
| Defects found by the end-to-end audit | Code | A diagram's alt text used "→", which the latin1 website refused at publish (HTTP 422): now a blocking Gate 2 check, also on approver edits. A regeneration moved posts to later weeks (its own slot counted as taken). Retrying after a failed regeneration left the topic stuck. A withdrawn post showed "Failed" on the calendar because of an earlier dead attempt. All fixed and tested |

**Still not solved [V]:**
- **Orphan sentences after a removal:** when the verifier removes an unsupported sentence, the next sentence can
  lose its antecedent ("This delays finding bugs…"). A reviewer fixes this in one edit at Gate 2.
- **Dated evidence:** if a seed page is legacy documentation (Selenium 2 Grid pages, Windows 10 Mobile), the article
  inherits dated details. The freshness check covers timely posts only.

## 2. Market research findings (summary; details in the research document)

- **Search Console** (US) [V]: demand is course-intent queries for enterprise tools ("tableau course online",
  "aws devops course online", "oracle xstore pos training"). They rank on pages 4–7 with almost no clicks, so
  learner-intent articles that hand off to the course fit the demand.
- **GA4** [V]: blog readership is close to zero, so there is no engagement history to imitate yet. The templates
  start from market practice and will be tuned from data once posts are live.
- **Competitors** [R]:
  - Keep: question-form headlines, short H2 blocks, steps and tables, inline links, one CTA.
  - Avoid: banner-heavy pages, urgency, unsourced salaries and "100% placement".
- **Trends** [R]: AI/ML, cybersecurity and cloud lead 2026 US skill demand. They are used as framing only, never as
  statistics without an attributed source.
- **Disclosure** [R]: no US rule requires labelling AI-assisted articles. Google's guidance is about helpful content
  and disclosing where readers would expect it. The recommended mechanism is a sitewide "How we create content"
  page, which needs a website change.

## 3. Editorial template library

Six templates, chosen automatically. Each defines:
- audience, search intent, headline pattern and opening;
- sections, depth, examples and visual;
- engagement device, course placement, CTA and closing question;
- SEO focus and a word range.

They are configurable at Knowledge base → Editorial templates.

| Template | Chosen when | Visual | Words |
|---|---|---|---|
| What's changing (trend) | Release news or other timely topics | none | 650–1,000 |
| Beginner-friendly explainer | "What is X" or commercial intent | process diagram | 750–1,100 |
| Career and skills guide | Career intent (BLS data available) | process | 750–1,100 |
| Practical problem-solver | "How to…" keywords | process | 700–1,100 |
| Decision guide | "X vs Y" | table | 750–1,100 |
| Common mistakes and learning tips | Commercial or explainer topics, for variety | none | 700–1,000 |

The "course-related" type is part of every template's ending rather than a separate template. Variety: a template
used in the last 21 days gives way to the next suitable one.

## 4. Workflow

```
Thursday (or "Plan the week" on the calendar): blog.weekly_plan
   → topics for next week's slots, each with template, headline, audience, keyword, course, slot
   → Gate 1: approve the week in one batch (or one by one; edit, reject)
Approved topic → blog.generate (single writer call, checks) → package at its planned slot
   → Gate 2: review on the calendar or the package page; preview on the website test bench; edit, regenerate,
     reschedule; approve the week's ready articles in one batch (each bound to its exact version)
Tuesday: blog.trend_check → at most one extra timely topic; the plan is not rebuilt
Publish minute: the exact approved version and hash; compliance, course availability and, for timely posts,
source freshness re-checked → website → verify → audit. Nothing is regenerated on publish day.
```

**Defaults:**
- autoplanning is **off** (`CA_BLOG_AUTOPLAN=false`) until you switch it on;
- the cadence is 3 a week (Mon/Wed/Fri), changed on the Topics page.

## 5. Dashboard and calendar integration

**Where:** `/calendar` in the existing portal (nav: "Editorial calendar"; permission `approvals.view`). There are
no new apps, tables, logins or services.

**Views:**
- **Week view:** seven day columns.
- **List view:** cards.

**Each entry shows:**
- status, time (US Eastern), headline, template, keyword and tags;
- audience, rationale and market signals with score and confidence;
- course(s), featured image, meta title and description;
- checks passed/total, word count, closing question and run time;
- links to the package and the preview.

**Batch actions:**
- **Plan the week:** queues one job per quarter hour, deduplicated.
- **Approve planned topics:** batch Gate 1.
- **Approve ready articles:** batch Gate 2, posting `item:version` pairs. Anything changed since the page loaded is
  refused.

**One source of truth:** statuses are derived from topics, items and jobs (design addendum §7.4). The calendar,
Approvals and the scheduler read the same rows.

## 6. Model and API recommendations

No new benchmark was run (directive).

**Models:**

| Use | Recommendation | Cost |
|---|---|---|
| Development and client review (now) | Local: `qwen3.5:9b` writes, `ministral-3:8b` verifies and writes metadata | $0 [V] |
| Production writer | Small hosted comparison on the same briefs first (proposal §15.5, under $1, needs approval). Then either Haiku 5.5 or the hybrid | — |
| Hybrid (recommended if the comparison favours it) | Sonnet 5.5 writes and repairs ($2 / $10 per M tokens); Haiku 5.5 verifies and writes metadata ($0.10 / $0.50) | ≈ $0.036 per article, ≈ $0.56 a month at 12 [E] |
| All Haiku 5.5 | If its drafts pass review | ≈ $0.003 per article [E] |

The rates are as recorded in proposal §14.

**APIs:**
- **Free:** Search Console (working), GA4 (working), Bing Webmaster (needs site verification), Google Trends API
  (alpha; apply), Stack Exchange, BLS, O*NET.
- **Low-cost, optional:** DataForSEO, $50 minimum prepay, after 8 weeks of data.

## 7. Before and after performance

| Measure | Before (validation run, 9 Dec morning, jobs 15–19) [V] | After (final code, 9 Dec afternoon) [V] |
|---|---|---|
| Time per article | 736–1,144 s, mean 956 s (≈ 16 min) | 123–189 s, mean 151 s (≈ 2.5 min); 4 of 4 passed |
| Model calls per article | 50+ (brief, sections, editorial pass, 41 repairs…) | 5–8 |
| Input tokens per article | 107k–174k, mean 135k | 6.5k–9.1k, mean 7.6k |
| Output tokens per article | 5.1k–7.6k | 1.3k–2.1k |
| Model switches per article | 4–5 | 3 |
| Body words | 1,042–1,440 | 596–929 (template ranges 650–1,100) |
| Cost | $0 | $0 |

The directive's targets are about 3–6 minutes and 10–30k input tokens. Both are met, and the token count is below
the range.

## 8. Tokens and memory

- **Tokens:** see §7. The writer prompt is about 2k tokens (the facts are capped at 7,000 characters). Verification
  is 4–5 batched calls; repair is one.
- **Memory** [V]:
  - one model resident at a time (5.6–6.3 GB);
  - containers together about 0.65 GB (web 135 MiB, worker 71 MiB, database 207 MiB, test bench about 240 MiB);
  - Docker VM process about 0.8 GB (8 GB allotted).
- **Docker is not the memory pressure** on this 16 GB Mac; the local model is. Optional: cap the Docker VM at 4 GB
  in Docker Desktop. That's a setting on your machine; I didn't change it.
- **Swap** [V]: 257 samples every 15 s, 16:15–17:25, covering 19 generation runs (jobs 22–41), 13 of which passed. Swap started at 9.6 GB, peaked at 10.5 GB (+0.9 GB) and ended at 7.8 GB. Free memory never fell below 13%. Morning validation run, for comparison: peak 11.3 GB, and Docker Desktop once stopped at about 21 GB (8 Dec). Swap was already 9.5 GB when the run started (desktop apps), so growth is the measure.
- **Ollama isolation:**
  - Ollama listens on 127.0.0.1 only;
  - the containers reach it through `host.docker.internal`.
- **Long transactions (finding; fixed 12 Dec, see the closure note at the end):** a `blog.generate` job runs in one
  database transaction from start to finish. Observed in `pg_stat_activity`: "idle in transaction" while the model works.
  - **What it holds:** the row lock on its topic and the lock on its own `jobs` row. Its `model_usage` rows stay
    invisible to other sessions until it commits.
  - **Effect today:** a portal action on the same topic waits until the job ends (about 3 minutes now; 16 before).
    Spend is only counted at the end of the job. There is one worker, so jobs don't contend.
  - **Recommended fix [F]:** commit after each stage (topic status, usage, checkpoint) and hold no transaction across
    a model call. This is a small refactor of the job handler, deferred to keep this phase's change set stable.

## 9. Representative weekly calendar

Open http://localhost:8000/calendar (week view) or `?view=list`. Use the week picker for 14 and 21 December.
Times are US Eastern; the cadence is 3 a week.

| Day (ET) | Status | Template | Headline | Course(s) |
|---|---|---|---|---|
| Thu 10 Dec, 9:00 | Ready for review | What's changing | MSK Express Brokers Now Support Kafka DeleteRecords API | Apache Kafka; related: Apache Pig |
| Mon 14 Dec, 9:00 | Ready for review | Beginner-friendly explainer | Selenium Grid Explained: How It Speeds Up Testing | Selenium |
| Wed 16 Dec, 9:00 | Ready for review | Career and skills guide | Configuration Manager Skills for Your Next Career Move | SCCM; related: SharePoint Developer |
| Fri 18 Dec, 9:00 | Ready for review | Common mistakes and learning tips | Avoid AWS DevOps Pitfalls Early | AWS DevOps |
| Mon 21 Dec | Failed (removals over the limit; see §12) | Practical problem-solver | Fix SharePoint Framework Errors Without Losing Your Mind | — |
| (audit) Wed 9 Dec, 7:14 | Unpublished: planned for Wed 23 Dec; moved forward, published and withdrawn on the test bench (§12) | Beginner-friendly explainer | MuleSoft AnyPoint Platform: Integration Made Simple | MuleSoft |
| Fri 25 Dec | — | — | US federal holiday: no slot | — |

**How the four December packages reached the calendar:**
- The topics came from the research run and the trend topic from release news. One topic was proposed by hand at
  score 45, as its rationale records.
- Each package was generated on the final code; the week of 21 Dec was planned by "Plan the week" in the portal.
- The four are left **Ready for review** for you; none is approved.

## 10. Article previews

For each package, open the link below, sign in, then click **Preview on website ↗**. The draft opens on the local
test bench as the site renders it: noindex, with the signed preview link. The live site is never contacted.

| Item | Template | Package page | Words | Fact-check | Meta source |
|---|---|---|---|---|---|
| 12 | What's changing | http://localhost:8000/approvals/12/package | 671 | 24 material of 43 checked; 11 removed | rules (the description mentioned cost) |
| 10 | Explainer | http://localhost:8000/approvals/10/package | 929 | 23 of 62; 4 removed | model |
| 13 | Career guide | http://localhost:8000/approvals/13/package | 851 | 9 of 47; 4 removed | model |
| 11 | Mistakes and tips | http://localhost:8000/approvals/11/package | 596 | 15 of 32; 6 removed | rules (the writer's title lacked the keyword; generated before the structured retry was added) |
| 14 | Explainer (audit) | http://localhost:8000/approvals/14/package | 714 | 15 of 42; 1 removed; **diagram kept** | model |

**Checked on all four test-bench previews (posts 36–39)** [V]:
- `noindex`, `og:type` article and BlogPosting JSON-LD present;
- the featured image present;
- no leftover Markdown, citation markers, META lines or broken characters.

The featured images were inspected visually: brand mark, kicker, wrapped title, no artefacts.

**What a reviewer should look for** [J]:
- **12:** clear and useful. It repeats "storage costs" a little.
- **10:** a strong hook and good pacing. One sentence lost its antecedent after a removal, and there are some legacy
  Selenium 2 terms.
- **13:** practical. Its "how it fits" section is thin and repeats a dated Windows 10 Mobile detail.
- **11:** concise and useful. It's slightly under the template's length range (a warning only).

## 11. SEO and conversion

| Element | State [V] |
|---|---|
| H1 title | Topic headline from the template pattern; no clickbait (validators) |
| SEO title and meta description | From the writer or the metadata call; validated: 20–60 and 70–155 characters, keyword, no price, filler or first person. Falls back to rules |
| Slug, canonical, OG, JSON-LD | Slug from the core keyword; canonical, `og:type article`, BlogPosting and BreadcrumbList are rendered by the website (3 Dec work) |
| Keywords and tags | Core keyword in the title, the opening and one H2 (validators). Tags are internal: the website has no tag support, and no meta keywords are emitted |
| Alt text | Featured image and diagram alt text from the title and labels |
| Internal links | Course page(s), all courses, demo or contact page. Only existing, cleared URLs; checked |
| External links | At most 4 inline links to the sources, plus "Further reading" |
| Conversion | One or two relevant courses, Explore all courses, a demo or advisor CTA, and a closing question for comments. No prices, guarantees or placement claims |
| Related articles | Not added: the website has no related-posts block, and adding one is a website change [F] |

## 12. Tests

**Automated** [V]:
- `uv run pytest`: **388 passed**, 0 failed. That includes 30 tests in `tests/test_marketing_blog.py`: templates,
  claim triage, parsing, natural links, the end-to-end package, prices, injection, structure, outline slips,
  metadata call, slot on regeneration, storable characters (package and edit), retry after regeneration, week
  planning, statuses, calendar page, plan button, template settings, freshness and news matching.
- `ruff` on the changed files:
  - `app/blog`, `app/research/topics.py`, `app/jobs` (except one pre-existing finding in `worker.py`), `app/config.py`
    and the new tests are clean;
  - `app/web/main.py` has only the FastAPI `Depends`/`Form` pattern (B008) the committed baseline already uses, and
    one pre-existing `except Exception`.
- `pip-audit`: no known vulnerabilities. Secret scan: clean.
- Website: no website code changed in this revision, so `local/test_api.py` wasn't rerun (54/54 on 9 Dec).

**Live, final code, local models, PHP test bench** [V]:

| Step | Result |
|---|---|
| Plan the week of 21 Dec ("Plan the week" on the calendar) | `blog.weekly_plan` succeeded in 110 s. 2 topics for 2 free slots (25 Dec is a federal holiday). Collectors: Search Console, GA4 data, Stack Exchange, Wikipedia, RSS, competitors and BLS OK; Bing, O*NET and USAJOBS not configured |
| Batch Gate 1 (calendar) | "Approved 2 topic(s)" |
| Generation | MuleSoft explainer: submitted in 118 s, **diagram kept**. SharePoint how-to: **blocked**, 17 of 50 sentences removed (> 30%): the headline promised error fixes the evidence did not support |
| Batch Gate 2 (calendar) | Item 14 approved, bound to version 26 and its hash |
| Reschedule while approved | Refused: "Reopen the item first: its approval covers the time it was approved for" (correct) |
| Scheduled publish, first attempt | **Failed:** HTTP 422, the diagram's alt text had "→". Dead job, alert raised, calendar showed Failed. Fixed in code (§1) |
| Regeneration after the fix | 2 runs, both blocked: once by the keyword-in-opening check (fixed: generic product nouns), once by the removals limit (33%). The topic then had no regenerations left (limit 3) |
| Approver edit at Gate 2 | Replaced the arrows; saved as version 27, checks pass, back to pending; re-approved for 7:14 ET |
| Scheduled publish | Published at 17:44:01 IST for a 17:44 slot. Checks: page 200, canonical, sitemap, state published, hash matches, BlogPosting JSON-LD |
| Unpublish | Draft again within 1 s; the test-bench page returns 404 |
| Representative packages | 4 of 4 submitted on the final generation code (§7, §10). Previews render on the test bench with no artefacts |
| Pages | `/calendar` (week and list views), package pages, Knowledge and Topics all return 200 |

**Generation reliability today** [V]: 22 live runs (jobs 22–48), 13 passed and 9 were blocked by checks. None
crashed.
- **7 blocks had causes now fixed in code:**
  - the first round's over-strict claim triage and keyword checks;
  - the outline slip;
  - the salary split;
  - the product-noun keyword check (twice).
- **2 were removal-limit blocks:** the evidence didn't support the article. That's the guard working as designed.
- **On the final code:** 5 of 7 runs passed (jobs 35–38 and 41).

Expect about one package in four or five to need a Retry or Regenerate, which the calendar shows as Failed with its
reason.

## 13. Security

- **No new write path to the website.**
  - Publishing, preview and unpublish use the existing HMAC-signed, idempotent API, test bench only.
  - The platform refuses `cyberascent.com` unless it runs in production with live publishing explicitly enabled.
- **New portal routes:**
  - `/calendar` is read-only (`approvals.view`);
  - `/calendar/plan` and `/settings/templates` need `approvals.decide` and CSRF, and are audited.
  - Batch Gate 2 reuses `approvals.batch_approve`, which binds each version and hash and refuses changed packages.
- **Prompt injection:**
  - facts are fenced (`<<FACTS … <<END`) and the system prompt says to ignore instructions inside them;
  - the model cannot add links, prices or courses: code adds them, and a test plants all three.
- **Prices:** checked per sentence before any shortcut, and again on the whole package. Attributed BLS salary figures
  stay allowed, and the "U.S." abbreviation no longer separates them from their source.
- **Scans:**
  - `pip-audit`: no known vulnerabilities;
  - secret scan of the diff and new files: no findings;
  - no secret paths in the working tree status.
- **Unchanged open risks:** proposal §19.2 and §19.5.

## 14. Limitations

1. **Editorial quality is good enough to review, not to publish unattended.** The articles now read as marketing
   blogs, but each still needs a light edit: orphan sentences after removals, dated details from legacy documentation
   and the occasional generic sentence. Approval at Gate 2 is the control.
2. **Diagrams are rare.** Labels must appear in the article. The writer often omits the VISUAL line, and the
   metadata call's labels sometimes don't match, so the diagram is dropped rather than forced.
3. **Local models on 16 GB:** 2–3 minutes per article is fine for 3 posts a week. A production host is still
   decision D1.
4. **Freshness checks cover timely posts only.** Evergreen posts aren't re-fetched on publish day.
5. **Mid-week trend topics need a score of 55 or more.** Today no release item reached 55 (Kafka scored 48), so the
   trend topic was proposed by hand at 45, as its rationale records.
6. **Related articles and a "How we create content" page** need website changes (not authorised).
7. **Long database transaction per generation job** (§8): fixed 12 Dec (closure note).

## 15. Information and approvals needed

| Item | Why | Blocking? |
|---|---|---|
| Your review of the 4 packages and the calendar (§9, §10) | The stop point of this directive | Blocks GitHub submission |
| Approval to commit and push both repositories | Directive: no commit without it | Blocks GitHub submission |
| Whether to switch on weekly autoplanning (`CA_BLOG_AUTOPLAN`) | It runs research and drafting jobs unattended (nothing publishes without both gates) | No |
| Approval for the small hosted comparison (under $1) | Choose the production writer | Blocks production, not this phase |
| Client: a "How we create content" page and a related-posts block on the website | Disclosure and internal linking | No |
| Client: confirm the trend threshold (55) and the cadence (3 a week) | Editorial policy | No |

No new credentials are needed.

## 16. GO / NO-GO

**GO**, after your review, for:
- accepting this revision as the locally validated marketing blog agent with a weekly calendar;
- submitting both repositories to GitHub once you approve the commit.

**NO-GO** for:
- **Production or unattended publishing:** it needs a production model host (D1), the client approvals, the deploy
  prerequisites and the per-stage commit fix (§8).
- **Switching on autoplanning** before the client has seen one planned week.

### Readiness assessments

| Area | Readiness | Basis |
|---|---|---|
| Functional | **Ready (local)** | 388 tests. Full cycle live on the final code: plan the week → batch Gate 1 → generate → batch Gate 2 → approver edit → scheduled publish at the minute → verify → unpublish (§12) |
| Editorial quality | **Reviewable; light edit needed** | Hook openings, plain language, engaging headings, natural links and a real ending. Some orphan sentences and dated details remain (§1, §14) |
| Market intelligence | **Partial, adequate for now** | Search Console (US) and GA4 working; public signals; news matching by course name. No keyword-volume source until Bing Webmaster or DataForSEO |
| Security | **Ready for local and staging** | Signed, idempotent publishing; gates bind versions; CSRF and audit on the new routes; scans clean; one transaction finding (§8) |
| GitHub submission | **Ready after your review** | Tests and lint green, `pip-audit` clean, secret scan clean. Leave `.vscode/` out. Nothing committed |
| Production deployment | **Not ready** | D1 host, client approvals, Imunify360 whitelist, live API keys, CR-001 on live, a verified backup |

## Wave 2 closure note (12 Dec 2026)

**Committed and pushed** on 12 Dec with your approval: branch `wave-2` of `cyberascent-platform`, and branch
`wave-2` of the website repository. Nothing merged or deployed.

**§8 long transaction: fixed.** `blog.generate` now runs in stages:
1. it claims the topic and commits "drafting" (the portal refuses actions on a drafting topic);
2. it commits before every model call, so no transaction or row lock is held while the model works;
3. the package, the topic update and the job completion commit together. The worker checks the lease again under
   lock first, and a lost lease rolls the submission back.

On a model error the topic goes back to "approved", as before. A crash leaves it "drafting", and the requeued job
picks it up.

**Evidence:**
- Tests: 3 new (no lock while the model works, model failure, lost lease); 391 pass. The lock test fails on the
  old code.
- Live check on the local stack with the real model: a retry of topic 17 gave item 15 ("Fix SharePoint Framework
  Errors Without Losing Your Mind"). It is pending, with 0 failed checks, scheduled Mon 21 Dec 9:00 ET, and took
  1 min 46 s.
- 26 samples at 4-second intervals during the run: no session idle in transaction, and no row lock on `topics` or
  `jobs`.

**Packages awaiting your review:** items 12, 10, 13, 11 (§9) and 15.

**Decisions still open (none blocks Wave 2):**

| Item | Current setting |
|---|---|
| Weekly autoplanning | Off (`CA_BLOG_AUTOPLAN=false`) until the client has seen one planned week |
| Hosted writer comparison (< $1) | Not run; needs your approval. Blocks production, not development |
| Trend threshold (55) and cadence (3 a week) | Client to confirm |

**Status: Wave 2 closed for development.** Production readiness remains as in §16 (host D1, client approvals,
deploy prerequisites).
