# Phase 2A completion report: blog and SEO agent

**Date:** 9 December 2026 (work 8–9 Dec). **Scope:** the approved Phase 2A (local implementation and audit).
**Superseded in part (9 Dec, afternoon):** the marketing revision, the editorial calendar and the new measurements are
in `docs/phase-2a-final-editorial-report.md`. That report takes precedence where the two differ.

**State:** implemented and tested locally. Nothing committed, pushed, deployed or published live. The live website
and paid services were not touched.

Labels: **[V]** verified here by test or measurement · **[R]** published source · **[J]** engineering judgement.

## 1. Executive summary

Phase 2A is implemented and validated **locally**. The blog agent researches a topic from public sources, plans it,
writes it, checks every sentence against the cited sources, repairs or removes what it can't support, builds images
and metadata, and submits a package to Gate 2. There a person can preview it on the website test bench, edit it,
regenerate it, approve it, schedule it and, on the test bench, publish and unpublish it.

**Validation, 9 Dec:**
- 5 generation runs on 4 real topics, using real local models and real public sources;
- **5 of 5 reached Gate 2 with no blocking check failed**, no crash and no resume needed;
- **about 16 minutes per article** on a 16 GB Mac;
- **one model resident at a time** throughout (382 samples);
- peak swap 11.3 GB.

The thin 313-word article is solved at its root, evidence starvation:

| Measure | Before (8 Dec) | After (9 Dec) |
|---|---|---|
| Words in the body | 278 | 1,042–1,440 |
| Content sections | 1 | 4–5 |
| Sources cited | 1 | 2–5 |

**Honest quality verdict [J]:**
- **Strengths:** the articles are accurate, specific and cited.
- **Weaknesses:** they read as competent paraphrases of vendor documentation, not as articles with an original angle.
  Intros are weak, some sentences restate others, and tables and diagrams did not reach a live package; both are
  fixed in code since, and the diagram was verified on real data.
- **What a reviewer must do:** every package needs a real edit at Gate 2. This is the designed control, but review
  time is the cost.

**Recommendation:**
- **GO** to submit Phase 2A to GitHub after your review.
- **NO-GO** for production or unattended publishing (§16).

## 2. Phase 2A deliverables

| Deliverable | State |
|---|---|
| Research: topic discovery, scoring with visible components, Gate 1 approve / edit / reject / retry | Done, tested [V] |
| Evidence: vendor seed pages, related-page discovery (same host and section, robots.txt), headed passages, Wikipedia, BLS for career topics | Done, live [V] |
| Specialised local models by role, configurable (`CA_MODEL_ROLES`), lifecycle managed (one resident, budget, release, timeouts, retries, checkpoint resume) | Done, live [V] |
| Pipeline: plan → write → editorial pass → verify every sentence → batched repair → de-duplication → metadata | Done, live [V] |
| Compliance: no prices except attributed official wage data, banned claims, on-hold courses, links, copying, first person | Done, tested [V] |
| Images: featured image; diagram from the brief (labels must be in the article) | Featured: live [V]. Diagram: in code, rendered from a real brief (§7), **not yet in a live package** |
| SEO, GEO and AEO: title, meta description, slug, FAQ, BlogPosting and Breadcrumb JSON-LD, canonical, citations, answer-first intro | Done [V]; FAQ rich results are retired by Google, so the markup is emitted and no rich result is claimed |
| Scheduling: US Eastern slots, holidays, conflicts, cadence, missed window back to a person | Done, tested [V] |
| Gate 2: package view, edit, reschedule, reject, approve (bound to version and hash), **preview on website**, **regenerate** | Done, tested and live [V] |
| Publishing to the website test bench at the approved time, then verify and unpublish | Done, live on the test bench (8 Dec) [V] |
| Performance monitoring: per-URL US data, index checks, refresh tickets | Done, tested with simulated data [V] |
| Security remediation and audit, both repositories | Done (§11; proposal §19.5) |
| Documentation | This report; proposal v2; design addendum; both `CLAUDE.md` files |



## 3. Root cause of the 313-word article

**Question:** was the first real article (topic 7, SharePoint, 313 words, one cited source) thin because of the
model, or because of the system around it? **Answer [V]:** mostly the system. The model limits came second.

