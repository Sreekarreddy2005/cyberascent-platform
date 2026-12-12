# Blog Content Marketing and SEO Agent: assessment and proposal

> **Superseded** by `2026-12-08-blog-seo-agent-proposal-v2.md` (same day). Kept for history.

**Status:** proposal for approval, 8 December 2026. Nothing in this document has been implemented, bought or
published, apart from two security fixes to existing code (§12). **Scope:** Wave 2 of the CyberAscent AI
marketing platform, with the SEO, GEO and distribution parts that sit in Waves 3 and 4.

Every claim is labelled:
- **[V]** verified in our code, data or documents;
- **[R]** research finding, with a source in §17;
- **[A]** assumption;
- **[Rec]** recommendation.

---

## 1. Executive summary

**The single biggest finding: today's limit isn't AI writing quality.** It's data, credibility inputs and the route to
live, and fixing those three matters more than any generation technique.

1. **No search data yet.** Search Console access covers only the `ai-ba` subdomain, so we have **no query data
   for www.cyberascent.com** [V]. Without it, topic selection, cannibalisation checks and measurement fall back
   to weaker signals.
2. **Nothing makes CyberAscent's content credible.** We have no named trainers with bios, no expert input and
   no anonymised learner questions [V]. Without them every article is generic, and generic AI content at volume
   is exactly what Google's scaled-content policy targets [R].
3. **The route to live doesn't exist yet.** The publishing API and the CR-001 schema exist and are tested, but
   only locally. CLAUDE.md allows live deployment only at the end of the project [V]. Until the client approves
   an earlier deploy, "automated publishing" can only publish to the local test bench or staging.

**The baseline is small, which makes this a real opportunity** (last 90 days of GA4 [V]):

| Measure | Value |
|---|---|
| Sessions (sum of page sessions) | ≈1,590 |
| Blog pages | ≈47 sessions (≈3%) |
| Google organic | 182 |
| Bing organic | 82 |
| ChatGPT | 39 (AI assistants already send traffic) |

The 16 existing posts are mostly thin (123–1,916 words, half under 600) and several have clickbait titles [V].

**[Rec] The system:** a research-driven agent with the documented two human gates:
1. You approve a batch of **titles** (BLG-02).
2. You approve **each complete package**: post, metadata, images, social derivatives (BLG-06).

Everything else runs automatically: research, scoring, briefs, drafting, fact-checking, SEO validation, compliance,
scheduling, publishing, verification and monitoring. Topic scoring is deterministic and statistical; the LLM writes
and explains but doesn't decide rankings.

**[Rec] Volume:** start at **1 post a week** and go to 2 (the HLD cadence) once approval capacity and measured
quality allow.

**[Rec] Cost:** about **$5–8 a month** in model usage on Claude Sonnet 5.5 (Haiku 5.5 for light tasks). All core
data sources are free. No paid subscriptions are needed for initial production.

---

## 2. Existing implementation assessment

### 2.1 What exists (verified in code)

| Area | State |
|---|---|
| Website publishing API (`site/application/controllers/Api.php`) | Create/update draft, publish, unpublish, get, health. HMAC over timestamp+method+path+body, 300 s window, `hash_equals`; idempotent by `external_ref` with a per-ref lock; 46/46 local tests. **Local only** |
| HTML sanitiser (`Ca_html_sanitizer.php`) | Allow-list DOM sanitiser; dangerous tags removed with content; only http(s)/mailto/tel/relative URLs; `target=_blank` gets `rel=noopener noreferrer` |
| Image pull | SSRF-hardened: HTTPS only, public-IP check with pinned resolution, no redirects, 5 MB cap, real image types only |
| Blog SEO output (`Main.php`, `header.php`) | Per-post title/description, canonical, `og:type article`, BlogPosting + BreadcrumbList JSON-LD (escaped with `JSON_HEX_TAG`), slug URLs with 301 from old slugs, drafts return 404, signed preview links, sitemap lists published posts |
| CR-001 schema (approved, not yet applied live) | `blog_slug`, `blog_meta_title`, `blog_meta_description`, `canonical_url`, `og_image`, `author_name`, `reviewer_name`, `category_id`, `published_at`, `updated_at`, `external_ref`, `created_by` |
| Platform approvals | Versioned content, SHA-256 binding, edits return to pending, only `marketing_owner` decides, publish re-checks the approval inside its transaction, append-only audit |
| Platform jobs | Unique business keys, SKIP LOCKED, leases, backoff, dead letter, replay, alerts |
| Compliance guard | Prices (US and INR), banned claims (client list), on-hold/inactive courses, catalogue required |
| Knowledge base | 165 usable courses, 15 approved and 11 banned claims, brand (US only) |
| Baseline data | GA4 (property 535352480) captured; Search Console dead-lettered (wrong property) |

### 2.2 What is missing

There is no blog agent at all: no research, topic backlog, title gate, briefs, drafting, fact-checking or SEO
validator. Also missing:
- blog connector to the API;
- reschedule, regenerate and unpublish actions in the portal;
- publication verification;
- per-article performance tracking;
- refresh detection;
- author entities and pages;
- image pipeline;
- social derivatives;
- Bing Webmaster integration.

### 2.3 Where the documents and reality disagree

| Item | Documents say | Reality | Action |
|---|---|---|---|
| Market | HLD CON-01 and SEO-09: India first, IST, en-IN | Client decided **US only** (8 Dec) | Update the HLD/LLD addendum; scheduling and language become US |
| Route to live | Wave 2 "blog publishing automated" | Deploy only at the end (CLAUDE.md) | Decide on an early deploy of API + CR-001 (§16) |
| Scheduled publish | Publish at the scheduled time | Approval queued the job **immediately** | **Fixed** (§12) |
| Publish-time safety | Guard runs before approval | Rules could change between approval and publish | **Fixed** (§12) |
| FAQ markup | "No rich-result expectation since 7 May 2026" | Confirmed by Google's documentation [R] | No change |
| Course structured data | SEO-03 lists Course | 175 of 176 courses lack duration; facts missing [V] | Defer until facts are confirmed |
| Author/reviewer (BLG-04) | Named author and reviewer | Columns exist; no people, bios or author pages | Client input needed |

