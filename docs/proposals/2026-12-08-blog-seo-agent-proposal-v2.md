# Blog and SEO Agent: revised proposal (v2)

**Status:** for approval, 8 December 2026. It replaces v1 (`2026-12-08-blog-seo-agent-proposal.md`), which is kept
for history.

**What has been done:**
- Security and reliability fixes to existing code (§19), retested locally.
- Read-only checks against Search Console and GA4.
- A benchmark of the local models already installed.

**What has not been done:** no new feature, purchase, model download, publishing, commit or push.

**Scope:** website blog publishing only. Social and messaging channels are out of scope (v1 put a LinkedIn
version in the package; it is removed).

**Labels:**
- **[V]** verified today in our code, data or with a test;
- **[R]** external research, with a source in §25;
- **[A]** assumption;
- **[Rec]** recommendation.

---

## 1. Executive summary

1. **Search Console is still blocked at the API, but the fix is one setting.**
   - Our service account can read only `ai-ba.cyberascent.com`. Every form of the main property returns HTTP 403
     [V].
   - The API works at the "Restricted" level: search data and URL Inspection both succeeded on the subdomain [V].
   - An **owner** of the main property adds one user (§4). No code change is needed: the existing job already
     looks for the main property first.
   - Your own access confirms the property exists. It does not give the platform API access.
2. **The agent can run without the client supplying content.** It builds original articles from:
   - official vendor documentation;
   - government skills and employment data;
   - practitioner questions;
   - the verified course catalogue.

   It discloses honestly how the content was produced (§6). Trainer interviews and learner questions become
   optional extras. The only things the client must provide are permissions and production approval (§20).
3. **Model cost is small.** Recomputed with verified prices (token volumes are estimates), the recommended hybrid costs **about
   $0.11 per approved article, about $1–1.50 a month at 8–12 articles** (v1 said $5–8; §16). At that level,
   reviewer time costs far more than tokens. So the design spends its effort on first-time quality, which cuts
   editing, rather than on squeezing tokens further.
4. **Local models, measured (§15):**
   - None of the three installed models writes publishable drafts on the first pass. qwen2.5 invents product
     features, llama3.1 is faithful but thin, phi3 fabricates.
   - qwen2.5 is good at classification (12 of 12) and claim checking: it caught every planted error and all 7
     claims it had invented in its own drafts.
   - **[Rec]** Develop entirely on local qwen2.5.
   - For production drafting, test the cheapest hosted writer (Claude Haiku 5.5 first, Sonnet 5.5 as fallback)
     against the same benchmark. Hosted runs need your approval (§23).
   - In parallel, measure whether a free local write → check → repair loop reaches the bar.
5. **Six more defects fixed and retested** (§19):
   - on-hold course links slipped past the guard;
   - hyphenated course names slipped past it too;
   - unsafe regular expressions were accepted;
   - Ollama silently truncated long prompts;
   - no spend cap was enforced;
   - invalid stored patterns quietly weakened the check.

   166 tests pass.
6. **Two website facts change the plan** [V]:
   - The publishing API can update only posts it created, so the 16 legacy posts can't be refreshed through it
     without a small website change (§12).
   - The page markup already supports an honest organisational author: with no author name it emits
     `Organization`.
7. **The realistic timeline:** a working vertical slice on the test bench by 13 Dec (topic → title approval →
   package → approval → scheduled publish → verification → unpublish). The full Phase 2a by about 22 Dec (§21).

**[Rec]** Approve Phase 2a, the four libraries, a capped hosted benchmark (≤ $3) and the TOTP encryption plan.
Ask the property owner for the Search Console grant.

---

## 2. Gap-closure matrix (gaps from v1, plus those found today)

**Phase 2A update (8 Dec, after your approval; local only, not committed).** Status of every row below as of the
end of Phase 2A. Evidence is in `docs/phase-2a-completion-report.md`.

| # | Gap | Phase 2A status |
|---|---|---|
| 1 | Search Console main property | **Closed and verified**: domain property, Restricted; www pages only (§4) |
| 2 | No credibility inputs | **Closed (design built)**: organisational author, primary-source evidence packs, disclosure line |
| 3 | No route to live | **Blocked by approval** (unchanged, by design) |
| 4 | No search-volume data | **Partially resolved**: Search Console US queries live; Bing keyword stats built and tested on simulated data, needs a free key |
| 5 | Competitor research | **Closed**: 4 competitor sitemaps collected weekly (robots.txt honoured); gap component in scoring |
| 6, 7 | Immediate publish; no re-check | Closed earlier |
| 8 | Unencrypted TOTP secrets | **Closed and verified**: AES-256-GCM, migration, rotation, recovery tested |
| 9 | Unsafe regex | Closed earlier |
| 10 | Generic course names over-blocked | **Closed and verified**: `generic_name` flag; passing mentions allowed, promotion and links still blocked |
| 11 | Prompt injection, SSRF, XSS, unsafe links | **Closed and verified**: fetcher, renderer, link checks, injection fixture (tests) |
| 12 | Image pipeline | **Closed**: featured image + 3 diagram templates, brand colours and logo |
| 13 | India-first design | **Closed**: US Eastern slots, federal holidays, DST |
| 14 | Cost estimate | Closed earlier; gateway now meters in USD per task |
| 15, 16 | Truncation; no cap | Closed earlier; now also per-article ceiling and budget pause |
| 17 | Legacy posts can't be updated | **Blocked by website-change approval** (unchanged) |
| 18 | Bot-inflated US traffic | **Closed**: engaged sessions and US Search Console clicks only |
| 19 | GA4 in UTC and GBP | Deferred with justification (unchanged) |
| 20 | Course structured data | Deferred with justification (unchanged) |
| 21 | Named authors | Deferred with justification (unchanged) |
| 22 | *New:* database user was a superuser | **Closed and verified**: `ca_app` role, append-only audit and approvals |
| 23 | *New:* per-IP login throttling missing | **Closed and verified**: 20 failures / 15 minutes per address |
| 24 | *New:* secrets baked into Docker images (no `.dockerignore`) | **Closed and verified**: rebuilt image contains no `.env` or `secrets/` |
| 25 | *New:* worker logged request URLs (API keys in query strings) | **Closed**: httpx request logging off in the worker |
| 26 | *New:* topic de-duplication excluded every candidate once topics existed | **Closed and verified**: regression tests |
| 27 | *New:* hosted benchmark, production model | **Deferred by you** (condition 13) |

The original matrix, as written before Phase 2A:

| # | Gap | Status | Evidence / resolution |
|---|---|---|---|
| 1 | Search Console main property | **Blocked by access** | Re-tested 8 Dec: 403 on all 4 main-property forms; exact fix in §4 |
| 2 | No credibility inputs (trainers, SME, questions) | **Addressed in revised design** | Organisational authorship + primary-source synthesis (§6); client inputs now optional |
| 3 | No route to live | **Blocked by approval** | Unchanged: needs your decision and the client's written approval for an early deploy |
| 4 | No search-volume data | **Partially resolved** | Free US Bing keyword impressions + multi-signal confidence model (§5, §7); Google volumes remain unavailable without Ads or Trends access |
| 5 | Competitor research was names only | **Partially resolved** | 6 topic searches sampled and 3 competitor pages analysed (§5); systematic sitemap-based inventory designed (§7) |
| 6 | Approved posts published immediately | **Closed and verified** | Fixed earlier today; 2 tests |
| 7 | No compliance re-check at publish | **Closed and verified** | Fixed earlier today; 2 tests |
| 8 | Unencrypted TOTP secrets | **Addressed in revised design** | Plan with key storage, migration, recovery, rotation (§19.3); needs approval |
| 9 | Unsafe banned-claim regex | **Closed and verified** | Refused on load; stored ones fail closed; 6 tests |
| 10 | Weak on-hold course detection | **Partially resolved** | Link and name-variant bypasses fixed (9 tests); over-blocking of generic names is a design fix (§19.2) |
| 11 | Prompt injection, SSRF, XSS, unsafe links | **Addressed in revised design** | No external-fetch code exists yet; controls and tests are acceptance criteria (§22) |
| 12 | Image pipeline deferred | **Addressed in revised design** | Moved into Phase 2a (§10) |
| 13 | Design documents say India first | **Addressed in revised design** | HLD/LLD addendum; platform timezone default changes to US Eastern (§11) |
| 14 | Cost estimate unverified | **Closed** | Prices taken from Anthropic's current model reference; recomputed (§16) |
| 15 | *New:* Ollama silently truncated prompts | **Closed and verified** | A ~14k-token prompt was cut to ~2k with no error; fixed; 2 tests |
| 16 | *New:* no spend cap enforced for paid models | **Closed and verified** | No caps were set; paid calls now refused without a cap; 2 tests |
| 17 | *New:* legacy posts can't be updated by the API | **Blocked by website-change approval** | §12: small "adopt legacy post" endpoint proposed |
| 18 | *New:* US traffic inflated by bots | **Addressed in revised design** | Top US regions are cloud data-centre states; engaged sessions used as the measure (§5, §18) |
| 19 | *New:* GA4 reports in UTC and GBP | **Deferred with justification** | Client instruction: keep property settings. The platform converts in code |
| 20 | Course structured data | **Deferred with justification** | Durations missing for 175 of 176 courses |
| 21 | Named author pages | **Deferred with justification** | Replaced by organisational authorship; named authors become optional later |
| 22 | *Phase 2A, 9 Dec:* 313-word thin article | **Closed and verified** | Root cause was evidence starvation and orchestration, not word limits: passages, discovery, per-section allocation, batched repair (completion report §3) |
| 23 | *Phase 2A:* one model for every task | **Closed and verified** | Configurable roles: planner/writer `qwen3.5:9b`, verifier/structured `ministral-3:8b` (§15.4) |
| 24 | *Phase 2A:* memory exhaustion on 16 GB | **Closed and verified** | One model resident, memory budget, release after each job, checkpoint resume; Docker Desktop stopped once before the fix |
| 25 | *Phase 2A:* no rendered preview at Gate 2 | **Closed and verified** | "Preview on website" saves a draft on the test bench; refused for live posts |
| 26 | *Phase 2A:* no way to ask for a better draft | **Closed and verified** | Regenerate at Gate 2 (≤ 3 per topic, new version, audited) |
| 27 | *Phase 2A:* model-written citation variants and repeated sentences | **Closed and verified** | Normalised in code; repeats removed; 4 tests |
| 28 | *9 Dec review:* articles read as documentation, not marketing | **Closed, pending your read** | One writer call per article with an editorial template, hook opening, conversational US English, hypothetical examples only; see the final editorial report |
| 29 | *9 Dec review:* no weekly editorial calendar in the dashboard | **Closed and verified** | `/calendar` week and list views in the existing portal; batch Gate 1 and Gate 2; derived from the existing tables |
| 30 | *9 Dec review:* 16 minutes and 135k tokens per article | **Closed and verified** | 2–3 minutes and 7–9k input tokens (live runs, 9 Dec) |
| 31 | *9 Dec review:* per-article AI footer, numbered citations | **Closed** | Footer removed, provenance internal; natural inline links plus "Further reading" |
| 32 | *9 Dec review:* client had to supply ideas; one generic article shape | **Closed** | Weekly planning and mid-week trend check (off until you switch them on); six configurable templates |