| Investigated | Measured on the 8 Dec run (topic 7) | Verdict |
|---|---|---|
| Evidence available | **2 sources**: one Microsoft Learn page and an 808-character Wikipedia summary. The curated list has 15 vendor pages for ~165 courses; nothing found more | **Primary cause** |
| Evidence extraction | The vendor page had 7,268 characters of text; **1,562 reached the model** (21%), as one excerpt | **Primary cause** |
| Fact availability | "SPFx supports React, Angular and Vue.js" is on the page but was outside the excerpt, so the claim check **removed a true sentence** as unsupported | Confirms the above |
| Context window | Largest prompt 1,108 tokens of 8,192 (13%) | Not a cause |
| Output limits / truncation | Section answers averaged **67 tokens** (max 108) against a 700-token limit; none hit the limit | Not a cause |
| Prompt architecture | Every section got the **same 1–2 excerpts**; the planner saw only 500 characters per source; sections did not know the outline, so they repeated each other and the checks removed the repeats | **Contributing cause** |
| Structured output | Brief JSON valid on all 3 attempts (677 tokens average) | Not a cause |
| Validation / compliance | Removed 3 of 19 sentences: one true (excerpt cut), two genuinely unsupported (a misattributed BLS employment figure; an invented setup claim). The rules were right; their input was too small | Not over-restrictive |
| Off-topic evidence | A BLS wage/employment source was added to every article, inviting a "demand" section the topic did not need (the misattributed figure came from it) | **Contributing cause** |
| Model | qwen2.5 7B wrote short, generic sections from thin input and misattributed a statistic | Secondary cause |
| Runtime speed | Decode 9.8 tokens/s for a 7B model fully on GPU, about a third of what the chip allows: the Mac was **on battery in Low Power Mode with 20 GB of swap in use** | Execution-time cause, not quality |

**What changed because of it [V]:**
1. **Evidence discovery.** Each curated vendor page's links are ranked against the topic, and up to 4 related pages
   are fetched from the same host and documentation section. For example, the SharePoint seed page leads to web
   parts, extensions, the development environment and REST pages. robots.txt is honoured, and every fetch goes
   through the SSRF-safe fetcher with that host alone allowed.
2. **Passages, not a cut.** Pages are split into headed passages. The most relevant ones, up to 6,000 characters a
   page, are kept, so the React/Angular/Vue paragraph now survives (test).
3. **Per-section allocation.** Each section receives the passages most relevant to its own heading and points
   (≈3,600 characters across its sources), so sections work from different facts.
4. **Planner sees an evidence map:** the heading and opening of every passage, about 7,000 characters, so it plans
   only what the sources can support.
5. **Outline-aware writing** with a style guide (specific names, steps and limits; definitions; no filler) and
   format hints (a table where the plan compares options, a numbered list for procedures).
6. **Wage statistics only for career or commercial intent.**
7. **Deterministic de-duplication** across sections, and the unfinished last sentence of an answer cut off at the
   token limit is dropped.

**Not done, on purpose:** no higher word-count minimum and no citation quota. The 500-word thin-content floor added
earlier stays as a floor, not a target.

## 4. Model selection

**Method:** published evidence first ([R]), then CyberAscent-specific measurements already taken (§15.2–15.3 of
the proposal), then one focused check where the choice mattered most: the verifier, where passing a false claim is
the dangerous error. No exhaustive benchmark, as you directed.

**Runtime decision [R][V]:** keep Ollama. Ollama 0.19+ already runs Apple's MLX engine on Apple Silicon, and the
GGUF models here run through its llama.cpp runner. An independent comparison on a 9B Qwen model found Ollama at
27.3 tokens/s against 21.3 for mlx-lm and 20.1 for LM Studio on the same machine. AirLLM streams layers from
disk to fit very large models in small memory, so it is slower, not faster. It suits a 70B model on a small GPU,
not 8–9B models that already fit. Ollama here already has flash attention and a q8 KV cache.