---

## 3. US market research findings

### 3.1 Demand evidence we can rely on

| Finding | Label |
|---|---|
| Information security analysts: **+21% employment 2025–35** (about 40,600 new jobs; 192,900 base in 2025), much faster than average | [R] BLS |
| ISC2 2025 Workforce Study: **skills shortages now outweigh headcount**. AI skills cited as critical by 41%, cloud security by 36%. ISC2 published no global gap figure this year | [R] |
| CyberAscent's own demand (GA4 top pages, 90 days): Power BI Embedded Analytics (71), Oracle Xstore (37), Cyber Security (28), Collibra (23), Tosca (23), PeopleSoft (22) | [V] |
| AI assistants already refer visitors: ChatGPT 39 sessions, as many as LinkedIn + Facebook referral combined | [V] |
| Bing sends nearly half as much organic traffic as Google, more than its usual share | [V] |

### 3.2 What this means

- **CyberAscent's catalogue is enterprise IT, not cyber-only.** Its strongest real demand sits in niche
  enterprise products (Xstore, Power BI Embedded, Collibra, Tosca, PeopleSoft, SAP, Workday, Salesforce), where
  competition is far lower than for generic cybersecurity careers. **[Rec]** Lead with those niches. Cover
  cybersecurity through the identity and security courses that are usable (SailPoint 172, Okta 131, Splunk 179,
  SecOps 177, SAP GRC Security 167). Note that **Cyber Security (26) is on HOLD** for its job-guarantee copy [V],
  so it cannot be promoted.
- **US searches tend to be career- and skills-led** ("is X worth it", "X vs Y", "how to become"), which suits
  practical guides and comparisons [A, to be confirmed with Search Console data once access exists].

### 3.3 Competitors

**[R] Generalist platforms and institutes:** Simplilearn, Edureka (acquired by SNVA Edutech, Oct 2025), Intellipaat,
Coursera, Udemy. **Specialist and authorised trainers:** SAP's own Learning, The Knowledge Academy, NobleProg,
ExitCertified.

I couldn't verify their content strategies from public sources in this pass. **[Rec]** Run a measured gap analysis
once Search Console works: sample the top results for our target queries and compare coverage and depth. Don't
copy formats blindly.

### 3.4 What I couldn't establish

- **Search volumes and keyword difficulty.** No free official source gives absolute volumes. The Google Trends
  API is invite-only alpha [R], and Keyword Planner returns ranges and needs an Ads account [R].
- **Market forecasts.** Not produced.

I have not estimated any of these.

---

## 4. Recommended architecture

```
Research collectors (scheduled jobs, read-only, allow-listed)
  GSC · GA4 · Bing WMT · BLS · O*NET · Stack Exchange · Wikimedia pageviews · official RSS (vendors, CISA, NIST)
        │  raw signals (untrusted data, stored with source + timestamp)
        ▼
Signal store (PostgreSQL)  ──►  Topic engine (deterministic scoring, dedupe, cannibalisation)
                                      │ ranked backlog + reasons
                                      ▼
                      GATE 1: weekly title batch approval (portal)
                                      │
                                      ▼
Brief builder ─► Drafting (model gateway) ─► Fact-check pass ─► SEO validator ─► Compliance guard ─► Quality scorer
                                      │ complete package (post, metadata, images, derivatives, sources, scores)
                                      ▼
                      GATE 2: package approval (approve · edit · reject · reschedule · regenerate)
                                      │ exact version + hash
                                      ▼
Scheduler (job at scheduled time) ─► publish-time re-check ─► Blog connector (HMAC API) ─► Verification
                                      │
                                      ▼
Monitoring (GSC/GA4/Bing per article) ─► Feedback into scoring · refresh tickets (approval required)
```

**[Rec] Design rules:**
- **The model never touches the web, the database or the publish path.** Collectors fetch; the model only
  receives quoted, labelled excerpts; outputs are structured; code decides.
- **Everything is a job.** Research, drafting and publishing reuse the existing queue: idempotent, retryable,
  audited.
- **One package, one approval** (BLG-06). Social derivatives are approved with the post.
- **The website stays untouched** apart from what is already built. No new website features are needed for
  Phase 2a. Author pages and an IndexNow key file are proposed later website changes that need approval.

---

## 5. Operational workflow and cadence

| When | What happens (automatic unless marked) |
|---|---|
| **Daily** | Pull RSS from official sources (vendors, CISA, NIST); flag time-sensitive items about catalogue technologies. Check scheduled jobs; publish due items; verify published URLs |
| **Weekly (Mon)** | Pull GSC (queries/pages), GA4, Bing WMT, Stack Exchange question counts, Wikimedia pageviews. Re-score the backlog. Propose **5–8 titles**, each with intent, audience, course, rationale, sources and score breakdown → **Gate 1 (human)** |
| **Weekly (Tue–Wed)** | Draft the approved titles → fact-check → SEO and compliance → package → **Gate 2 (human)** |
| **Per post, after publishing** | Verify: HTTP 200, canonical, JSON-LD parses, in the sitemap. URL Inspection after 3 days, then 10 days |
| **Monthly** | Cluster performance report; decaying articles become **refresh tickets** (approval required); calendar review; check spend against caps |
| **Quarterly** | Pillar review with the client (course priorities, seasonal plan) |