---

## 3. Verified existing implementation (8 Dec)

| Area | State [V] |
|---|---|
| Approvals | Version hash binding, edits return to pending, marketing owner only, scheduled publish (fixed), publish-time guard re-check (fixed) |
| Jobs | Unique business keys, `run_after`, leases, retries with backoff, dead letter, alerts |
| Compliance guard | Prices, 11 client banned claims, on-hold and inactive courses by name **and now by link**, catalogue required |
| Knowledge base | 197 courses: 165 REVIEW, 9 HOLD, 23 INACTIVE; 15 approved and 11 banned claims; brand (US only) |
| Model gateway | Provider abstraction (Ollama, fake), metering, caps, **now** context window and fail-closed caps; one global price, no per-task routing yet |
| Audit | Append-only trigger confirmed (an UPDATE was rejected today). The app's database user is a superuser and could drop the trigger: production needs a separate non-owner role (§19) |
| Website (local only) | Signed publishing API, sanitiser, SSRF-safe image pull, BlogPosting JSON-LD, slugs, drafts hidden, sitemap. **Updates only API-created posts.** Author falls back to `Organization` |
| Network exposure | Postgres and the portal bind to 127.0.0.1; Ollama listens on 127.0.0.1 only |
| Dependencies | `pip-audit`: no known vulnerabilities (8 Dec) |
| Tests / lint | 166 pass; lint at the 82 findings that were already there |

---

## 4. Search Console access verification

**Update, 8 Dec (Phase 2A): access is granted and verified** [V]. You set up the domain property and added
`ca-platform-reader@cyberascent-platform.iam.gserviceaccount.com` as **Restricted**, with yourself as Owner.

| Check | Result |
|---|---|
| Property the platform selects | `sc-domain:cyberascent.com` (preferred over URL-prefix forms) |
| Scope | A domain property also contains `ai-ba.cyberascent.com`. Every query filters to `https://www.cyberascent.com/` pages, so the subdomain funnel never enters the website baseline (fixed and tested) |
| Baseline capture | Succeeded: 447 days with data (from 13 Aug 2025), 158,148 impressions and 420 clicks in total, all countries |
| US filter (`country = usa`) | Works: query, page and day rows stored separately as `query_us` and `page_us` |
| Per-post data and URL Inspection | Built (`blog.performance` job): daily US clicks per post URL, index check on day 3 and day 10 |

**Reverified 9 Dec:**
- the service account lists `sc-domain:cyberascent.com` and `https://ai-ba.cyberascent.com/`, both as
  `siteRestrictedUser`;
- a fresh baseline capture and the research collector ran on 9 Dec, with US query and page rows;
- topic scoring uses them as its US demand signal.

The earlier report line saying access was missing was out of date; it is corrected.

The original 403 findings (before the grant) are kept below for the record.

| Check (before the grant) | Result |
|---|---|
| Properties visible | Only `https://ai-ba.cyberascent.com/` (Restricted user) |
| `sc-domain:cyberascent.com` and the four URL-prefix forms | HTTP 403 each |
| Search analytics and URL Inspection on `ai-ba` | Worked at Restricted level |

---

## 5. US market and competitor research

### 5.1 What our own data says [V]

**GA4, last 90 days, sessions by country:**

| Country | Sessions | Engaged |
|---|---|---|
| US | 431 | 104 |
| India | 243 | 143 |
| Singapore | 160 | 4 |

- **US traffic is inflated by bots.** 292 US sessions are "direct" with 49 engaged, and the top US regions are
  Virginia, Oregon and Iowa, which host major cloud data centres. Singapore's 4 engaged out of 160 shows the same
  pattern.
  - **[Rec]** Measure engaged sessions, never raw sessions.
- **Real US demand is small and niche:** 304 engaged US sessions in 180 days. The courses that attract them are
  Power BI Embedded, Tosca, NICE Actimize, MuleSoft, Oracle Cloud, Collibra and ACCELQ. All of them are enterprise
  niches, not generic cybersecurity.
- **Blog readership is tiny:** 28 views of `/blog.html` and 1–9 views per post in 90 days. The existing blog
  brings almost nothing, which is why a refresh lane matters (§12).

**Search Console, US only, last 90 days (6 Sep – 5 Dec 2026) [V]:**
- **5,818 impressions, 2 clicks**, average position about 49 (page 5). The previous 90 days had **15,296**
  impressions and 0 clicks: US visibility fell 62% in a quarter.
- Impressions come almost entirely from **course pages**: Tableau (746), SharePoint developer (343), SAP S/4HANA
  Simple Finance (265), Salesforce Commerce Cloud (237), Salesforce Lightning (199), Hadoop (180).