| Role (tasks) | Model, exact tag | Size resident / context | Licence | Evidence | Known limits | Why selected |
|---|---|---|---|---|---|---|
| **Research and planning** (`blog.brief`: synthesis of the evidence map, angle, outline, per-section source allocation, FAQ, diagram spec) | `qwen3.5:9b` (9.0B, Q4_K_M) | 5.6 GB / 256K (8K used) | Apache 2.0 | [R] Qwen3.5 model card: hybrid reasoning, instruction following, long context. [V] §15.3: timing labels 12/12, the best of all models tested | Slowest of the set (8.6 tok/s on battery) | The strongest planner measured. Planning and writing run back to back on one load |
| **Professional writing** (`blog.section`, `blog.edit`, `blog.repair`) | `qwen3.5:9b` | as above | Apache 2.0 | [V] §15.3: 0/7 guard failures, 60 citations against 12 for qwen2.5, average length on target | Generic phrasing without rich evidence (§3) | The best local writer measured on our drafts |
| **Independent verification** (`blog.claim_check`) | `ministral-3:8b` (8.9B, Q4_K_M) | ~6.0 GB / 256K | Apache 2.0 | [R] Mistral model card (Dec 2025): instruction following, native JSON, 256K context. [V] 24 labelled sentences: **22 correct, 0 false claims passed**, 2 true ones flagged | Flags some true sentences (they are repaired or removed, never published unchecked) | A different model family from the writer, so it doesn't share the writer's blind spots, with zero false passes |
| **Structured output** (`blog.meta` titles and descriptions, topic titles) | `ministral-3:8b` | as above | Apache 2.0 | [R] native JSON output. Every output is validated by code with a deterministic fallback | Length limits sometimes missed (code catches them) | Runs straight after verification, on the same load |

**Evaluated, not selected:**

| Model | Result | Reason |
|---|---|---|
| `granite4.1:8b` (IBM, Apache 2.0, 5.3 GB) | Verifier check: 11/12, **passed one planted false claim** | The dangerous error; rejected as verifier |
| `qwen2.5:latest` | Verifier 23/24, 0 false passes. Writer: short and generic | A good checker, but from the writer's own family (Qwen). Kept installed as the environment default and a fallback |
| `gemma4:e4b` (Apache 2.0, 6.6 GB incl. vision) | Downloaded; not routed | Effective ~4B text model; no evidence it beats the 9B writer or the verifier. Can be removed to free 6.6 GB |
| `qwen3:8b`, `llama3.1`, `phi3:mini` | §15.2–15.3 | Short drafts (qwen3, llama) or fabrication (phi3) |
| ministral-3 14B, Qwen 3.6 27B+, gpt-oss-20b | Not downloaded | 9–14 GB: would swap beside Docker on 16 GB |

All assignments are configuration (`CA_MODEL_ROLES`, or `CA_MODEL_ROUTES` per task). No business logic names a
model, and a hosted model plugs into the same `Provider` interface once approved.

## 5. Final architecture

```
Research (code + APIs)      GSC, GA4, Stack Exchange, BLS, RSS, competitor sitemaps, Wikipedia; Bing/O*NET/USAJOBS
                            ready, need keys → scoring, confidence, cannibalisation checks → Gate 1 (human)
Evidence (code)             seed vendor docs → related pages from their links (same host + doc section, robots.txt)
                            → headed passages (≤ 6,000 chars/page), cached 30 days with hashes
Stage 1 planner role        evidence map → brief (JSON schema): reader, answer, 4–6 sections with points and
                            source ids, FAQ, diagram                                    [checkpoint]
Stage 2 writer role         intro, each section (its own allocated passages, outline-aware), FAQ answers →
                            editorial pass (kept only if facts, citations and numbers survive) [checkpoint]
Stage 3 verifier role       every sentence: copy check, price rule, numbers in cited sources, vendor source for
                            product claims (code) → verdict against the cited sources' best passages (model)
                            → failing sentences: writer repairs them all → verifier re-checks; 2 rounds, then removed
Stage 4 structured role     SEO title + meta description (validated; rule fallback)
Code                        de-duplication, links, CTA from KB facts, sources list, disclosure, Markdown → nh3,
                            validators + compliance guard, featured image + diagram, next free slot, JSON-LD
Gate 2 (human)              package page: exact HTML, images, SERP preview, checks, fact-check report, schedule;
                            preview on the website; approve / edit / reschedule / reject / regenerate
Publish (code)              at the approved time only; exact version and hash; verify; unpublish
Monitor (code)              per-URL US clicks, engaged sessions, index checks, refresh tickets
```