**Failure handling [Rec]:**
- **A data source is down:** the score uses what's available and marks the missing component; nothing is
  invented.
- **Publishing fails:** retries with backoff, then an alert, then the item goes to the dead letter (already
  built).
- **Verification fails:** an alert; the post stays published and an unpublish button is offered.

The human never does research, tagging, scheduling or publishing by hand.

---

## 6. Topic discovery and scoring

### 6.1 Candidate generation

Candidates come from four places:
1. GSC queries where we already show at positions 8–40 with few clicks (fastest wins).
2. Stack Exchange questions under catalogue tags (real practitioner problems).
3. Vendor release notes and official advisories (time-sensitive).
4. The client's own list (courses to push; counselling-call questions).

The LLM clusters candidates and proposes angles; it doesn't score them.

### 6.2 Score: 0–100, deterministic, explainable

| Component | Weight | Source | If no data |
|---|---|---|---|
| Business fit: maps to a REVIEW course, client priority | 25 | KB + client priorities | Not missing: required (score 0 means the topic is rejected) |
| Demand evidence: GSC impressions for the cluster; Stack Exchange question count and recency; Wikimedia pageview trend | 20 | GSC, SE, Wikimedia | Weight shared among the sources available; shown as "partial" |
| Intent value: commercial or comparison > informational > news | 15 | Rules on query/title patterns | — |
| Gap: we have no page for it; GSC shows us outside the top 10 | 15 | GSC + site inventory | Inventory only |
| Momentum: growth over 4–12 weeks, persistence over at least 3 weeks, at least 2 independent sources | 10 | Signal store | 0 (not penalised) |
| Evidence availability: at least 3 credible sources fetched | 10 | Collectors | Topic held until available |
| Cluster and linking fit: strengthens a pillar; has internal link targets | 5 | Cluster map | — |
| **Penalties:** cannibalisation (title/keyword overlap with existing posts or GSC page-query pairs), recency of a similar post, hype only (one source or under 3 weeks) | −0 to −40 | Similarity + history | — |

**Hype vs. a real opportunity [Rec]:** a topic is "emerging" only when growth persists across at least 3 weekly
snapshots, appears in at least 2 independent sources, and maps to a catalogue course. A single spike from one source
is labelled "watch", never "write".

**No repetition [Rec]:** each candidate is checked against every published and queued title and primary keyword:
- normalised token overlap (Jaccard);
- shared GSC landing pages;
- a 90-day cool-down per cluster angle.

Overlapping candidates become **update this article** proposals instead of new posts.

**Why no machine learning yet:** under 20 posts and about 1,600 sessions a quarter is far too little data to train
anything. Rules and simple statistics are more reliable and explainable. Revisit at 100+ posts [Rec].

---

## 7. Content generation and SEO strategy

### 7.1 Pillars [Rec] (from catalogue and demand)

1. **Enterprise applications:** SAP, Oracle Xstore/Apps, PeopleSoft, Workday, Salesforce, ServiceNow.
2. **Test automation and QA:** Tosca, Selenium, ACCELQ, API testing, SDET.
3. **Data, BI and governance:** Power BI (incl. Embedded), Tableau, Collibra, Informatica.
4. **Cloud, identity and security operations:** AWS/Azure/GCP, SailPoint, Okta, Splunk, SecOps, SAP GRC.
5. **US career moves:** role guides, skills maps, comparisons (O*NET/BLS-backed).

Each pillar gets one evergreen hub guide plus 6–10 cluster posts.

### 7.2 Formats

- **Answer-first guides** (BLG-04).
- **X vs Y comparisons** with tables built from official vendor docs.
- **"How to become" role guides** with O*NET skills (attributed).
- **Release explainers** (time-sensitive, short).
- **Troubleshooting walkthroughs** from Stack Exchange patterns.
- **Updated "state of skills" round-ups** from BLS/ISC2 data.

### 7.3 Generation pipeline

1. **Brief.** Intent, reader, angle, outline (H2/H3), required sources, internal links (course page + 2–3 related
   posts), CTA type, length target set from the competing pages and intent, not a fixed word count.
2. **Draft.** Grounded only in the brief, the fetched excerpts and the KB. Every factual sentence carries a source
   ID. US English. Brand voice from `kb_brand`.
3. **Fact-check pass** (separate model call). Extract claims; each must map to a source excerpt or a KB fact.
   Unsupported claims are removed or flagged for the reviewer. Statistics must have date + publisher.
4. **Quality checks** (deterministic):
   - heading hierarchy;
   - readability band;
   - filler-phrase list ("in today's fast-paced world" …);
   - keyword density cap;
   - similarity to fetched sources below a threshold (no rewriting competitors);
   - no claim the KB marks as missing (duration, batch dates, audience).
5. **SEO validator:**
   - title ≤ 60 characters (API hard limit 70);
   - meta description 120–155 (API limit 160);
   - slug pattern;
   - canonical = self;
   - OG title/description/image;
   - alt text on every image;
   - one H1 only (the post title);
   - internal links resolve (HTTP 200);
   - external links HTTPS, live, not shorteners.
6. **Compliance guard** (existing): prices, banned claims, HOLD/INACTIVE courses.
7. **Package:** post, metadata, JSON-LD preview, images, LinkedIn derivative, sources, scores, schedule.