- The top US queries are course-intent ("tableau training", "sharepoint development", "salesforce commerce cloud
  training", "hadoop training"), all ranking at positions 37–65.
- **What it means:** there is real US demand the site is shown for but never wins. Informational articles that
  answer the underlying questions (what SharePoint development involves, what Tableau LOD expressions do) and
  link to the course page are the realistic way to move from page 5. Topic scoring uses these impressions as its
  strongest US demand signal.

### 5.2 Competitor research (sampled 8 Dec) [R]

I ran six topic searches from our real demand list: Xstore training, Power BI Embedded vs Pro, Tosca vs Selenium,
SailPoint IdentityIQ for beginners, Collibra data governance analyst, Actimize AML training. This was a US web
search, not Google rank positions.

| Who appears | What they publish |
|---|---|
| Vendors (Oracle docs, SailPoint Identity University, NICE Actimize University catalog, Microsoft community) | Authoritative but product-centric; no career or comparison framing |
| Indian training institutes (ACTE, MindMajix, igmGuru, HKR, Tekslate, Magnitia, CETPA) | Long "tutorial" and "vs" pages with course CTAs |
| Q&A and review sites (Microsoft Fabric community, TrustRadius, Slashdot) | Fragmented answers |
| Generalists (Simplilearn, Edureka) | **Did not appear** for these niche queries |

Three competitor pages read in full:

| Page | Words | Primary sources | Versions | Notable problems |
|---|---|---|---|---|
| MindMajix, SailPoint tutorial | ~3,000 | None | None | Wrong acronym expansion (PAM); unsourced hardware figures; author bio unrelated to the product |
| ACTE, Tosca vs Selenium | ~1,400 | None | None | Says "Updated 2026" and "last updated 14 Dec 2021"; claims Selenium tests native mobile apps; unsourced "100% placement" and "550+ placed monthly"; location spam |
| igmGuru, SailPoint tutorial | ~1,300 | One vendor link | Some component versions, no product release | Unsourced US salary range; mixes product names (IdentityIQ, IdentityNow, Identity Security Cloud) |

**Where CyberAscent can give more value:**
- link primary vendor documentation for every technical claim;
- state the product version and the date checked;
- provide accurate comparison tables (for example, Selenium vs Appium for mobile);
- cite US role data from BLS and O*NET;
- avoid placement and urgency claims.

The competition in these niches is **thin, not strong**.

### 5.3 US demand and trend sources evaluated

| Need | Best free source | Low-cost option | Notes |
|---|---|---|---|
| US search demand, any keyword | **Bing Webmaster `GetKeywordStats`** (country `us`, weekly impressions) [R] | DataForSEO (Google volumes; $50 minimum prepay) [R] | Bing impressions are **not** Google volume and are labelled as such. Needs Bing site verification (can import from Search Console) |
| Our own US visibility | Search Console (country = USA) | — | Blocked (§4) |
| Momentum | Bing weekly series; Wikipedia pageviews (global); Stack Exchange question counts | Google Trends API (alpha, invite only) [R] | No scraping of Google |
| Skills and jobs | BLS projections; O*NET tasks and technology skills (attribution required); USAJOBS API (US federal postings) | — | Indeed Hiring Lab: GitHub files say CC BY 4.0 but FRED says pre-approval is needed, so it isn't used until confirmed [R] |
| Product releases, advisories | Vendor release notes and RSS, CISA, NIST | — | Daily |
| Practitioner pain points | Stack Exchange API (CC BY-SA: link and attribute, never copy answers) | — | Reddit excluded (commercial use needs a contract) |
| Competitor content inventory | Public competitor **XML sitemaps** (titles, URLs, last-modified), respecting robots.txt, low rate | DataForSEO SERP/ranked keywords | Sitemaps show *what* they publish; SERP APIs show *where* they rank |
| SERP competition | — (Bing Search API retired 11 Aug 2025 [R]) | DataForSEO SERP | Not necessary for launch; useful for systematic gap analysis later |

**Is a paid API genuinely necessary? No, not for launch.**
- Bing keyword impressions, GA4, Search Console (once granted), sitemaps and skills data are enough to rank
  topics with labelled confidence.
- DataForSEO is the lowest-cost route to Google volumes and SERPs. Consider it after 8 weeks if the free signals
  prove too coarse.

---

## 6. Autonomous content intelligence

### 6.1 Where originality comes from without client input

| Method | What it produces | Grounding |
|---|---|---|
| **Primary-documentation synthesis** | Version-specific explainers ("what Xstore Training Mode can and can't do") | Vendor docs, cited per claim |
| **Comparison matrices** | "X vs Y" tables (licensing model, architecture, skills, typical roles) | Official docs per cell; cells without a source stay blank |
| **Role-to-skills mapping** | "What a data governance analyst does", mapped to the course syllabus | O*NET tasks and technology skills + KB excerpt |
| **Practitioner-problem explainers** | Walkthroughs of recurring problems | Stack Exchange questions as signals; answers rebuilt from docs |
| **Release radar** | Short, time-sensitive "what changed" posts | Release notes, advisories |
| **Refresh lane** | Upgraded versions of our own thin posts | Our content + new sources |
| **Programmatic visuals** | Lifecycle diagrams, decision trees, comparison graphics | Generated from the article's own structured content |

What the agent may **not** do:
- invent experience ("in my years as…", "our students tell us…");
- invent quotes, case studies or results;
- describe UI steps that no source supports.

**[Rec]** Add a deterministic **first-person experience check** to the guard. It flags phrases such as "in my
experience", "we have trained", "our learners", "I have seen".

### 6.2 Honest authorship model [R][V]

Google asks for accurate bylines where readers expect them, warns against deceptive authorship, and suggests
disclosing AI use where readers might reasonably expect it.

**[Rec]:**
- **Byline:** "CyberAscent Editorial Team". `author_name` is left **empty** so the website emits
  `author: Organization` in the JSON-LD. A person's name would wrongly mark it as `Person` [V].
- **Disclosure** at the end of every post: "Researched and drafted with AI assistance from the cited sources;
  reviewed and approved for publication by CyberAscent." This is accurate: approval isn't technical review, so
  it is never called "expert-reviewed".
- **Optional later:** named trainers as authors or reviewers, only with consent and verifiable credentials.

### 6.3 Client inputs: mandatory vs optional

See §20. Mandatory: permissions and production authorisation. Everything editorial is optional.

---

## 7. Topic discovery and scoring (revised)

**Candidate sources, weekly:**
- Bing keyword stats for seed terms derived from the 165 usable course names and syllabus excerpts;
- Search Console queries at positions 8–40, once granted;
- Stack Exchange tags;
- release notes;
- competitor sitemap gaps;
- O*NET technology skills;
- our own decaying posts.

**Score (0–100), deterministic and explained on every card:**

| Component | Weight | Signals | Confidence rule |
|---|---|---|---|
| Business fit | 25 | Maps to a REVIEW course **by ID**; course pages with engaged US sessions rank higher | Required: 0 rejects the topic |
| US demand evidence | 20 | Bing US impressions; Search Console US impressions; USAJOBS and O*NET demand | Each signal is labelled; Google volume is never claimed |
| Intent value | 15 | Comparison, career and commercial investigation > informational > news | Rules on title and query pattern |
| Gap | 15 | No good page of ours; competitor pages thin or outdated (sitemap date, sampled quality) | — |
| Momentum | 10 | Growth over 4–12 weeks across 2 or more independent sources; spikes from one source are "watch", not "write" | — |
| Evidence availability | 10 | At least 3 primary sources fetched, at least 1 vendor doc for product claims | Below that, the topic waits |
| Cluster fit | 5 | Strengthens a pillar; internal link targets exist | — |
| Penalties | to −40 | Cannibalisation (title, keyword or URL overlap; Search Console page-query pairs), 90-day cool-down, hype only | — |

**Confidence badge on each topic:**
- **High:** 3 or more independent signals, including a US-specific demand signal.
- **Medium:** 2 signals.
- **Low:** 1 signal.

Low-confidence topics can still be proposed but are marked as such.

**Evergreen vs time-sensitive is decided by rules, not the model:** release-note or advisory sources, or words
such as "latest", "new" or "changes" in the topic. The benchmark showed the local model calling every
time-sensitive topic evergreen.

**No machine learning until about 100 posts.**
- **Monthly calibration:** compare predicted scores with 28- and 56-day outcomes (impressions, engaged
  sessions, course click-through) and adjust the weights in a documented, reviewable change.

---

## 8. Content-generation architecture

```
Topic (approved at Gate 1)
  → Evidence pack: fetched excerpts (allow-listed, SSRF-safe, stored with URL + date + hash) + KB course facts
  → Brief (cheap model, structured): reader, intent, angle, outline, required sources, links, visuals, CTA
  → Draft (writer model): Markdown, every factual sentence tagged [S#]
  → Claim check (cheap model, structured): each claim → supporting excerpt or "unsupported"
       → deterministic cross-check: every number, version and date must appear in a cited excerpt
       → unsupported claims: targeted section repair (writer model, that section only), max 2 rounds
  → Deterministic validators: guard, first-person check, SEO, links (HTTPS, live, allow-listed, no shorteners),
     headings, readability, filler phrases, similarity to sources (no close paraphrase), US spelling
  → Visuals: featured image + optional diagram (code-rendered)
  → Package → Gate 2
```

**Key rules [Rec]:**
- **Product claims need a vendor source.** A demand statistic never validates a product claim.
- **Repairs are targeted.** Only the failing section is regenerated, never the whole article.
- **No package reaches Gate 2 with:**
  - an unsupported material claim;
  - a broken or non-HTTPS link;
  - a guard failure;
  - a number not found in a source.
- **Package contents:**
  - headline;
  - introduction that answers the question first;
  - sections;
  - comparison table where it helps;
  - practical example;
  - recommendations;
  - an FAQ (shown on the page; no rich-result claim);
  - sources;
  - course recommendation from KB facts;
  - CTA (free demo where offered, advisor call; never price);
  - SEO title and meta description;
  - slug;
  - JSON-LD preview;
  - featured image with alt text;
  - schedule;
  - validation report.
- **Length follows intent**, not a fixed target.

---

## 9. SEO, GEO, AEO and visibility

| Area | Approach | Evidence |
|---|---|---|
| Technical SEO | Crawlable HTML, canonical, sitemap, slug URLs, drafts hidden, JSON-LD (built, local) | [V] |
| On-page | One H1; answer-first intro; descriptive H2s; title ≤ 60, description 120–155; image alt text and dimensions | [R] Google docs |
| Semantic and entity consistency | Consistent names: CyberAscent, course names as in the KB, vendor product names exactly as the vendor writes them | [Rec]; the website's JSON-LD publisher says "Cyberascent", a casing fix proposed (§12) |
| Topical authority | 5 pillars with hub guides + clusters, built from real demand: enterprise apps; test automation; data, BI and governance; cloud and identity; US career moves | [Rec] |
| Internal linking | Each post: its course page + 2–3 related posts + the hub; links checked live | [Rec] |
| Freshness and decay | Search Console and GA4 per URL monthly; decline over 28 days becomes a refresh ticket (approval required) | [Rec] |
| Cannibalisation | Overlap checks before Gate 1; Search Console page-query pairs once granted | [Rec] |
| GEO / AEO | Google says no special optimisation is needed for AI features; clear answers, definitions, sources and tables help everywhere. Measured via GA4's "AI Assistant" channel and referrers (already present) and Bing AI Performance (manual) | [R] |
| Structured data | BlogPosting + BreadcrumbList; FAQ markup only when an FAQ is visible, with no rich-result claim; Course markup deferred | [R] |
| Legitimate authority building | Cite and link primary sources; offer useful comparison tables others cite; list the organisation on vendor community and partner directories **only where genuinely eligible** | [Rec]; no link buying, no exchanges, no guest-post schemes |
| Conversion | Contextual course link + free demo + advisor call; measured by blog → course and blog → form (§18) | [V] measurable now |
| Not recommended | llms.txt, meta keywords, keyword stuffing, mass publishing, Reddit automation | [R] |

**No promises** of rankings, traffic or AI citations.

---

## 10. Branded visual content (in Phase 2a)

**[Rec] Programmatic images rendered by code with Pillow** (new dependency, needs approval):

1. **Featured image:** a brand template (navy/red from the brand kit, logo, headline, pillar icon), 1200×630
   (also used as the OG image), WebP or PNG under 200 KB. The text comes from the approved headline.
2. **Diagrams**, 3 templates: process or lifecycle, comparison matrix, decision tree. The model outputs a small
   structured spec (nodes and labels drawn from the article); code draws it. Every label must appear in the article
   text, which keeps it relevant and accurate.

**Image rules:**
- alt text generated and checked (not empty, not "image of");
- width and height set;
- licensing clean (all assets owned);
- no stock photos;
- no paid image generation.

**Why not AI image generation:** it costs money, carries licensing ambiguity and risks invented details on
technical diagrams. Reconsider only for hero posts.

---

## 11. Editorial planning and scheduling

**Evidence today [V]:**
- 304 US engaged sessions in 180 days;
- peak at 18:00 UTC (1–2 pm Eastern);
- weekdays slightly higher than weekends.

That's too few sessions to set an hour from data. The GA4 property reports in UTC, which the platform converts.

**[Rec] Initial strategy:**

| Situation | Default proposal | Reasoning |
|---|---|---|
| Evergreen | Tue, Wed or Thu, **09:00 ET** | Indexed and fresh for the US workday; publication hour matters little for search, more for shares [A] |
| Time-sensitive (release or advisory) | Next business-day morning ET after approval, within 48 hours of the source | Freshness matters for news-type queries |
| Hub guides | Start of a week, followed by its cluster posts | Internal links exist from day one |

**Spacing:**
- at most 1 post a day;
- at least 48 hours apart;
- no US federal holidays;
- each post goes to the next free slot.

**Experiment:** after 12 posts, compare engaged sessions in the first 7 days by slot and adjust. Results are shown
on the calendar page.

**Every package shows on the approval page:**
- why now;
- audience;
- intent;
- evergreen or time-sensitive;
- business relevance;
- calendar position;
- proposed date and time in **ET with PT alongside**;
- the evidence.

The approver can accept or edit the slot before approving.

**Reliability:**

| Concern | Design |
|---|---|
| Daylight saving | Slots stored as `America/New_York` local time and converted with `zoneinfo` when queued. Stored and executed in UTC |
| Conflicts | A slot already taken is refused; the next free slot is offered |
| Missed window (worker down) | Evergreen: publish when back within 12 hours, else hold and alert for a new slot. Time-sensitive: hold and alert |
| Retries | Existing backoff, then dead letter, then alert |
| Duplicates | Job business key + `external_ref` + per-ref lock (built) |
| Verification | After publishing: HTTP 200, canonical, JSON-LD parses, in the sitemap; URL Inspection at day 3 and day 10 |

**Config change:** `CA_TIMEZONE` default moves from `Asia/Kolkata` to `America/New_York` (US-only decision). The
HLD/LLD addendum records the change.

---

## 12. Approval interface and publishing workflow

**Two gates are kept.** I considered a single gate and rejected it: rejecting an unwanted topic costs the
approver 5 seconds at Gate 1 but a wasted draft and a full read at Gate 2.

| Gate 1: weekly title batch (Mon) | Gate 2: package |
|---|---|
| 5–8 cards: title, angle, course, intent, score breakdown, confidence badge, evidence links, proposed slot | Rendered preview (sanitised), metadata, JSON-LD, image, sources, validation report, schedule editor |
| Approve, reject, approve all, edit title | Approve, edit (returns to pending), reject with reason, reschedule, regenerate a section |

**After Gate 2:**
1. The publish job runs at the slot.
2. It re-checks the hash and the guard.
3. It calls the signed API.
4. It verifies the result.
5. An unpublish button is available; unpublishing never deletes.

**Website changes genuinely needed (separate approval each):**
1. **Adopt a legacy post** (a signed endpoint that attaches an `external_ref` to an existing post ID once). Without
   it, the refresh lane can't update the 16 existing posts automatically. Impact: one new method, same HMAC and
   idempotency rules, no URL change.
2. **Publisher name casing** in the JSON-LD ("Cyberascent" becomes "CyberAscent"). One string.
3. **An IndexNow key file** (Bing and others), optional.

Nothing else on the website changes. The early production deploy of the API and CR-001 remains your decision.

---

## 13. Local development model strategy

**Hardware [V]:**
- Apple M5, 16 GB unified memory, 545 GB free disk.
- Ollama 0.32.1, bound to 127.0.0.1.
- Docker Desktop also uses memory.

**Installed models [V]:** `qwen2.5:latest` (7.6B, Q4_K_M, 32k context), `llama3.1:latest` (8B), `phi3:mini`
(3.8B). The two custom models belong to other projects and aren't used.

**[Rec]:**
- **Default dev model:** `qwen2.5:latest` for every task (best classifier and checker in §15), with `num_ctx`
  8192 (now enforced). `llama3.1` is a second opinion only; `phi3:mini` isn't used (fabricates).
- **Structured output:** use Ollama's JSON-schema `format` parameter for every structured task. Measured below;
  the gateway gains a `schema` argument.
- **Candidates to test, with your approval to download (about 5–9 GB each):** a current 8–9B Qwen release and a
  ~12B Gemma release. Third-party guides recommend these sizes for 16 GB Macs [R], but I haven't verified the exact
  tags; I'd confirm them in the Ollama library first.
- **gpt-oss-20b is not recommended here:** about 14 GB leaves no headroom with Docker running [R].
- **Tests use the fake provider**, so no model is needed to run the test suite.

**Model independence:** a route table maps each task to a provider and model, so switching from local to hosted
is configuration, not redesign. Tasks: `classify`, `brief`, `draft`, `claim_check`, `repair`, `metadata`,
`diagram_spec`. Hosted providers plug into the same `Provider` interface.

---

## 14. Production model comparison and routing

| Option | Price (per M tokens, in/out) | Data terms | Fit |
|---|---|---|---|
| **Claude Haiku 5.5** | $0.10 / $0.50 (prompts ≤ 100K); tokenizer counts ~30% more tokens [V: Anthropic model reference] | Commercial terms: "Anthropic may not train models on Customer Content from Services" [R] | Classification, briefs, claim checks, metadata; **candidate writer**, to be benchmarked |
| **Claude Sonnet 5.5** | $2 / $10; cache reads $0.10 [V] | As above | Writer fallback and section repairs |
| Claude Opus 5.5 | $4 / $20 [V] | As above | Manual opt-in for hub guides only, if the benchmark shows a real gain |
| Batch API | −50% on all of the above [R] | Not eligible for zero data retention [R] | Weekly research summaries and non-urgent checks |
| Gemini Flash-Lite (3.x) | Third-party reports $0.15–0.30 / $1.25–2.50 [R, unverified] | **Free tier: Google uses content to improve products**; paid tier doesn't [R] | Possible alternative; paid tier only |
| DeepSeek V4 Flash | Reported $0.14–0.30 / $0.28–1.20, prices changed during 2026 [R, unverified] | Processing in China; prices unstable | Not recommended for a client account |
| Open-weight hosted (Together, Groq) | e.g. Llama 3.1 8B about $0.05–0.18 [R, unverified] | Provider-specific | Same model class as our local models, so same quality limits |
| Local production (always-on Mac mini or office PC) | Hardware one-off + about $1/month electricity [A] | Data stays local | Quality measured below the drafting bar; operational burden (§16) |
| GPU server (e.g. Hetzner GEX44) | About €232/month excl. VAT [R] | — | **Uneconomic** at 4–12 articles a month |

**[Rec] Routing:**
- **Tier 0, code:** scoring, validators, guard, links, images, scheduling. Most of the work is here.
- **Tier 1, Claude Haiku 5.5:** classification, briefs, claim extraction and checking, metadata, alt text, diagram
  specs; draft if it passes the benchmark.
- **Tier 2, Claude Sonnet 5.5:** draft only if Haiku fails the threshold; targeted repairs.
- **Tier 3, Opus 5.5:** never automatic. A reviewer opts in per hub article, within the cap.

**Development:** local Ollama for everything.

**The gateway never switches model on its own.** A failed hosted call retries the same model, then alerts; it
never falls through to a pricier model.

**Cost controls:**
- **Prompt caching** of the fixed system prompt and style guide.
- **Evidence-pack reuse:** fetched sources are cached by URL and hash for 30 days.
- **Context compression:** excerpts are trimmed to the relevant passages by code before any model call.
- **One shared gateway** for all agents: one bill, one cap system, one benchmark harness.

---

## 15. Model-quality benchmark

### 15.1 Method (run locally on 8 Dec; harness and raw outputs in `docs/proposals/2026-12-08-benchmark/`)

**Four CyberAscent-specific tasks**, each scored automatically. Every model gets the same prompts, an 8k context
and temperature 0.3, with JSON-schema output for the structured tasks.

| Task | Set | Automatic scoring |
|---|---|---|
| **Grounded drafting** (~450 words, Markdown, citations, CTA section) | 7 articles across the domains: Oracle Xstore (enterprise apps), Power BI Embedded (data analytics), Tosca vs Selenium (test automation), AWS CodePipeline (cloud), SailPoint (identity), Collibra analyst (career), NICE Actimize (finance) | Real compliance guard; numbers not in the sources; citation markers; headings; table; filler phrases; British spellings; CTA present; speed |
| **Topic classification** | 12 topics: map to a course ID (or none), intent, evergreen vs time-sensitive | Exact match against labels |
| **Claim verification** | 10 claims against BLS, ISC2, SailPoint and course facts; 5 true, 5 planted errors (wrong statistic, invented gap figure, wrong product type, invented duration and voucher, unsourced salary) | Accuracy; unsupported claims accepted as supported (the dangerous error) |
| **SEO metadata** | 7 articles | Title ≤ 60 characters with the keyword; description 120–155; valid slug; guard |

On top of the automatic scores, I read the drafts sentence by sentence against their sources. This is my
assessment, not a human editor's.

**Minimum quality threshold for production [Rec]:**

| Task | Threshold |
|---|---|
| Draft | After claim check and targeted repair: zero unsupported product or CyberAscent claims, zero guard failures, no placeholder links or duplicated sections, at least 90% of factual sentences cited. Reviewer edits **≤ 20 minutes and ≤ 15% of words changed**, measured automatically from the version history |
| Claim check | ≥ 95% of planted unsupported claims caught on a 50-claim set; ≤ 10% false flags |
| Classification | ≥ 90% course mapping (time-sensitivity is decided by rules) |
| Metadata | ≥ 95% pass after one automatic retry against the deterministic validators |

### 15.2 Results

Hardware: Apple M5, 16 GB. All three models were already installed; nothing was downloaded.

**Automatic scores:**

| Measure | qwen2.5 7.6B | llama3.1 8B | phi3 mini 3.8B |
|---|---|---|---|
| Draft length (asked ~450 words) | 426–551 | **257–366 (too short)** | 534–621 |
| Drafts failing the real guard | 1 of 7 ("pricing strategies", an invented feature) | **0 of 7** | **4 of 7** (price words, "industry leader") |
| Citation markers per draft (needed on every factual sentence) | 0–4 | 2–5 | 9–13 (often on false claims) |
| Drafts with a table | 1 of 7 | 7 of 7 | 1 of 7 |
| CTA section as instructed | 7 of 7 (one duplicated) | 7 of 7 | 2 of 7 |
| Numbers not in the sources | 0 | 0 | 0 |
| Topic → course mapping | **12 of 12** | 9 of 12 | 1 of 12 |
| Evergreen vs time-sensitive | 9 of 12 (labels **all three** time-sensitive topics "evergreen") | 11 of 12 | 9 of 12 |
| Claim check (10 claims) | **10 of 10** | 9 of 10 | 8 of 10 |
| Planted false claims accepted as true | 0 | 0 | 0 |
| Metadata: title ≤ 60 / description 120–155 / keyword in title | 7 / **1** / 2 of 7 | 7 / 6 / 7 of 7 | 5 / 0 / 7 of 7 |
| Drafting speed | ~12 tokens/s, ~55 s per draft | ~10 tokens/s, ~45 s | ~22 tokens/s, ~43 s |
| Structured task latency | ~2–3 s | ~3–4 s | ~2 s |

**What the automatic checks missed** (sentence-by-sentence reading against the sources):
- **qwen2.5:**
  - invents product features in its Xstore draft (inventory reports, "pricing strategies", shift scheduling,
    remote oversight);
  - describes XScan wrongly;
  - claims a Selenium course that wasn't in its course facts;
  - adds "hands-on experience through real-world scenarios";
  - leaves placeholder `[Enroll Now](#)` links;
  - fluent and well organised, but generic.
- **llama3.1:** the most faithful (Training Mode limits stated correctly, an accurate Tosca vs Selenium vs Appium
  table), but thin, and still adds small unsupported phrases ("expert instructors", "suitable for large-scale
  automation").
- **phi3 mini:** confident fabrication:
  - treats "F64" as a user count;
  - invents "WL-X = Wireless Layer Extension";
  - presents vendor courses as giving a CyberAscent certificate.

  It is **unsuitable** for any writing task.

**Can the local model catch its own errors?** A sentence-level claim check on 12 labelled sentences from the
qwen drafts (7 unsupported, 5 supported):

| Checker | Correct | Unsupported passed as supported | Supported flagged |
|---|---|---|---|
| qwen2.5 | **11 of 12** | **0** | 1 (debatable: "streamlined") |
| llama3.1 | 8 of 12 | 0 | 4 (flags almost everything) |

**Conclusions:**
1. **No local model meets the draft threshold on the first pass.** Every qwen draft I read had unsupported
   product claims or missing citations. llama is faithful but too thin to publish.
2. **qwen2.5 is a usable checker and classifier.** It mapped every topic correctly and caught every planted and
   every self-invented unsupported claim in these samples, which is far fewer than the 50-claim threshold set.
3. **Time-sensitivity and metadata need code, not a better model.** Time-sensitivity is decided by rules
   (release, advisory or "latest" signals). Metadata is checked by validators with one automatic retry, which
   would have fixed most qwen failures.
4. **Untested but promising:** a fully local write → check → repair loop. It could cut the hosted share to
   drafting alone, or remove it if repairs converge. It's worth measuring in Phase 2a, since it costs nothing.
5. **Development default:** qwen2.5 for every task, with a deterministic time-sensitivity rule and a metadata
   retry. llama3.1 is a second opinion only; phi3 isn't used.

**Limits of this benchmark:**
- small sets (7 drafts, 22 labelled claims);
- one run each, at temperature 0.3;
- my reading, not a human editor's;
- source excerpts written as short test fixtures from cited pages.

It is enough to rule things out, not to certify a model for production. That's what §15.3 is for.

### 15.3 Additional local models (Phase 2A, run 8 Dec after your approval)

**Selection, confirmed before download** [V: Ollama library pages and `ollama show`]:

| Model (tag) | Parameters / quantisation | Download | Context | Licence | Fits 16 GB with Docker running? | Decision |
|---|---|---|---|---|---|---|
| `qwen3:8b` | 8.2B, Q4_K_M | 5.2 GB | 40K | Apache 2.0 | Yes | **Downloaded** |
| `qwen3.5:9b` | 9.0B, Q4_K_M | 6.6 GB | 256K | Apache 2.0 | Yes (one model loaded at a time) | **Downloaded** |
| `gemma4` 12B | 12B | 7.7–8.0 GB | 128K | Apache 2.0 | No: would swap beside the Docker VM (up to 7.75 GB) | Not downloaded |
| `mistral-nemo` 12B | 12B | 7.1 GB | 128K | Apache 2.0 | No, for the same reason | Not downloaded |
| `granite3.3:8b` | 8B | ~4.9 GB | 128K | Apache 2.0 | Yes | Not downloaded: no reason to expect it to beat qwen3 on these tasks |
| MiMo-V2.6 9B | 9B | — | — | MIT | Yes | Not downloaded: a code and agent fine-tune, not a writer |

Both Qwen 3.x models are "thinking" models. The gateway and the harness send `think: false`, so they answer
directly (thinking would multiply latency for no gain on these tasks).

**Same §15.1 harness, same prompts; raw outputs in `results-phase2a.json`:**

| Measure | qwen2.5 7.6B (baseline) | qwen3:8b | qwen3.5:9b |
|---|---|---|---|
| Drafts failing the real guard | 1 of 7 | **0 of 7** | **0 of 7** |
| Draft length (asked ~450 words), average | 488 | 346 (short) | 441 |
| Citation markers, all 7 drafts | 12 | 12 | **60** |
| Numbers not in the sources | 0 | 0 | 0 |
| Filler phrases (drafts with any) | 0 | 0 | 1 |
| Topic → course mapping | **12 of 12** | 11 of 12 | 11 of 12 |
| Evergreen vs time-sensitive | 9 of 12 | 9 of 12 | **12 of 12** |
| Claim check, 10 claims | **10 of 10** | 8 of 10 | **10 of 10** |
| Metadata: title ≤ 60 / description 120–155 / keyword in title | 7 / 1 / 2 | 4 / 4 / 7 | 7 / 3 / 7 |
| Speed (tokens/s), average per draft | 12.0, ~56 s | 9.7, ~51 s | 8.6, ~79 s |
| **Sentence self-check (12 labelled sentences)**: correct / unsupported passed as supported | **11 / 0** | 11 / **1** | 10 / **1** |

**What this decides:**
1. **Fact-checking stays on qwen2.5.** Passing an unsupported sentence is the dangerous error; qwen2.5 made none,
   each new model made one.
2. **qwen3.5:9b is the best local writer measured:** five times the citations of qwen2.5, no guard failures,
   and every timing label right. It is about 40% slower. It is available as a per-task route
   (`CA_MODEL_ROUTES={"blog.section": "qwen3.5:9b"}`) without a code change.
3. **Timing and metadata stay decided by code** (rules and validators), as planned: no model is reliable enough
   at the 120–155-character description.
4. **The local write → check → repair loop is now built and measured end to end** (§12 of the completion
   report): it removes unsupported sentences before Gate 2, so a fully local draft can reach Gate 2 safely. The
   remaining question for production is editorial quality and review time, not safety.

### 15.4 Phase 2A model selection and integrated results (9 Dec)

Selection was made from published evidence (model cards, Ollama specifications), plus one small labelled check for
the verifier, where a false pass is the dangerous error. There was no exhaustive benchmark. Full matrix, sources and
rejected options: `docs/phase-2a-completion-report.md` §4.

| Role (configurable, `CA_MODEL_ROLES`) | Model | Why |
|---|---|---|
| Planner (brief, evidence map) | `qwen3.5:9b` | Long context (256K), best measured writer in §15.3 |
| Writer (sections, editorial pass, repairs) | `qwen3.5:9b` | Same load as the planner: no model switch between them |
| Verifier (every sentence) | `ministral-3:8b` | 22/24 labelled sentences, **0 false passes**; a different family from the writer, so it does not share its blind spots |
| Structured (metadata, diagram labels) | `ministral-3:8b` | Already loaded after verification; output is validated in code with a rule fallback |

The runtime stays Ollama (Metal on Apple Silicon; it uses MLX where the model supports it). AirLLM was rejected
because layer streaming only helps models that do not fit in memory, and it is slower for 8–9B models. mlx-lm and
LM Studio gave no material speed gain.

**Integrated results (real research topics, full pipeline, test bench):** see the completion report §6–§7.

Summary (5 runs on 4 real topics, 9 Dec) [V]:
- **Gate 2:** 5 of 5 reached it with no blocking failure.
- **Time:** about 16 minutes per article, 4.5% of it model loading.
- **Size:** 1,042–1,440 words, 4–5 sections, 2–5 sources cited. The thin first article had 278 words, 1 section
  and 1 source.
- **Memory:** one model resident throughout.
- **Quality [J]:** accurate and cited, but documentation-like. Each package needs a medium edit at Gate 2.

### 15.5 Hosted benchmark: deferred (approval condition 13)

You deferred the paid hosted benchmark and the production model choice on 8 Dec. The plan below is kept for when
you decide; nothing hosted has been called, and the gateway refuses hosted models (`ProviderDisabled`).

- **Same harness, extended:** 12 drafts (2 per domain), 50 claims, 20 topics, 12 metadata sets.
- **Models:** Claude Haiku 5.5 for every task and Claude Sonnet 5.5 for drafting.
- **Blind review:** drafts are anonymised and scored 1–5 for accuracy, usefulness and readability by you or Uma.
- **Estimated spend:** under $1. Haiku runs the whole suite for about $0.05; Sonnet drafts about $0.35. The $3 cap
  covers repairs and one re-run.
- **Cap enforcement:** through the gateway's new fail-closed caps.
- **Decision rule:** pick the cheapest model that meets every threshold. If Haiku meets the draft threshold, the
  whole pipeline runs on Haiku (scenario 3, §16).

---

## 16. Revised cost analysis

**Assumptions [A], per article:**

| Step | Model | Input | Output |
|---|---|---|---|
| Brief, claim check, metadata, diagram spec, share of weekly topic work | Haiku 5.5 | 30k tokens (×1.3 tokenizer) | 5k tokens (×1.3, ×1.5 thinking buffer) |
| Draft | Sonnet 5.5 | 10k tokens | 3k tokens (×1.5 thinking) |
| Section repair, 50% of articles | Sonnet 5.5 | 3k tokens | 1.2k tokens |

A further 30% of packages need one draft regeneration. Prices from §14.

| Scenario | Per generated article | Per approved article | Monthly at 4 / 8 / 12 | Fixed costs | Review effort [A] | Limits |
|---|---|---|---|---|---|---|
| **1. Fully local development** | $0 | $0 | $0 | Dev Mac (exists) | High: first-pass drafts need rewriting (§15); the repair loop is untested | Not a production option; machine not always on |
| **2. Fully local production** | ~$0 variable | ~$0 | ~$1 electricity | Always-on machine (≈$600 one-off [A]) + upkeep | **High** at measured quality | Single point of failure; slow (~1 min per draft section on M5); quality gap |
| **3. Minimum-cost hosted (all Haiku 5.5)** | ≈ $0.015 | ≈ $0.02 | ≈ $0.10 / $0.20 / $0.30 | $0 | Unknown until benchmarked | Only if Haiku passes the quality bar |
| **4. Hybrid (recommended)**: Haiku for routine work, Sonnet drafts | ≈ $0.086 | ≈ $0.11 | ≈ **$0.50 / $0.90 / $1.40** | $0 | Target ≤ 20 min per package | Needs an API key and caps |
| **5. Selective escalation**: scenario 4 + Opus for 1 hub guide a month | +$0.13 per hub | — | ≈ $0.65 / $1.05 / $1.55 | $0 | Lower on hubs [A] | Manual opt-in only |

**Other costs:**
- **Research and validation:** free APIs, $0. Bing, Search Console, GA4, Stack Exchange, BLS, O*NET and USAJOBS
  are free; their rate limits are respected.
- **Images:** $0 (code-rendered).
- **Platform hosting:** decision D1 is still open. One small server is needed for **all** agents, not just the blog;
  it isn't a blog cost. Range $5–25/month [A].
- **Failure and fallback:** a failed hosted call is retried on the same model (pennies). After the cap, generation
  pauses: no spend, but no new packages.
- **Review time is the dominant cost.** Ten extra minutes of editing per article costs more than a year of model
  spend at this volume. So the threshold in §15 is set on editing effort, not token price.

**Spend cap [Rec]:**
- **Blog cap:** the equivalent of **$5 a month**, set in INR in the portal; alert at 60%.
- **Per-article ceiling:** $0.50.
- **Platform total cap:** set when the other agents are costed.

**Enforcement:**
- **Built today:** the gateway refuses priced calls without a cap and hard-stops at the cap.
- **To add in Phase 2a:**
  - per-model prices (the gateway has one global price today);
  - a per-article ceiling;
  - "pause non-essential" behaviour. At the cap, research summaries and new drafts stop. Already-approved
    publishing continues because it uses no model. The approver gets an alert.

### 16.1 Revision of 9 December: cost with the single-call pipeline

The marketing revision cut the work per article to about 6–8 model calls and 7–9k input / 2–3k output tokens
(measured locally, final report §7). The table above assumed about 40k input tokens per article.

Re-estimated on the measured token counts [A]:
- Hosted tokens are counted at ×1.3 for the tokenizer.
- Writer output is counted at ×1.5 for thinking.
- 30% of articles are assumed to be regenerated once.

| Scenario | Per article | Per month at 12 approved articles |
|---|---|---|
| Local (current) | $0 | $0 |
| All Haiku 5.5 | ≈ $0.003 | ≈ $0.05 |
| **Hybrid: Sonnet 5.5 writes and repairs, Haiku 5.5 verifies and writes metadata** | ≈ $0.036 | ≈ **$0.56** |

**What doesn't change:**
- **The recommendation:** stay local and free while the client reviews. Decide the production writer from a small
  hosted comparison on the same briefs (§15.5, under $1, needs your approval).
- **The spend cap:** $5 a month is ample for the blog at this volume.
- **The dominant cost:** review time, not tokens.

---

## 17. APIs and integrations

| Service | Need | Cost | Credentials | State |
|---|---|---|---|---|
| Website publishing API | Mandatory | $0 | HMAC key (server file) | Built, local; production deploy needs approval |
| Search Console API | Mandatory | $0 | Service account (have) | **Working** [V]: domain property, Restricted; reverified 9 Dec (§4) |
| GA4 Data API | Mandatory | $0 | Have (Viewer) | Working [V] |
| Model API (Anthropic) | Mandatory for production quality | ≈ $1–1.50 a month | API key in `secrets/` | Needs approval; benchmark first |
| Bing Webmaster API (keyword stats, site data) | High value | $0 | Site verification + API key | Needs verification (import from Search Console) |
| Stack Exchange API | High value | $0 | Free app key | To register |
| BLS API v2, O*NET Web Services, USAJOBS API | Optional | $0 | Free keys; O*NET needs organisation registration and attribution | To register; decide whose name |
| Vendor RSS and release notes, CISA, NIST | High value | $0 | None | Allow-listed |
| Wikimedia pageviews | Optional | $0 | None; User-Agent required | — |
| DataForSEO | Optional, after 8 weeks | $50 minimum prepay | Login | Not requested now |
| Google Trends API | Optional | $0 | Alpha application | Apply |

---

## 18. Performance monitoring and attribution

**Measurable in Phase 2a without touching the website [V: dimensions exist in our GA4 data]:**

| Metric | Source |
|---|---|
| Impressions, clicks, CTR, position per URL, US only | Search Console (once granted) |
| Index status | URL Inspection, day 3 and day 10 |
| Engaged sessions, engagement time, 90% scroll (the `scroll` event fires already: 285 in 90 days) | GA4 per blog URL |
| AI-assistant referrals | GA4 "AI Assistant" channel and `chatgpt.com`, `gemini.google.com` sources |
| **Blog → course-page visits** | GA4 `pageReferrer` containing `/blog-details/` on `/course/` pages |
| **Enquiries after a blog landing** | GA4 `form_submit` in sessions whose landing page is a blog post |
| Cluster performance | Sum of the above per pillar |
| Freshness | Days since update vs decline |

**Needs the Wave 3 tracking snippet** (approved, goes live with the end deploy): `intent_click` (demo, enquire,
WhatsApp) and `blog_read` as a defined event.

**Learning loop:**
- monthly score calibration (§7);
- slot experiment (§11);
- decay detection, which creates refresh tickets.

**Targets:** none until 8 weeks of baseline exist. Bot-inflated raw sessions are never used.

---

## 19. Security audit and remediation status

### 19.1 Fixed and retested today (local, not committed)

| Severity | Finding | Fix | Tests |
|---|---|---|---|
| Medium | Approved posts published immediately | `run_after = scheduled_for` | 2 |
| Medium | No guard re-check at publish | Re-check, refuse, audit, alert | 2 |
| **Medium** | **A link to an on-hold, inactive or unknown course page passed the guard** (e.g. `/course/cyber-security`) | Every cyberascent.com `/course/<slug>` link (absolute or relative) must resolve to a REVIEW course; other sites' `/course/` paths ignored | 7 |
| Low | Name variants bypassed the on-hold check ("Cyber-Security", non-breaking space) | Spaces, hyphens and dashes interchangeable; names matched in prose, not inside URLs | 2 |
| **Medium** | **Banned-claim regexes could hang every check** (catastrophic backtracking; no time limit in Python `re`) | Loader refuses back-references, nested unbounded repetition and patterns over 400 characters; the 11 real patterns pass | 6 |
| Low | An invalid stored pattern silently weakened to a literal match | Fails closed with a note | 1 |
| **Medium** | **Ollama silently truncated prompts** (measured: ~14k tokens cut to ~2k, no error); sources would vanish from briefs | `num_ctx` set; too-long prompts refused, not retried | 2 |
| **Medium** | **No spend cap set, so a paid model would run unlimited** | Priced calls refused without a module cap; alert raised | 2 |

**Result:** 166 tests pass (20 new); lint at the 82 findings that were already there. Recorded in `CLAUDE.md`.

### 19.2 Confirmed, not fixed (needs a design decision)

- **Over-blocking of generic course names.** On-hold or inactive course names include generic technology terms:
  "Cyber Security", "Microsoft Fabric", "AngularJS", "Adobe Analytics", "MLOps Engineer". Any article mentioning
  them fails the guard, for example a Power BI article that mentions Microsoft Fabric.
  - **[Rec]** The package declares promoted courses **by ID** (must be REVIEW), and links are checked as now.
  - An admin-approved list marks names that are also generic terms; for those, a mention becomes a reviewer
    warning instead of a block.
  - This changes guard behaviour, so it needs your approval.
- **Login lockout is per account only.** Repeated failures lock the real user out, a nuisance denial of service.
  Add per-IP throttling before the portal is exposed beyond localhost.
- **The database user is a superuser** and could disable the audit trigger. In production, use a separate
  application role without DDL rights; migrations run under the owner role.

### 19.3 TOTP secret encryption: plan (needs approval)

Secrets are stored in plain text today (1 enrolled user) [V].

| Concern | Plan |
|---|---|
| Method | AES-256-GCM with the user ID as associated data, so a secret can't be swapped between rows. Uses `cryptography`, already installed via `google-auth`, but becomes a **direct dependency** (rule 9) |
| Key storage | A key file under `secrets/` (mounted read-only), never in the database, Git or logs. Production: the host's secret store |
| Migration | Alembic data migration encrypts existing secrets (prefix `v1:`); downgrade decrypts; tested on a scratch DB |
| Recovery | If the key is lost, users re-enrol 2FA with an admin CLI `reset-2fa EMAIL` (audited). Key backup held in the client's password manager |
| Rotation | Key IDs in the ciphertext prefix; add a new key, re-encrypt with a CLI command, then retire the old one |

### 19.4 Controls the agent must ship with (acceptance criteria in §22)

| Risk | Control |
|---|---|
| Prompt injection from fetched pages | Allow-listed domains only; HTML stripped to text; excerpts wrapped as quoted data; the model has **no tools, URLs or publish rights**; structured outputs validated in code; a guard and a human follow |
| SSRF | HTTPS only, public-IP check with pinned resolution, no redirects off the allow-list, size and time caps (same pattern as the website's image pull) |
| Generated-content XSS | The model writes Markdown; the platform renders with `markdown-it-py` (HTML disabled) and sanitises with `nh3`; the website sanitises again |
| Unsafe links | HTTPS, resolves with 200, no IP hosts or shorteners, domain blocklist; re-checked at publish |
| Approval bypass and tampering | Hash binding, frozen versions, publish only by job after re-checks (built) |
| Duplicate publishing | Business keys, `external_ref`, lock (built) |
| Credential exposure | Keys in `secrets/` and env only; separate keys per environment; never in prompts or logs |
| API abuse | Collector rate limits and per-run fetch caps; website API rate-limited by key (built) |
| Model consumption | Caps (built, now fail-closed), per-article ceiling, no automatic escalation |
| Local model endpoint | Ollama on 127.0.0.1 only [V]; never exposed; pin the Ollama version; pull models from the official library and record digests |
| Hosted-model data leakage | Prompts contain only public excerpts and public course facts. Never `review_notes`, users, leads or analytics. Enforced in the brief builder and tested. Paid tiers only (Gemini's free tier uses content for training) |
| Supply chain | `uv.lock` with hashes; `pip-audit` on each change; new dependencies only with approval |
| Copyright and licensing | Short attributed quotes only; similarity check against sources; Stack Exchange CC BY-SA attribution; O*NET attribution; images owned |
| Sensitive business data | KB internal fields excluded from prompts (test) |
| Audit integrity | Append-only trigger (verified); non-owner app role in production |

### 19.5 Phase 2A audit (9 Dec, after implementation; both repositories)

Fresh review of everything Phase 2A added, with tests run after each fix. Full table:
`docs/phase-2a-completion-report.md` §10.

**Remediated in this audit [V]:**

| Finding | Fix | Test |
|---|---|---|
| A website preview of a post that is live would have **taken it offline** (the API's draft save always sets draft) | Preview refuses live items and items the website reports as published | `test_preview_drafts_on_the_site_and_never_touches_a_live_post` |
| Regenerate double click queued **two** regenerations | Refused while one is queued or running | `test_regenerate_makes_a_new_pending_version` |
| A Regenerate click during drafting **hung the request** for the whole generation (the job holds the topic row) | `NOWAIT` lock, clear message | code review; same test file |
| The test suite could **unload models on the developer's real Ollama** (residency ran unpatched in one old test) | Autouse fixture: tests never reach a real Ollama | full suite |
| **Memory exhaustion**: Docker Desktop stopped during generation (12–16% free, ~21 GB swap) | One model resident at a time, a memory budget, release after each job; resume from checkpoint | `test_one_local_model_resident_at_a_time`, `test_failed_attempt_resumes_from_the_checkpoint` |
| Model-written citation variants (`[[S1]]`, `[]`, `[SOURCE S3]`) reached the article | `fix_citations` at write time and again after repair | `test_citation_variants_are_normalised` |

**Verified controls [V] (tests or live run):**
- **Access:** sign-in with 2FA, encrypted TOTP, per-address throttling, role checks on every new route (preview and
  regenerate need decide rights and CSRF).
- **Database:** least-privilege database role; append-only audit.
- **Approval integrity:** approval bound to version, hash and time; a new version invalidates the approval.
- **Publishing:** publish only by the job at the approved time; duplicate publishing prevented by business keys and
  `external_ref`.
- **Prompt injection:** the fixture is checked against every prompt, including the planner's evidence map and the
  repair context.
- **SSRF:** 21 tests. Discovery stays on the seed's host and documentation section, refuses query strings,
  credentials and plain HTTP, and honours robots.txt.
- **Rendering and links:** XSS allow-list renderer; links limited to fetched sources or cleared course pages.
- **Secrets:** none in images, logs or prompts; `review_notes` never reaches a model.
- **Spend:** caps enforced before every call.
- **Context:** truncation refused on input and detected on output.
- **Dependencies:** `pip-audit` clean. No dependencies added in the 9 Dec work.
- **Website:** 54/54 API checks.

**Unresolved risks (accepted for development, listed for production):**
- **Ollama has no authentication.** It listens on 127.0.0.1 only, so any local process can use it. Production:
  never expose it; firewall the host.
- **One generation is one long database transaction** (15–30 minutes) holding its topic row. Safe with one worker.
  Production: commit per stage if more workers are added.
- **The verifier is an 8B local model:** 0 false passes on 24 labelled sentences is a small sample, not a proof.
  Gate 2 review stays the final control.
- **Untrusted vendor pages.** A compromised vendor page could carry hostile text. It is quoted data, checked
  sentence by sentence, and reviewed by a person.
- **Website media endpoint** stores image bytes as received (type and size checked; low).
- **Hardware:** a 16 GB Mac running Docker (8 GB VM), a 6 GB model and desktop apps swaps heavily. Production needs
  a host with ≥ 24 GB, or a hosted model (approval needed).

**Production-only requirements:**
- the live-publish flags and the client's written approval;
- production API keys and their storage;
- the Imunify360 whitelist;
- a verified backup;
- TLS and a secret store;
- firewalling of the model host.

---

## 20. Client dependency matrix

| Input (from v1) | Classification | Note |
|---|---|---|
| Search Console grant for the service account | **Mandatory for initial operation** | One owner action (§4) |
| Production deploy approval (API + CR-001) | **Mandatory before production** | Written approval + backup |
| Imunify360 whitelist of the platform IP | **Mandatory before production** | On the deploy checklist |
| Bing Webmaster verification | **Can be independently obtained** | We can do it if given verification rights; it imports from Search Console |
| API registrations (Stack Exchange, BLS, O*NET, USAJOBS) | **Can be independently obtained** | Decide whose name (CyberAscent or Infihive) |
| Course facts | **Already available** | 165 usable courses in the KB |
| Top 10–20 priority courses | **Optional quality enhancement** | The agent ranks by real demand without it |
| Duration and audience for priority courses | **Optional** (needed for Course structured data later) | Articles never state missing facts |
| Named trainers with bios | **Optional quality enhancement** | Organisational authorship works without them |
| Monthly expert interview | **Optional quality enhancement** | — |
| Anonymised counselling questions | **Optional quality enhancement** | — |
| Article ideas, research, metadata, schedules, publishing | **No longer necessary** | All automated |
| Course 60 text, 61/63/90 overlap | **Optional** | Those courses aren't promoted until confirmed |

---

## 21. Implementation phases

**Phase 2a: core agent** (local and test bench).

**Milestones:**
- **By 13 Dec, vertical slice:** connector, Gate 1, brief → draft → claim check, guard, package page with a
  schedule editor, scheduled publish, verification and unpublish, all on the local model.
- **By about 22 Dec, the rest of 2a:**
  - collectors: Search Console when granted, GA4, Bing keyword stats, Stack Exchange, RSS, competitor sitemaps;
  - scoring with confidence;
  - SEO and link validators;
  - Markdown rendering and sanitising;
  - featured image + 3 diagram templates;
  - first-person check;
  - per-model routing, per-article ceiling and fail-closed budget pause;
  - per-URL performance collector;
  - DST and missed-window handling;
  - measure the free local write → check → repair loop on the §15 suite (decides how much drafting must be
    hosted).

**Phase 2b (January):**
- refresh lane (after the "adopt legacy post" website change);
- hosted model in production (after the benchmark);
- monthly calibration;
- Bing AI Performance review (manual);
- optional DataForSEO.

**Phase 3 (with Wave 3):** tracking events, full funnel attribution.

---

## 22. Acceptance criteria

**Revision of 9 Dec (afternoon):** the marketing revision's acceptance is in `docs/phase-2a-final-editorial-report.md`
§12 and §16. The criteria below still hold; the generation path they were first measured on is now the legacy
`sections` mode.

Status 9 Dec. **[x]** = met, with the evidence named; **[~]** = partly met; **[ ]** = open. "Test" means an
automated test with fakes (simulated); "live run" means the real local models and the PHP test bench.

**Functional:**
- [x] A full cycle on the test bench: topic → Gate 1 → package → Gate 2 with an edited slot → published at the slot
  → verified → unpublished. Live run (`e2e.py`, 8 Dec), local test bench only. The DST case is a test
  (`test_next_slot_is_nine_eastern_across_dst`), not a live run.
- [x] No package reaches Gate 2 with a guard failure, an unsupported material claim, a number absent from cited
  sources, or a broken or non-HTTPS link. Tests with planted defects: `test_unsupported_number_removed_and_only_failing_sentences_repaired`,
  `test_price_outside_checked_prose_blocks_the_package`, `test_model_cannot_add_links_prices_or_courses`, `test_link_checks`.
- [x] Product claims cite a vendor source; demand sources can't validate product claims
  (`test_product_claim_needs_a_vendor_source`, added 9 Dec).
- [x] Repairs regenerate only the failing sentence, a narrower unit than the section the criterion asked for
  (`test_unsupported_number_removed_and_only_failing_sentences_repaired` asserts one repair call and nothing else touched).
- [x] Images: alt text present, dimensions set, under 200 KB, every diagram label appears in the article
  (`test_featured_image`, `test_diagrams`, `test_diagram_keeps_only_labels_in_the_article`).
- [~] Scheduling: conflicts refused with the next slot offered (`test_reschedule_rules`); missed-window behaviour
  (`test_missed_window_goes_back_to_a_person`). Duplicate publishing is prevented by unique business keys, `SKIP LOCKED`
  and `external_ref` (`test_same_content_twice_is_idempotent`). There is **no test with two concurrent workers**.
- [x] Every topic card shows score components and a confidence badge; no card claims Google search volume
  (`test_topics_page_shows_cards_and_sources`).
- [x] Review time per package is recorded (`test_approve_records_review_time`).
- [x] *Added in Phase 2A:* rendered preview on the website test bench, never touching a live post
  (`test_preview_drafts_on_the_site_and_never_touches_a_live_post`; live run 9 Dec); Regenerate at Gate 2
  (`test_regenerate_makes_a_new_pending_version`); one model resident and checkpoint resume
  (`test_one_local_model_resident_at_a_time`, `test_failed_attempt_resumes_from_the_checkpoint`; the live resume
  after the Docker crash, job 14).
- [~] *Added in Phase 2A:* editorial quality of real packages. Measured on 4 real topics (5 runs) (completion report §6). Safe
  to review; still needs a person's edit before publishing (see the report's readiness section).

**Security:**
- [x] SSRF tests: private IPs, redirects, DNS rebinding (resolution pinned), oversize and slow responses are refused
  (`tests/test_net.py`, 21 tests); discovery stays on the seed's host and section (`test_page_links_keep_same_host_https_only`).
- [x] A prompt-injection fixture in a source can't add links, change the course or alter the schedule
  (`test_injected_text_stays_inside_source_blocks`, `test_model_cannot_add_links_prices_or_courses`).
- [x] XSS fixtures in model output are neutralised in the preview and in the payload sent to the website
  (`test_render_neutralises_markup_and_unsafe_urls`; the website sanitises again, `local/test_api.py`).
- [x] Spend: cap reached → generation paused, alert raised, publishing of approved items continues; no automatic model
  escalation (`test_monthly_ceiling_pauses_the_job_until_next_month`, `test_unpriced_or_hosted_models_are_not_called`).
- [x] Prompts never contain `review_notes` or user data (`test_internal_review_notes_never_reach_a_prompt`).
- [x] `pip-audit` clean. The five dependencies put to approval in §23 (`markdown-it-py`, `nh3`, `pillow`, `feedparser`,
  `cryptography`) are pinned in `uv.lock`; nothing was added after that, including in the 9 Dec quality work.

---

## 23. Decisions and approvals needed

**From you:**
1. **Approve Phase 2a implementation** as scoped in §21.
2. **Approve dependencies:**
   - `markdown-it-py` + `nh3` (safe rendering);
   - `Pillow` (images);
   - `feedparser` (RSS);
   - `cryptography` as a direct dependency, only if the TOTP plan is approved.
3. **Approve a hosted benchmark:** at most **$3** on Claude Haiku 5.5 and Sonnet 5.5, run on the §15 suite. You
   create the API key (`ant auth login`, or an API key in `secrets/`); I never handle it in chat.
4. **Approve local model downloads for testing:** two models of about 5–9 GB, tags confirmed first.
5. **TOTP encryption plan** (§19.3).
6. **Guard change for generic course names** (§19.2).
7. **Spend caps:** blog $5/month equivalent, $0.50 per article.
8. **Cadence:** start at 1 post a week, then 2 a week after 4 weeks if review time is ≤ 20 minutes per package.
9. **Salary figures:** allow `$` amounts only inside an attributed BLS or O*NET statistic, or keep them blocked.
10. **Early deploy** of the API + CR-001: ask the client, or keep the test bench until the end.

**From the property owner or client:**
11. Search Console grant (§4).
12. Approval for the two small website changes in §12 (adopt legacy post; publisher casing).
13. Bing Webmaster verification rights, and whose name to use for API registrations.

---

## 24. Final recommendation

Build Phase 2a now on the local model: the full approval-and-publish cycle, autonomous research with labelled
confidence, organisational authorship, code-rendered visuals and strict factual gates.

In parallel:
- get the Search Console grant (minutes for the owner, and it unlocks the most valuable data);
- run the capped hosted benchmark to choose the production writer.

On the evidence so far, the hybrid route (Claude Haiku 5.5 for routine steps, Sonnet 5.5 for drafting unless Haiku
passes) gives publication quality for about $1–1.50 a month. That is a small share of any multi-agent budget, and
reviewer time, not tokens, is the cost to manage.

Start at one post a week. Measure engaged sessions, course click-through and review minutes, and only then scale.

---

## 25. References

- Google, *Creating helpful, reliable, people-first content* (Who, How, Why): <https://developers.google.com/search/docs/fundamentals/creating-helpful-content>
- Google, *Using generative AI content*: <https://developers.google.com/search/docs/fundamentals/using-gen-ai-content>
- Google, *AI features and your website*: <https://developers.google.com/search/docs/appearance/ai-features>
- Google, *Managing owners, users, and permissions* (Search Console): <https://support.google.com/webmasters/answer/7687615>
- Google Trends API (alpha): <https://developers.google.com/search/apis/trends>
- Gemini API additional terms (unpaid vs paid data use): <https://ai.google.dev/gemini-api/terms>
- Gemini API pricing: <https://ai.google.dev/gemini-api/docs/pricing>
- Anthropic model reference and pricing (Haiku 5.5, Sonnet 5.5, Opus 5.5): <https://platform.claude.com/docs/en/about-claude/pricing>
- Anthropic commercial terms (no training on customer content): <https://www.anthropic.com/legal/commercial-terms>
- Microsoft, Bing Search API retirement (11 Aug 2025): <https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement>
- Anthropic batch processing (50% price, ZDR not eligible): <https://platform.claude.com/docs/en/build-with-claude/batch-processing>
- DeepSeek pricing (official page; third-party reports conflict): <https://api-docs.deepseek.com/quick_start/pricing>
- Hetzner price adjustment (GEX44): <https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/>
- Bing Webmaster API: <https://www.bing.com/webmaster/api/>; GetKeywordStats (third-party reference): <https://bing-webmaster-api.analyticsedge.com/getkeywordstats/>
- Indeed Hiring Lab data (CC BY 4.0 on GitHub; FRED says pre-approval required): <https://github.com/hiring-lab/job_postings_tracker>, <https://fred.stlouisfed.org/release?rid=476>
- BLS, Information Security Analysts: <https://www.bls.gov/ooh/computer-and-information-technology/information-security-analysts.htm>
- ISC2 2025 Workforce Study: <https://www.isc2.org/insights/2025/12/2025-isc2-cybersecurity-workforce-study>
- O*NET Web Services terms: <https://services.onetcenter.org/terms>; USAJOBS API: <https://developer.usajobs.gov/>
- DataForSEO pricing: <https://dataforseo.com/keyword-planner-api>
- Local model guides for 16 GB Macs (third-party, used only to shortlist candidates): <https://modelfit.io/blog/best-llm-for-16gb-mac/>, <https://www.morphllm.com/best-ollama-models>
- Competitor pages analysed: <https://mindmajix.com/sailpoint-tutorial>, <https://www.acte.in/tosca-vs-selenium-article>, <https://www.igmguru.com/blog/sailpoint-tutorial>
- Vendor sources used in benchmark fixtures: Oracle Xstore training mode <https://docs.oracle.com/en/industries/retail/retail-xstore-point-of-service/22.0/rpxmg/training-mode.htm>; SailPoint developer community <https://developer.sailpoint.com/discuss/t/can-anyone-help-me-to-learn-sailpoint-iiq/223298>; NICE Actimize University 2026 catalog <https://resources.niceactimize.com/wp-content/uploads/2026/05/2026-Actimize-University-Course-Catalog.pdf>; ISACA data governance analyst <https://www.isaca.org/career-center/career-journey/data-governance/data-governance-analyst>