**Model lifecycle [V] (gateway, `Residency`):** one model resident at a time. Before a different model is used,
every other resident model is unloaded (`keep_alive: 0`, then the code waits until Ollama confirms). The new model
is checked against a memory budget (default 9 GB), and loading a larger one is refused as `ModelTooLarge`, which is
permanent. Consecutive calls to the same model skip all of this (`keep_alive` 5 minutes). Every job releases all
models when it ends. Other limits:
- explicit `num_ctx` (8,192), with prompts that would overflow it refused;
- `num_predict` per task;
- `done_reason = length` detected, and the unfinished sentence dropped;
- a 300-second timeout per call;
- one retry on a dropped connection, then the job's own retries (3).

Stage outputs are checkpointed beside the article's images, so a retried job resumes after the last finished
stage. Per-stage calls, tokens, time and model-load time are stored in the package (`meta.run`).

## 6. Before and after: content quality

**Deterministic measurements [V]** (`evalpkg.py`, the same script for every package; "code" says which build ran):

| Package | Code | Words | Content H2 | Sources in pack / cited (hosts) | Citation markers | Sentences checked / unsupported / repaired / removed | Repeats removed | Metadata | Blocking failures |
|---|---|---|---|---|---|---|---|---|---|
| SharePoint, before (item 6 v2) | 8 Dec | 278 | 1 | – / 1 (1) | 6 | 19 / 3 / 0 / 3 | – | – | **Length** |
| HDFS, before (item 7 v1) | 8 Dec, pre-fix | 1,797 | 5 | 6 / 5 (1) | 73 | 81 / 29 / 26 / 3 | 0 | rules | none; but citation debris, repetition, an off-topic YARN section |
| Tableau (item 8 v1) | 9 Dec, build 1 | 1,369 | 4 | 3 / 2 (1) | 53 | 68 / 30 / 14 / 16 | 2 | rules | none |
| Power BI Embedded (item 9 v1) | build 1 | 1,056 | 4 | 7 / 5 (1) | 51 | 53 / 17 / 7 / 10 | 0 | rules | none |
| HDFS, after (item 7 v2) | build 2 | 1,245 | 4 | 5 / 4 (1) | 15 | 65 / 18 / 13 / 5 | 1 | rules | none |
| SharePoint, after (item 6 v3) | build 2 | 1,042 | 5 | 6 / 5 (1) | 23 | 70 / 44 / 24 / 20 | 1 | rules | none |
| Tableau, after (item 8 v2) | build 3 | 1,440 | 5 | 3 / 2 (1) | 22 | 63 / 25 / 14 / 11 | 7 | **model** | none (length warning) |

Builds:
- **Build 1:** the morning's fixes.
- **Build 2:** adds the table, citation-run and meta-fallback fixes.
- **Build 3:** adds the dotted-name, meta-trimming and diagram-matching fixes.
- **Final code:** adds the comparison-diagram fallback and the citation-debris clean-up. It was tested and its
  diagram was rendered from item 8's real brief, but it was not used for a full generation (§7).

**What changed, and why it worked:**
- **Evidence:**
  - the planner sees an evidence map;
  - each section gets its own best passages;
  - related documentation pages are discovered;
  - the verifier sees the right passages, so true facts are no longer removed for being outside an excerpt.
- **Orchestration:** sections are planned with an outline and style rules, then edited, verified and repaired in
  batches by role.
- **Presentation:** citations are normalised, repeats removed, and one citation shown per run of sentences.

**Editorial reading [J]** (my rubric, 1–5; not a client review):

| Package | Accuracy | Usefulness and depth | Readability | Structure and SEO | Edit needed before publishing |
|---|---|---|---|---|---|
| HDFS v2 | 4 | 3 | 4 | 4 | Light: intro orientation sentence |
| Tableau v2 | 4 | 3 | 3 | 4 | Medium: the syntax section restates itself; intro |
| SharePoint v3 | 4 | 3 | 3 | 3 | Medium: two near-duplicate sentences de-duplication missed; thin intro |
| Power BI v1 | 4 | 3 | 3 | 3 | Medium: an orphaned "You will also learn" sentence; "the.NET" (fixed since) |

**Common weaknesses (not fixed; they need better models, wider research or the reviewer):**
- **No original angle:** each article is built from one vendor's documentation (one host per article).
- **Weak intros:** the orientation sentence ("You will learn…") often fails the check and leaves an orphan.
- **Tables:** none reached a live package. The writer produced one once (item 8 v1); the checker broke it, which is
  fixed since.
- **High removal rate:** the strict 8B verifier marked 17–63% of first-draft sentences unsupported. This is the safe
  direction, but it thins sections.