**Differentiation (what competitors can't copy) [Rec]:**
- 15-minute **trainer interviews** turned into quotes and real project scenarios;
- **anonymised counselling-call questions** as FAQ sources;
- **comparison tables from primary vendor documentation**;
- **US role data** (O*NET/BLS) mapped to each course's syllabus excerpt.

All four need client input (§16).

### 7.4 Technical SEO: what matters, what's presentation, what's outdated

| Element | Category | State |
|---|---|---|
| Crawlable HTML, internal links, sitemap, canonical, robots index, unique title | **Discoverability** | Built (needs live deploy) |
| Meta description, OG/Twitter tags, featured image | Presentation (snippet/share) | Built; OG image via API |
| BlogPosting + BreadcrumbList JSON-LD, author, `datePublished`/`dateModified` with timezone matching visible dates | Understanding / presentation | Built; **dates and author fill only after CR-001**; author URL needs author pages (new) |
| FAQPage markup | No Google rich result since 7 May 2026 [R] | Emit only when a visible FAQ exists; claim no benefit |
| Course structured data | Rich-result eligible only with complete facts | Deferred (facts missing) |
| Meta keywords tag | **Outdated: Google ignores it** | Not generated |
| IndexNow | Bing, Yandex and others only (ADR-14) | Later: needs a key file on the website (website change) |
| llms.txt | Google says it doesn't use it [R]; no established benefit elsewhere | **Not recommended** |
| Mobile rendering, image width/height (layout shift), compression | Page experience | Images resized and compressed in our pipeline; site template unchanged |

**[Rec]** No promises of rankings or AI citations (SEO-12). Structured data always matches visible content.

### 7.5 GEO / AEO

**[R]** Google says AI Overviews and AI Mode need **no special optimisation**: indexable, snippet-eligible, helpful
pages are enough. AI-feature traffic is counted in Search Console.

**[Rec]** Write answer-first sections and clear definitions; cite primary sources; keep entities consistent
(CyberAscent, course names, trainers).

**[Rec]** Measure, don't guess:
- Bing Webmaster **AI Performance** report (citations in Copilot, preview) [R];
- GA4 referrals from chatgpt.com, perplexity and copilot (already 39 sessions).

The HLD's weekly "GEO question panel" querying assistants is **experimental**: consumer assistant answers aren't
reproducible through APIs and vary by user. Keep it optional (§13).

---

## 8. Sample 30-day editorial calendar (Jan 2027)

Built from verified demand (§3.1), REVIEW courses only, at 2 posts a week to show full capacity. Publish
**Tue/Thu at 07:00 ET** (04:00 PT), so the post is live before the US workday. The social derivative goes out at
**10:00 ET**.

Publishing hour matters little for search; it matters for social distribution [A]. Adjust after 8 weeks using GA4
hour-of-day data for US sessions.

| # | Date | Title (working) | Pillar · course | Intent | Why now / evidence |
|---|---|---|---|---|---|
| 1 | Tue 5 Jan | Oracle Xstore POS: what retail IT support teams actually do | 1 · Xstore 154 | Info → commercial | #2 course page by sessions [V] |
| 2 | Thu 7 Jan | Power BI Embedded vs Power BI Pro: which one does your app need? | 3 · 170 / 150 | Comparison | #1 course page [V] |
| 3 | Tue 12 Jan | Identity governance explained: where SailPoint fits in US security teams | 4 · SailPoint 172 | Info | BLS +21% security analysts; ISC2 skills focus [R] |
| 4 | Thu 14 Jan | Tosca vs Selenium: choosing a test automation path in 2027 | 2 · 152 / 32 | Comparison | Tosca page demand [V] |
| 5 | Tue 19 Jan | What a data governance analyst does with Collibra | 3 · Collibra 191 | Role guide | Collibra page demand [V] |
| 6 | Thu 21 Jan | PeopleSoft skills in 2027: where they're still needed | 1 · PeopleSoft 8 | Info | PeopleSoft page demand [V] |
| 7 | Tue 26 Jan | Okta SSO for administrators: a practical first-week checklist | 4 · Okta 131 | How-to | Identity skills theme [R] |
| 8 | Thu 28 Jan | Your 2027 IT skills plan: mapping US role data to training choices | 5 · multiple | Career | New-year planning season [A]; BLS/O*NET data |

**This is a sample.** The live calendar is regenerated weekly from scores once Search Console data exists.

---

## 9. Sample article (complete package)

See **Appendix A**. It was run through the existing compliance guard against today's knowledge base (§12.3).

---

## 10. APIs and integrations

| Service | Purpose | Need | Free tier / price | Our use / month | Cost | Credentials | Complexity | If unavailable |
|---|---|---|---|---|---|---|---|---|
| Google Search Console API | Queries, pages, URL Inspection | **Mandatory** | Free; URL Inspection 2,000/day/site [R] | ~1k calls | $0 | Service account (have): **needs main property** | Low (built) | Topic scoring and measurement weakened badly |
| GA4 Data API | Engagement, referrals, conversions | **Mandatory** | Free quotas | ~500 calls | $0 | Have (Viewer) | Low (built) | No engagement feedback |
| Website publishing API | Publish/unpublish | **Mandatory** | Ours | ~10 calls | $0 | HMAC key (server file) | Low (built) | Manual export fallback (HLD) |
| Claude API (Sonnet 5.5 / Haiku 5.5) | Drafting, fact-check, summaries | **Mandatory** for quality | $2/$10 and $0.10/$0.50 per M tokens [R] | ~0.6M in / 0.2M out | **$5–8** | API key (secrets) | Low (gateway exists) | Fall back to local Ollama (lower quality) |
| Bing Webmaster Tools | Bing data, AI citations, keyword stats | High value | Free [R]; API terms to confirm | weekly | $0 | Verified site + API key | Medium | Lose Bing/Copilot view |
| BLS Public Data API v2 | Occupation trends | Optional | Free; 500 queries/day registered [R] | <50 | $0 | Free key | Low | Use published tables |
| O*NET Web Services | Skills per role | Optional | Free; org registration, attribution, no modification of data [R] | <200 | $0 | Org account | Low | Manual citation |
| Stack Exchange API | Practitioner questions | High value | Free key, 10k/day [R] | ~500 | $0 | App key | Low | Fewer pain-point signals |
| Wikimedia pageviews | Interest trend proxy | Optional | Free; throttled; set User-Agent [R] | ~300 | $0 | None | Low | Momentum from fewer sources |
| Official RSS (vendors, CISA, NIST) | Timely developments | High value | Free | daily | $0 | None | Low | Miss time-sensitive angles |
| Google Trends API | Search interest | Optional | **Alpha, invite-only** [R] | — | $0 | Apply | Medium | Skip; no scraping |
| DataForSEO | Keyword volumes | Optional (Phase 4) | ~$0.06/task (≤1,000 keywords); $50 minimum top-up [R] | ~20 tasks | ~$1–2 (+$50 prepaid) | Login/password | Medium | GSC-only demand |
| Google Ads Keyword Planner | Volume ranges | Not recommended now | Free with an Ads account; ranges only; dev token approval [R] | — | — | Ads account | High | — |
| Reddit API | Community questions | **Not recommended** | Commercial use needs a contract [R] | — | — | — | — | — |
| Unsplash API | Stock photos | Not recommended for our flow | Free, but requires hotlinking and attribution [R]; conflicts with our server-side image storage | — | — | — | — | — |
| Image pipeline (Pillow/SVG) | Branded featured images, diagrams, tables | **Recommended** | Free (new dependency: approval) | ~12 images | $0 | — | Low | Text-only posts |
| LinkedIn Community Management API | Post derivatives | Wave 4 (DEP-04) | Free; vetting required | — | $0 | Page admin | High | Assisted posting (copy ready) |
| Email service (newsletter) | Monthly digest | Optional | Client's ESP unknown (IF-09) | — | — | — | — | Skip |

---

## 11. Estimated monthly operating cost

These are model costs at 8–12 posts a month: about 3 passes × (15k in + 4k out) per post, plus weekly research
summaries. Adaptive thinking tokens are billed as output, so I add a ×1.5 buffer. Hosting isn't included
(decision D1 is still open).

| Scenario | What | Monthly |
|---|---|---|
| **1. Minimum** | Local Ollama (qwen2.5) for drafting, free APIs, programmatic images. Needs a machine running; lower writing quality, so more reviewer edits | **$0** |
| **2. Recommended** | Sonnet 5.5 for drafting and fact-check, Haiku 5.5 for classification and summaries, free APIs, programmatic images. Batch API (50%) for non-urgent passes | **≈ $3–8** |
| **3. Advanced** | Option 2, plus Opus 5.5 for flagship hub guides (≈2× Sonnet), DataForSEO volumes, an optional AI image for hero posts, a newsletter ESP (client's) | **≈ $10–25** + $50 DataForSEO prepaid |

Spend caps already exist per module (alert, then hard stop). **[Rec]** Set `blog` to the equivalent of $15 a month
at launch.

---

## 12. Security audit

### 12.1 Confirmed defects found and fixed (local, retested; not committed)

| Severity | Finding | Fix | Evidence |
|---|---|---|---|
| **Medium** | **Approved content would publish immediately.** `approve()` queued the publish job without `run_after`, ignoring `scheduled_for` | The publish job now waits for the scheduled time (immediate when unscheduled or past) | 2 tests: not claimable before the time; due immediately when unscheduled |
| **Medium** | **No compliance re-check at publish time.** A course put on HOLD, or a new banned claim, after approval would still publish | The publish handler re-runs the guard on the exact approved text against today's KB; on failure it refuses, audits and raises an alert | 2 tests: refused + alert + audit row; clean content proceeds |

**Result:** 146 tests pass; lint at the 82 findings that were already there. Recorded in CLAUDE.md.

### 12.2 Verified secure (no change needed)

- **Website:**
  - HMAC with method+path signed and constant-time compare;
  - idempotency lock;
  - allow-list sanitiser (no `javascript:` or `data:`, entity-decoding defeated);
  - SSRF-hardened image pull;
  - JSON-LD escaped against `</script>` break-out;
  - image filename validated against traversal;
  - canonical restricted to the live host.
- **Platform:**
  - templates autoescape all content (the only `Markup` is the escaped chart JSON);
  - CSRF on forms;
  - CSP;
  - append-only audit;
  - approval hash binding;
  - pip-audit: no known vulnerabilities (8 Dec).

### 12.3 Risks for the proposed agent and the controls that must ship with it [Rec]

| Risk | Control |
|---|---|
| Prompt injection via fetched pages | Collectors fetch only allow-listed domains. Strip markup to text; wrap as quoted data; the model has **no tools, no URLs, no publish rights**. Structured outputs validated in code. Every output still goes through guard + human |
| SSRF in research fetching | Reuse the API's pattern: HTTPS only, public-IP check, pinned DNS, no redirects off the allow-list, size and time caps |
| XSS from generated HTML | The model writes **Markdown**. The platform renders it with an allow-list sanitiser (needs approved libraries, e.g. `markdown-it-py` + `nh3`); the website sanitises again (defence in depth). Preview shows sanitised HTML only |
| Unsafe or rotten links | Link checker: HTTPS, live, no shorteners or IP hosts, domain blocklist. Re-checked at publish |
| Unauthorised publishing / approval bypass | Unchanged: only the job publishes, after the hash re-check and the new compliance re-check; agent identities can't approve (role matrix) |
| Content tampering after approval | Version freeze trigger + hash binding (built) |
| Duplicate publishing, races | Unique business keys + `external_ref` idempotency + per-ref lock (built) |
| Credentials | HMAC key and API keys in `secrets/` and env only; separate keys per environment; publishing key can't delete |
| Runaway consumption | Spend caps per module (built); rate limits per collector; max fetches per run |
| Copyright | No verbatim copying beyond short attributed quotes; similarity check against sources; images only programmatic, owned or licensed |
| Business data leakage | `review_notes` and internal KB fields never enter prompts (enforced in the brief builder; tested) |
| Privacy | Collectors gather no personal data; counselling-call questions anonymised by the client before ingestion |
| US advertising rules | Banned-claims guard; no testimonials without documented consent; salary and outcome figures only from official sources (see §16 decision on salary figures) |

### 12.4 Open items (not fixed; outside this task or needing a decision)

- TOTP secrets stored unencrypted. Before production; needs a key-management decision. Already listed.
- Admin-supplied banned-claim regexes could be slow. Low; admin + 2FA only.
- HOLD detection matches full names only. The agent must pick courses from REVIEW records, not free text (design
  rule above).

---

## 13. Capability matrix: existing vs proposed

**Status key:**
- **FV** fully implemented and verified;
- **IV** implemented, not verified live;
- **P** partial;
- **M** missing;
- **Mod** needs modification;
- **Ext** external integration;
- **Cl** client input or approval.

**Priority key:**
- **E** essential;
- **H** high value;
- **O** optional;
- **X** experimental;
- **N** not recommended.

| Capability | Status | Priority | Affected modules / changes |
|---|---|---|---|
| Approval binding, audit, roles | FV | E | — |
| Scheduled publish at the approved time | FV (fixed today) | E | `approvals.py` |
| Publish-time compliance re-check | FV (fixed today) | E | `jobs/handlers.py` |
| Publishing API, sanitiser, SEO output | IV (local) | E | Live deploy (Cl) |
| CR-001 fields (slug, meta, author, dates) | IV (local) | E | Live deploy (Cl) |
| Blog connector (platform → API) | M | E | New `app/connectors/website.py` |
| Signal collectors (GSC, GA4, SE, BLS, RSS, Wikimedia) | P (GSC/GA4 baseline only) | E/H | New `app/research/*`, tables `signals`, `topics` |
| Topic scoring + dedupe + cannibalisation | M | E | New `app/agents/blog/topics.py` |
| Title batch approval (Gate 1) | M | E | Portal page + `topic_proposals` table |
| Brief, draft, fact-check passes | M | E | `app/agents/blog/*`, gateway |
| SEO validator + link checker | M | E | `app/seo/validate.py` |
| Markdown → sanitised HTML | M | E | **New dependencies (approval)** |
| Reschedule, regenerate, unpublish in portal | M / Mod | E | `approvals.py`, `main.py` |
| Publication verification | M | E | Job `blog.verify` |
| Per-article performance + decay → refresh tickets | M | H | `analytics.py`, new job |
| Programmatic featured images | M | H | **Pillow (approval)** |
| Social derivative in the same package | M | H | Package model |
| Author entities and pages | M | H | Website change (Cl) + content (Cl) |
| Bing Webmaster integration (incl. AI citations) | M / Ext | H | Collector; site verification (Cl) |
| Tracking events (blog_read, intent_click) for attribution | M | H | Wave 3 snippet (approved) |
| IndexNow (Bing) | M | O | Website key file (Cl) |
| Newsletter digest | M | O | ESP (Cl) |
| Paid keyword volumes (DataForSEO) | M / Ext | O | Collector |
| Google Trends API | Ext | O | Apply for alpha |
| GEO question panel across assistants | M | X | Gateway web-search calls |
| llms.txt, meta keywords, Reddit scraping, Unsplash via server copies | — | N | — |
| Course structured data | Cl | O | After course facts are confirmed |

---

## 14. Implementation phases and acceptance criteria

**Phase 2a: core agent, by 13 Dec** (local and staging; live depends on §16 decision 1)

Scope:
- connector;
- GSC/GA4/Stack Exchange/RSS/BLS collectors;
- scoring;
- Gate 1 page;
- brief, draft, fact-check, SEO validation, guard;
- package view;
- scheduled publish;
- verification;
- unpublish button;
- Markdown sanitiser.

Acceptance criteria:
- A full cycle runs end to end against the local test bench: topic → title approval → package → approval →
  publish at the scheduled time → verified URL → unpublish.
- No package reaches Gate 2 with a guard failure, a broken link or an unsupported statistic.
- An edit after approval forces re-approval; nothing publishes unapproved (tests).
- Every external fetch is allow-listed and SSRF-guarded (tests), and a prompt-injection fixture in a source can't
  change outputs beyond the text (test).
- The review time per package is measured.

**Phase 2b: Dec–Jan.** Programmatic images; LinkedIn derivative (assisted); refresh detection; Bing WMT;
Wikimedia momentum; author entities (after client input).

Acceptance criteria: images have alt text and dimensions and are under 200 KB; refresh tickets cite the measured
decline.

**Phase 3: with Wave 3.** Tracking snippet events; article → course click → enquiry attribution; scoring feedback;
AI-citation tracking.

Acceptance criteria: per-article funnel visible in the dashboard; the score weights get a documented review after
8 weeks of data.

**Phase 4: optional.** DataForSEO, Trends API, newsletter, GEO panel (experimental).

### KPIs (measured from the existing dashboard)

| Type | KPI | Target |
|---|---|---|
| Operational | Package approval rate | ≥70% without major edits |
| Operational | First-pass guard pass | ≥90% |
| Operational | Verified publishes | 100% |
| Operational | Policy breaches published | Zero |
| Search | Indexed within 14 days | ≥90% |
| Search | Impressions, clicks, CTR for target clusters | Up vs the prior 28 days |
| Search | Bing AI citations | Trend up |
| Business (after Wave 3) | Blog → course-page click-through; enquiries after a blog visit; engaged blog sessions | Baseline first |

Business targets are set **after 8 weeks of baseline**. I won't invent growth forecasts.

---

## 15. Critical assessment

**What have we overlooked?**
- The route to live (deploy timing).
- **Search Console for the main property:** everything depends on it.
- **Expert input:** without it, content is commodity.
- **Salary and outcome figures:** the guard currently blocks any `$` amount, including official BLS wages. Decide
  whether attributed official statistics may be shown (§16).

**What's missing in the implementation?** The whole agent layer (§13); two scheduling and safety defects (fixed).

**What would stop real business results?**
- No Search Console data.
- No credibility signals (named experts).
- Too much volume too soon (scaled-content risk).
- No attribution until the Wave 3 tracking events.

**What's unnecessary?**
- llms.txt.
- Meta keywords.
- Paid keyword tools at this stage.
- A daily posting cadence.
- Reddit automation.
- ML-based scoring before there's data.

**What would an experienced team do differently?**
- Start from existing demand: refresh and upgrade the posts and course pages that already get impressions before
  writing net-new.
- Build hub pages per pillar.
- Interview subject experts monthly.
- Measure per cluster, not per post.
- **[Rec] Add a "refresh first" lane:** a share of each month's capacity upgrades existing posts.

**Now vs later:** §14.

**How will we know it works?** The KPIs in §14, reviewed monthly, plus a stop rule: if a pillar shows no
impressions growth after 12 weeks and 6+ posts, pause it and re-plan.

---

## 16. Decisions and inputs needed

**From you:**
1. **Route to live:** request the client's written approval for an **early deploy** of the publishing API +
   CR-001 (with backup and staging test), or keep Wave 2 on the test bench until the final deploy.
2. **Approve hosted model use** (Claude Sonnet 5.5 + Haiku 5.5, about $5–8 a month), or local-only for now.
3. **Approve new dependencies:** `markdown-it-py` + `nh3` (Markdown + sanitising), `Pillow` (images),
   `feedparser` (RSS) [A: names pending your approval].
4. **Cadence:** start at 1 a week (recommended) or 2 a week.
5. **Salary/outcome statistics:** allow `$` figures **only** inside an attributed official statistic (BLS/O*NET)
   with a source link, or keep them blocked.

**From the client:**
6. **Search Console:** add the service account to `sc-domain:cyberascent.com` (or the www property).
7. **Bing Webmaster Tools:** verify the site (it imports from Search Console) and share API access.
8. **Named authors and reviewers:** 2–4 trainers with consent, short bios and credentials that can be verified.
9. **Expert input:** a monthly 15-minute trainer interview slot; anonymised counselling-call questions.
10. **Course priorities:** the top 10–20 courses to push; duration and audience for those.
11. **Imunify360 whitelist** for the platform's IP (already on the deploy checklist).
12. **Registrations:** a free API key for Stack Exchange and BLS; O*NET organisation registration (in the client's
    or Infihive's name; decide which).

---

## 17. References

- Google, *Using generative AI content*: <https://developers.google.com/search/docs/fundamentals/using-gen-ai-content>
- Google, *AI features and your website*: <https://developers.google.com/search/docs/appearance/ai-features>
- Google blog, *New opportunities, control and insights for website owners* (June 2026): <https://blog.google/products-and-platforms/products/search/new-opportunities-control-and-insights-for-website-owners/>
- Google, *Article structured data*: <https://developers.google.com/search/docs/data-types/article>
- FAQ rich results ended 7 May 2026 (coverage): <https://www.seroundtable.com/google-drops-faq-rich-results-41298.html>, <https://searchengineland.com/google-to-no-longer-support-faq-rich-results-476957>
- Google on llms.txt (coverage): <https://searchengineland.com/google-says-llms-txt-files-wont-harm-or-help-your-search-rankings-480264>
- Google Trends API (alpha): <https://developers.google.com/search/apis/trends>, <https://developers.google.com/search/blog/2025/07/trends-api>
- Search Console API limits: <https://developers.google.com/webmaster-tools/limits>
- Bing AI Performance report: <https://blogs.bing.com/webmaster/February-2026/Introducing-AI-Performance-in-Bing-Webmaster-Tools-Public-Preview>, <https://blogs.bing.com/search/June-2026/New-AI-Visibility-Insights-in-Bing-Webmaster-Tools-Intents-Topics-Citation-Share-Compare>
- BLS, Information Security Analysts: <https://www.bls.gov/ooh/computer-and-information-technology/information-security-analysts.htm>
- BLS API limits: <https://www.bls.gov/developers/api_faqs.htm>
- ISC2 2025 Cybersecurity Workforce Study: <https://www.isc2.org/insights/2025/12/2025-isc2-cybersecurity-workforce-study>
- O*NET Web Services terms: <https://services.onetcenter.org/terms>
- USAJOBS API: <https://developer.usajobs.gov/>
- Wikimedia Analytics API access policy: <https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html>
- Stack Exchange API limits (third-party summary; confirm on stackapps.com): <https://apis.io/rate-limits/stackexchange/stackexchange-rate-limits/>
- Reddit API commercial terms (coverage): <https://techcrunch.com/2024/05/09/reddit-locks-down-its-public-data-in-new-content-policy-says-use-now-requires-a-contract>
- Unsplash API guidelines: <https://help.unsplash.com/api-guidelines/unsplash-api-guidelines>
- Google Ads API access levels: <https://developers.google.com/google-ads/api/docs/access-levels>
- DataForSEO Keyword Planner pricing: <https://dataforseo.com/keyword-planner-api>
- Competitor landscape (aggregators): <https://www.cbinsights.com/company/simplilearn-solutions/alternatives-competitors>, <https://cw.semrush.com/website/intellipaat.com/competitors>
- Claude model pricing: Anthropic API reference (Claude Haiku 5.5 $0.10/$0.50, Sonnet 5.5 $2/$10, Opus 5.5 $4/$20 per million tokens; batch −50%; cached input reads at about 0.1×)

---

## Appendix A: sample article package (draft for review; not published)

| Field | Value |
|---|---|
| Working title / H1 | Identity Governance Explained: Where SailPoint Fits in US Security Teams |
| SEO title (51 characters) | Identity Governance Explained: Where SailPoint Fits |
| Meta description (154 characters) | What identity governance is, why US security teams are investing in identity skills, and how SailPoint IdentityIQ handles access reviews and provisioning. |
| Slug | identity-governance-sailpoint-us-security-teams |
| Canonical | https://www.cyberascent.com/blog-details/identity-governance-sailpoint-us-security-teams |
| Primary / secondary keywords (planning only) | identity governance; sailpoint identityiq, access certification, role-based access control |
| Intent · audience | Informational → consideration · IT and security professionals in the US exploring identity roles |
| Course link | SailPoint (172), REVIEW status |
| Author / reviewer | *[client to name: trainer]* / *[client to name: reviewer]* |
| Schedule | Tue 12 Jan 2027, 07:00 ET · LinkedIn derivative 10:00 ET |
| Structured data | BlogPosting (headline, author, publisher CyberAscent, datePublished, dateModified, image) + BreadcrumbList; no FAQPage rich-result claim |
| Featured image | Programmatic diagram "Joiner → Mover → Leaver" in brand navy/red; alt: "Diagram of the identity lifecycle: joiner, mover, leaver, with access reviews at each stage" |

### Body

**Identity governance is how an organization makes sure the right people have the right access, and can prove
it.** It covers who gets an account, what that account can reach, how access changes when someone changes jobs,
and how access is removed when they leave.

#### Why identity skills matter to US security teams now

The US Bureau of Labor Statistics projects employment of information security analysts to grow 21 percent from
2025 to 2035, much faster than the average for all occupations.¹ At the same time, the 2025 ISC2 Cybersecurity
Workforce Study found that skills shortages now matter more to organizations than headcount alone, with AI and
cloud security among the most-cited critical skills.² Identity sits underneath both: every cloud service and every
AI tool still has to answer "who is allowed to do this?"

#### The three jobs identity governance does

1. **Provisioning and deprovisioning.** Accounts are created when someone joins and removed when they leave, from
   one place rather than system by system.
2. **Access certification.** Managers review, on a schedule, whether their team's access is still needed, and the
   review leaves an audit trail.
3. **Role-based access control (RBAC).** Access is granted through roles that match job functions, so a change of
   job changes access in one step.

#### Where SailPoint IdentityIQ fits

SailPoint IdentityIQ is an identity governance and administration (IGA) platform. In practice, teams use it to
connect identity sources such as Active Directory, LDAP directories and databases. It also automates provisioning
workflows, runs access certification campaigns and manages roles, often alongside an IT service platform such as
ServiceNow for requests and approvals.

| Task | Without IGA | With an IGA platform |
|---|---|---|
| New hire access | Tickets to each system owner | One request, provisioned by workflow |
| Quarterly access review | Spreadsheets sent by email | Certification campaign with an audit trail |
| Job change | Old access often kept | Role change updates access |
| Leaver | Accounts can be missed | Deprovisioned from one place |

#### What to learn first

Start with the identity lifecycle (joiner, mover, leaver), directory basics (Active Directory and LDAP) and
RBAC concepts. Then move to building workflows, connecting applications and running certification campaigns in
a platform such as IdentityIQ.

#### How CyberAscent can help

CyberAscent's **SailPoint** course is live, instructor-led and online. It covers IdentityIQ development, identity
governance and administration, workflow customization, provisioning automation, Active Directory, LDAP and
database integration, access certification, RBAC and ServiceNow integration. You earn a CyberAscent course
completion certificate. **Book a free demo class** (where offered) to see the course before you decide, or talk
to an advisor about batch timings.

#### Questions people ask

**Is identity governance the same as single sign-on?** No. Single sign-on controls how people log in; identity
governance controls what they can access and proves that access is appropriate.

**Do I need a security background to start?** Directory and IT administration experience helps. Many people come
to identity work from system administration, help desk or QA roles.

#### Sources
1. U.S. Bureau of Labor Statistics, *Occupational Outlook Handbook: Information Security Analysts*,
   https://www.bls.gov/ooh/computer-and-information-technology/information-security-analysts.htm (accessed
   8 Dec 2026).
2. ISC2, *2025 ISC2 Cybersecurity Workforce Study*,
   https://www.isc2.org/insights/2025/12/2025-isc2-cybersecurity-workforce-study (accessed 8 Dec 2026).

### LinkedIn derivative (approved with the package)
> Identity governance answers one question every security team gets asked: who has access to what, and should
> they? Our new guide explains provisioning, access reviews and RBAC, and where SailPoint IdentityIQ fits. [link]

### Validation results (run on 8 Dec 2026 against the live knowledge base)
| Check | Result |
|---|---|
| No prices or payment terms | PASS |
| No banned claims (11 client rules) | PASS |
| Course catalogue available | PASS |
| Only courses cleared for marketing (SailPoint 172 is REVIEW) | PASS |
| SEO title ≤ 60 / meta description ≤ 160 | 51 / 154 characters |
| Facts used | 2 statistics, both with publisher, URL and access date; course facts only from the KB (no duration, audience or batch claims) |
| Length | ≈570 words: an informational explainer; length set by intent, not a target |