## 7. Rendered previews (local only)

Each link opens the draft on the PHP test bench exactly as the site renders it (noindex; the live site is never
contacted). The links expire on 12 Dec; make a new one with **Preview on website** on the package page, or
`docker compose exec web python -m app.cli preview ITEM_ID`.

| Package | Website preview | Portal (sign in) |
|---|---|---|
| Tableau v2 | http://localhost:8080/blog-details/32?preview=1797058624.4720ea5f5f6ea8539e1180a9330f6f678ad914695718233ddf596fdf1c46de8c | http://localhost:8000/approvals/8/package |
| Power BI Embedded v1 | http://localhost:8080/blog-details/33?preview=1797055439.7e93c9575765a7b558ae6aba29f09c26b72a3fa8faab75f8b494fa3b0d379e27 | http://localhost:8000/approvals/9/package |
| SharePoint v3 | http://localhost:8080/blog-details/34?preview=1797057477.3f81dcafc29bf194253a81b472a1729ddddb92692c667baf587c9a563d5fb7aa | http://localhost:8000/approvals/6/package |
| HDFS v2 | http://localhost:8080/blog-details/35?preview=1797057478.116d79fa3bbd73c58c57ec13a316d6261f269bef4173fc315777177a0b0b188b | http://localhost:8000/approvals/7/package |

Each rendered page was checked: title, noindex and BlogPosting JSON-LD are present [V]. Diagram rendered by the
final code from item 8's real brief and article:
`docs/proposals/2026-12-08-benchmark/phase2a-diagram-tableau-real-brief.png` (1200×426, 27 KB, alt text set).

## 8. Resource use and execution time (live, 9 Dec, 10:40–12:27)

| Measure | Value [V] |
|---|---|
| Generation runs | 5 (jobs 15–19): 5 succeeded, 0 failed, 0 resumed |
| Time per article | 736–1,144 s; **mean 956 s (about 16 min)** |
| Model-loading overhead | 36–51 s per article (mean 43.5 s, **about 4.5%** of run time); 4–5 model switches |
| Tokens per article | in 107k–174k (mean 135k); out 5.1k–7.6k (mean 6.2k) |
| Largest stage times (Tableau v1) | Repairs 279 s (41 calls), editorial pass 200 s, brief 87 s, verification about 3–4 s per sentence |
| Models resident at once | **Never more than 1** (382 samples, every 15 s); largest 6.29 GB (`qwen3.5:9b`) |
| Memory | Free memory at least 10%; swap peaked at 11.3 GB. The machine runs Docker (8 GB VM) and desktop apps |
| Worker container | At most 100 MiB |
| Failure recovery | 8 Dec: Docker Desktop stopped under memory pressure (21 GB swap, before the residency fix); job 14 resumed from its checkpoint on restart |
| Cost | $0. Local models only; no paid API called |

## 9. Expected versus actual acceptance

| Criterion (proposal §15.1, §22) | Expected | Actual |
|---|---|---|
| Guard failures at Gate 2 | 0 | **0 in 5 of 5** [V] |
| Unsupported product or CyberAscent claims | 0 | Every sentence checked; 0 failed sentences left in [V]. An 8B verifier is not proof: **0 false passes in 24** labelled sentences |
| Placeholder links, duplicated sections | None | None [V]. Some near-duplicate **sentences** remain (2 packages) |
| Factual sentences cited | ≥ 90% | Every kept sentence passed a check against its cited sources. Display now shows one citation per run of sentences from the same sources |
| Reviewer edit ≤ 20 min and ≤ 15% of words | Measured | **Not measured yet:** needs Uma or Srinivas to review (recorded automatically when they do) |
| Images | Featured plus diagram | Featured 5 of 5. Diagram **0 of 5 live**; fixed and rendered from a real brief |
| Tables or lists where useful | Where sources allow | 0 of 5 live |
| Metadata within limits | 120–155 preferred | 5 of 5 within the 70–155 block range; from the model 1 of 5 (after the trimming fix) |
| Time per article on this machine | Not set | about 16 min |



## 10. Test results

| Suite | What it covers | Result |
|---|---|---|
| Platform unit and integration (`uv run pytest -q`, real PostgreSQL, fake models and sites) | Everything from Wave 1 plus Phase 2A: research, Gate 1, pipeline, compliance, images, connectors, scheduling, web routes, security, quality fixes | **358 passed, 0 failed** [V] (9 Dec, after the last fix) |
| Lint (`ruff check app tests`) | Code style and common bugs | Phase 2A files: clean. The rest of the codebase: 95 older findings, 86 of them FastAPI's `Depends()` default pattern (B008); none new |
| `pip-audit` | Known vulnerabilities in dependencies | No known vulnerabilities [V] (9 Dec) |
| Website API (`local/test_api.py`, PHP test bench) | Signing, idempotency, sanitiser, drafts, publish and unpublish, media | **54/54** [V] (9 Dec) |
| End-to-end (`e2e.py`, live local models, test bench) | Sign-in with 2FA, Gate 1, generation, Gate 2, regenerate, preview; publish and unpublish on 8 Dec | Live run; results in §6 |
| Failure recovery (live) | Docker Desktop stopped mid-generation on 8 Dec. After the restart, job 14 resumed from its checkpoint without repeating the brief or the sections | Passed [V] |
| Resource (live) | Memory, swap and resident model sampled every 15 s throughout the validation run | §8 |

**Simulated and live, kept apart:**
- **Simulated:** the pytest suites use fake models, sites and clocks.
- **Live:**
  - §6–§8 come from the real local models and the real PHP test bench;
  - research fetches real public pages (vendor documentation, Wikipedia, BLS) through the SSRF-safe client;
  - no live website, no paid API and no publishing outside the test bench.

## 11. Security findings and remediation

Full table, with the controls verified and the risks accepted for development: proposal v2 §19.5.

**Found and fixed in this round [V]:**
1. **Preview could unpublish a live post.** The website's draft save always sets `status = 0`. Preview now refuses
   published items and posts the site reports as live.
2. **Regenerate double click queued two jobs.** It is now refused while one is queued or running.
3. **Regenerate during drafting hung the request** for the length of the generation. It now uses a `NOWAIT` lock
   and returns a clear message.
4. **Tests could unload models on the developer's real Ollama.** An autouse fixture now isolates them.
5. **Memory exhaustion stopped Docker Desktop.** Fixed by single residency, a memory budget, release after each
   job, and checkpoint resume.
6. **Malformed citations from the model** reached the article. They are now normalised in code.

**Open, accepted for development:**
- **Ollama has no authentication** (it listens on 127.0.0.1 only).
- **Long transaction:** each generation is one long transaction.
- **Verifier sample:** the 8B verifier's check covered 24 sentences.
- **Media bytes:** the website stores media bytes without re-encoding (low).

None of these blocks local use. Each has a production action in §19.5.

## 12. Changes across both repositories (uncommitted)

**Platform (`cyberascent-platform`, branch `wave-1`):**

| Area | New in Phase 2A |
|---|---|
| Research | `app/research/` (collectors, scoring, Gate 1, regenerate) |
| Blog pipeline | `app/blog/` (evidence, pipeline, compliance checks, validators, images, scheduling) |
| Connectors | `app/connectors/` (website publish, preview, unpublish) |
| Security | `app/net.py` (SSRF-safe fetch), `app/secretbox.py` (TOTP encryption) |
| Database | `migrations/versions/20261208_0003_phase_2a.py` |
| Web | `templates/topics.html`, `templates/package.html` |
| Tests | 7 new test files |
| Docs | `docs/` |
| Knowledge | `knowledge/brand/`, `knowledge/sources.csv` |

- **Modified:** 28 existing files (gateway, jobs, config, web, models, compose, tests, `CLAUDE.md`).
- **Dependencies:** `markdown-it-py`, `nh3`, `pillow`, `feedparser`, `cryptography` (approved through proposal §23,
  pinned in `uv.lock`).
- **Not for commit:** `.vscode/` is untracked editor configuration. Leave it out of the commit or add it to
  `.gitignore`.

**Website (`cyberascent`, branch `feature/automation-integration`):**
- `controllers/Api.php` and `config/routes.php`: the signed media endpoint;
- `local/test_api.py`: media checks;
- `.gitignore`: the client course master;
- `CLAUDE.md`: entries for 8 and 9 Dec.

There is no website change for previews: they use the existing draft API.

## 13. Remaining limitations, blockers and external dependencies

1. **Editorial quality is reviewable, not publish-ready.** See §6 and the readiness assessment. Every package still
   needs a person's edit at Gate 2. This is the intended design, but review time is the real cost.
2. **Speed on this Mac:** about 16 minutes per article (§8). A 16 GB machine running Docker swaps heavily. Production needs
   either a ≥ 24 GB host or a hosted model; both need your approval and budget (the hosted benchmark is deferred,
   §15.5).
3. **Research reach is narrow by design.** It covers vendor documentation from the course's own seed pages plus
   related pages, Wikipedia, and BLS for career topics. There are no competitor pages and no community Q&A, so
   original angle comes from structure and comparison, not from new data.
4. **Search Console:** resolved. The service account sees `sc-domain:cyberascent.com` (reverified 9 Dec,
   `docs/editorial-research-2026-12.md` §5), and US query data feeds topic scoring.
5. **Course facts:** durations are missing for 175 of 176 courses, so there is no Course structured data.
6. **Legacy posts** can't be updated by the API (proposal §12; needs a website-change approval).
7. **Deployment prerequisites** (not started; outside this phase): Imunify360 whitelist, live API keys, CR-001 on
   live, a verified backup, and the client's written approval.

## 14. What I need from you

| Item | Why | Blocking? |
|---|---|---|
| Your review of the packages (§7 links) and a GO/NO-GO decision | The approval gate in your directive | Blocks GitHub submission |
| Approval to commit and push both repositories | Your directive: nothing goes to GitHub before it | Blocks GitHub submission |
| Decision on the production model host: a ≥ 24 GB machine, or the hosted benchmark (under $1, §15.5) | Speed and editorial quality in production | Blocks Wave 2 production use, not Phase 2A |
| Uma or Srinivas to review one package as approvers | Real review-time data (acceptance §22) | No |

No new credentials are needed for local work.

## 15. Manual verification

1. Start the stack:
   - Docker Desktop running;
   - in `~/Projects/cyberascent-platform`, run `docker compose up -d`;
   - in `~/Projects/cyberascent/local`, start the test bench as in its README;
   - Ollama running (`ollama ps`).
2. Open http://localhost:8000 and sign in with your marketing-owner account and TOTP.
3. On **Approvals**, open each package listed in §7. Check:
   - the article reads well and every factual sentence has a citation that supports it (click the sources);
   - the FAQ, the CTA (an advisor call, no price), the images and the diagram;
   - the metadata and the slot.
4. Click **Preview on website ↗**. A new tab opens the draft on the test bench as the site would render it
   (noindex, draft only). The live site is never contacted.
5. Optional: click **Regenerate** on one package. A new version appears in Approvals in about 15–20 minutes.
6. Tests:
   - in the platform folder, run `uv run pytest -q`;
   - website: `CA_API_KEY=<test-bench key> python3 -I local/test_api.py`.
7. Model roles: `CA_MODEL_ROLES` in `.env` (defaults in `app/config.py`). Change a role without a code change, then
   rebuild with `docker compose up -d --build`.

## 16. GO / NO-GO

**GO** for Phase 2A acceptance as a **locally validated, human-reviewed** blog agent, and for GitHub submission
once you have reviewed this.
- Every functional requirement is implemented and tested.
- The integrated live run passed 5 of 5.
- The security findings of this round are fixed.
- The content is safe to put in front of a reviewer.

**NO-GO** for production, live publishing and unattended operation. Reasons:
- **Editorial quality** needs a real human edit (§6).
- **Hardware:** this 16 GB machine is not a production host (§8).
- **Outstanding approvals:** the client approvals and deploy prerequisites are outstanding (§13).

### Readiness assessments

| Area | Readiness | Basis |
|---|---|---|
| Functional | **Ready (local)** | 358 tests; full cycle on the test bench; previews and regenerate live |
| Research intelligence | **Partial** | Correct and safe sources, but narrow: one vendor host per article, no competitor or community sources, so little original angle |
| Editorial quality | **Partial** | Accurate, cited and structured; reads as documentation paraphrase; needs a medium edit at Gate 2 |
| Security | **Ready for local and staging** | Findings fixed and tested; open risks listed with production actions (proposal §19.5) |
| Production deployment | **Not ready** | Needs a production model host, client approvals, API keys, the Imunify360 whitelist and a backup |
| GitHub submission | **Ready after your review** | Secret scan clean, `pip-audit` clean, tests green. Leave `.vscode/` out. Nothing is committed yet |


