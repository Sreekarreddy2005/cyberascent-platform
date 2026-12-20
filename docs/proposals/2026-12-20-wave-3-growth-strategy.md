# Wave 3 — Search, AI visibility and growth strategy for CyberAscent

**Status:** proposal for review. No Wave 3 feature has been built; nothing changed on the live site.
**Date:** 20 December 2026 · **Basis:** live read-only checks on 20 Dec, Search Console and GA4 (last 90 days,
19 Sep–17 Dec 2026), the course catalogue, the platform code, public research (references at the end).

Legend used in every table:
- **Class:** E = Essential · H = High-value enhancement · O = Optional · X = Experimental · N = Not recommended
- **Status:** ✓ implemented · ◐ partly implemented · ✗ missing · ⧗ depends on an external integration or approval
- **Evidence:** *Verified* = measured or read from an official source · *Indicative* = third-party or small sample ·
  *Estimate* = our judgement

---

## 1. Executive summary

**Where CyberAscent stands (verified):**
- **US organic search is effectively zero.** 90 days: 5,952 US impressions, **1 click**. Non-branded US queries:
  **0 clicks**. Of 1,136 non-branded US queries, 1,010 rank below position 20; only one query with 20+ impressions
  is in reach of page one ("oracle xstore pos training", position 18).
- **125 course pages are seen by Google but nobody clicks them.** Average positions 40–65.
- **Conversions are not measured.** GA4 recorded 56 form submissions and **0 key events**. 67% of sessions are
  "Direct" with 13% engagement (likely bots or untagged traffic), so headline traffic overstates real interest.
- **What little works is niche.** Organic visits and form starts come from enterprise niches: Power BI Embedded,
  Oracle Xstore, NICE Actimize, Ab Initio, Collibra, accelQ, Tosca. Broad terms ("tableau training", "aws devops
  course") sit at position 55–65 against vendors, Coursera/Udemy and large providers.
- **Bing matters:** 87 of 247 organic sessions (35%). **AI assistants already send visits:** ChatGPT 45 and
  Perplexity 2 sessions in 90 days.
- **No off-site brand footprint was found:** no reviews and no credible third-party coverage. One directory listing
  ("Cyber Ascent Learning Solutions", CompTIA A+, Dover DE) may describe a different entity.
- **The live site has changed since our 2 Dec snapshot.** Someone added Course and Organization structured data,
  new course titles and redirects. Our deploy package (`Main.php`, `header.php`, `sitemap.php`) would overwrite that
  work. This must be reconciled before any deployment.

**What prevents CyberAscent from competing:**
- weak relevance signals (generic, duplicated titles and descriptions);
- duplicate course URLs;
- thin course facts (duration is known for 1 of 165 courses);
- no authority or reviews;
- no measured conversions;
- and, above all, **nothing we build reaches the live site until production is authorised.**

**Recommendation:** a *niche-first, evidence-led* growth system. Pick the 5–7 course families where demand
exists, vendors leave individual learners under-served and competitors are beatable. Then do six things:
1. fix measurement and technical foundations first;
2. rewrite course-page relevance for those families;
3. feed the blog agent with cluster topics;
4. earn a small number of genuine authority signals;
5. track AI visibility monthly with a cheap, documented panel;
6. measure every approved change.

All of it is built into the existing portal, approvals, jobs and gateway. Recurring paid spend: **$0** in the
minimum scenario and **about $10–25/month** in the recommended one (§17), subject to your approval.

**Decisions needed:** §24 (4 from you, 9 from the client). The most important is asking the client for an **early, phased
production approval** for low-risk metadata changes. Without it, the strategy cannot produce any live result.

---

## 2. Evaluation of my original five-step proposal

| Step (16 Dec) | Verdict | What changes |
|---|---|---|
| 1. Measure first | Right, incomplete | Add conversion measurement (key events, funnel), bot filtering, Bing, live-site drift detection. AI check **monthly**, not weekly: answers vary run to run and weekly adds cost, not signal |
| 2. Fix foundations | Right | Rank fixes by impact. Structured data was over-sold: Google retired the Course info rich result (Sept 2025) and FAQ rich results (May 2026). Keep markup as machine-readable facts only |
| 3. Answer-first content | Right | Content must follow a keyword-to-page map, so the blog supports course pages instead of competing with them |
| 4. Hub page per subject | **Changed** | Not per subject. Only where a distinct search need and enough courses or content exist (2–4 hubs, not 30). A hub per technology risks Google's scaled-content and doorway policies |
| 5. Weekly learning | Right | Extend the blog learning loop to course pages and SEO changes |
| *Missing* | — | Competitor and keyword research, niche prioritisation, off-page authority, conversion optimisation, live-site drift, the production-approval blocker, cost scenarios |

---

## 3. Current website and business assessment

**Offer (verified, catalogue):**
- 165 active (REVIEW) courses, all "online, live instructor-led", with a CyberAscent completion certificate.
- Strongest categories: ERP/SAP (20), BI (15), Big Data (12), Cloud (12), databases (20), QA/testing (12),
  Microsoft (11), Salesforce/CRM (9).
- Facts held: name, category, mode and an outcomes excerpt for all 165. Duration for 1, audience for 20,
  prerequisites for 0.

**Positioning:**
- The name "Cyber Ascent" reads as cybersecurity, but the catalogue is broad enterprise IT. The live
  Organization markup says "EducationalOrganization" with a Dover, Delaware address.
- Search engines and AI assistants build an entity from consistent signals. A clear one-line positioning, decided
  by the client, is a prerequisite for entity work.

**Customer segments (estimate, to confirm with the client):**
1. US IT professionals moving into a specific enterprise platform (SAP, Salesforce, Workday, Actimize, Xstore,
   Guidewire, Pega).
2. Career switchers into testing, data and cloud roles.
3. Small corporate teams needing a niche tool trained live.

Pain points from the competitor and vendor evidence:
- official vendor training is often **restricted to customers and partners**: Actimize University "for current,
  approved clients, partners and employees only"; Oracle Xstore paths aimed at partners;
- prices and schedules are opaque;
- there are few live options in US time zones.

**Acquisition journey today (verified, GA4, 90 days):**
- 1,339 sessions; 26% engaged.
- Organic 247 (Google 157, Bing 87), social 99, AI assistants 36–47, referral 20.
- Forms: 225 starts, 56 submits. The home page has 118 starts and 30 submits. Course pages have form starts but
  few submits: friction worth investigating.
- `form_submit` is not a key event, so GA4 reports 0 conversions.

**Content:** blog posts barely register (2 URLs, 12 US impressions). Course pages carry the site's search
presence. Live course pages mix strong and weak titles (Actimize: specific; Tableau: generic description).

---

## 4. US market research findings

Checked with a general web search tool (US region). These are **indicative, not Google US rankings**: no search
volumes were bought or estimated.

| Finding | Evidence |
|---|---|
| Vendor academies dominate broad and certification queries | Trailhead Academy (Commerce Cloud), Workday Education, Collibra University, Oracle University appear first |
| Vendor training is gated for niche enterprise tools | Actimize University is client/partner-only; Xstore paths require a partner environment |
| The third-party live-training market is crowded but low-trust | igmGuru, MindMajix, HKR, Multisoft, Koenig, ACTE/Learnovita, GoLogica, SpringPeople, IntelliMindz, Sulekha (marketplace), Edstellar (corporate) recur across niches; pages are template-driven, often show stale batch dates, few verifiable reviews |
| MOOCs cover mainstream tools | Udemy and Coursera for Tableau, Commerce Cloud basics, Workday overview |
| AI assistants already refer visitors | 45 ChatGPT and 2 Perplexity sessions to cyberascent.com in 90 days |

**Implication:** CyberAscent can rarely beat vendors or MOOCs on broad terms. It *can* compete where:
- the vendor gates training;
- learners need live, instructor-led help in US hours;
- third-party pages are generic.

That is the niche-first strategy.

---

## 5. Competitor intelligence and gap analysis

**Competitor tiers** (verified presence in results; traffic and authority not measured):

| Tier | Who | Competes on | Beatable? |
|---|---|---|---|
| A — direct | igmGuru, MindMajix, HKR Trainings, Multisoft, Koenig, ACTE, GoLogica | Same niche "X training online" queries | **Yes, on quality and specificity** |
| B — vendor | Trailhead Academy, Workday, Collibra, Oracle, NICE | Official, certification | No: complement them ("prepare for…", "after your vendor course…") |
| C — marketplaces/MOOCs | Udemy, Coursera, DataCamp, Sulekha | Breadth, reviews, price | No on broad terms; yes on live niche |
| D — corporate | Edstellar, Koenig corporate | Team training | Partly (corporate segment) |

**Example competitor page anatomy** (igmGuru Actimize, read 20 Dec):
- stated duration (25 h), 10-lesson syllabus;
- **dated upcoming batches**, "small batches";
- demo CTA, enquiry form, **US toll-free number**, related courses;
- certificate claim, "100% job assistance", alumni logos;
- price shown, **no FAQs, no visible reviews, no named trainers**.

**Gaps CyberAscent can close without inventing anything:**

| Gap | How |
|---|---|
| Course facts (duration, schedule, prerequisites, audience) | Client supplies for priority courses only (§24) |
| Specific, honest course copy | Titles and descriptions that match the query ("NICE Actimize training online: AML, SAM, RCM; live, US hours") |
| Answers learners need | FAQ-style sections answering real questions (who it's for, prerequisites, vendor exam relationship). No rich result is promised |
| Trust | Named trainers *if* the client can verify credentials; genuine reviews; consistent entity data |
| Internal linking | Blog explainer → course page → related courses (blog agent already links to course pages) |

Unverified (needs a data source, §16): competitor backlink counts, organic traffic and keyword volumes.

---

## 6. Keyword and commercial search opportunity strategy

**Method** (deterministic, cheap):
1. **Seed universe** from the catalogue: course name × modifiers (training, course, online, certification,
   tutorial, jobs, vs, how to learn).
2. **Demand evidence:** Search Console impressions (verified, free). Bing keyword stats (free, after
   verification). Optional DataForSEO volumes and Google top-10 snapshots (paid, ~$0.06 per 1,000 keywords;
   §16).
3. **Intent classes:** transactional ("training online"), commercial ("best", "vs", "certification"),
   informational ("what is", "how to"), career ("jobs", "salary": salary only as attributed official statistics
   per the existing rule).
4. **Score** (§13) and **map** each query to one page type:

| Intent | Page | Owner |
|---|---|---|
| "X training / course online" | Existing course page | SEO agent (metadata and copy proposals) |
| "X certification", "how to become X" | Blog guide linking to the course | Blog agent (existing) |
| "X vs Y", "X tutorial", "what is X" | Blog explainer | Blog agent |
| Family-level ("SAP finance training") | Hub page, only where ≥ 4 courses and a distinct query exist | SEO agent proposal, needs website approval |

5. **Cannibalisation guard:** one primary query per URL. Duplicate course URLs are consolidated through an
   approved redirect plan (Actimize has 4 URL variants, Ab Initio 4; some already redirect live).

**Tier-1 families (evidence today; to be re-scored after volume data):**

| Family | Evidence (90 days) | Why winnable |
|---|---|---|
| NICE Actimize / AML | Organic landings; most course form starts across 4 URLs; 88 US impressions | Vendor training gated; competitors generic |
| Oracle Xstore POS | Only query near page one (pos 18); 20 organic sessions; 5 form starts | Vendor training partner-oriented |
| Ab Initio / ETL | 14 form starts on one URL (highest course); 80 US impressions | Few credible providers |
| Power BI Embedded | Top organic landing (64 sessions) | Specific developer niche |
| Collibra / data governance | Organic landings, form starts | Growing governance demand (indicative) |
| Test automation (Tosca, accelQ, SDET) | Form starts, impressions | Tool-specific live training |
| Salesforce Commerce Cloud / Lightning | 150–186 US impressions, pos 41–46 | Trailhead dominates certification; live dev training less so |

**Tier 3 (do not chase now):** Tableau, AWS DevOps, Hadoop, SharePoint broad terms. High impressions but
positions 55–65 against vendors and MOOCs.

---

## 7. Technical SEO plan (ranked by impact; live behaviour checked 20 Dec)

| # | Issue (verified unless marked) | Impact | Fix | Class |
|---|---|---|---|---|
| T1 | **Live site differs from our snapshot** (new JSON-LD, titles, redirects, header) | Deploy would overwrite others' work | Re-snapshot live files (read-only), three-way merge, drift check before deploy | E |
| T2 | Generic duplicated title "Best Online IT Training in Delaware, Washington, California" on home, blog, all-courses, pricing | Weak relevance; state-name stuffing pattern | Distinct titles per page type | E |
| T3 | Generic meta description reused on many course pages (e.g. Tableau) | Low CTR, weak snippet | Specific descriptions from verified course facts | E |
| T4 | Duplicate course URLs (Actimize ×4, Ab Initio ×4 seen in GA4) | Split signals, cannibalisation | Approved 301 plan (some exist), canonical, sitemap clean-up | E |
| T5 | Blog posts missing from live `sitemap.xml`; no `lastmod` | Slower discovery | Our sitemap change (built) after merge; add `lastmod` | E |
| T6 | `/index.php/Courses` indexable ("Your cart Is Empty", canonical → `/Courses`) | Thin duplicate | noindex or redirect (approval) | H |
| T7 | Course JSON-LD description = "Introduction"; two H1s on some course pages | Poor machine-readable facts | Real description; single H1 | H |
| T8 | Server response 1.1–3.8 s (measured from India, not the US); `Cache-Control: no-store` on all pages (session autoloaded) | Slower crawl and UX | Measure from US (PageSpeed API key); then host page cache for anonymous pages (needs maintainer and approval) | H |
| T9 | Crawler access through Imunify360 (challenges machine requests) | Could block Bingbot or AI search bots | Verify in Search Console crawl stats and Bing; whitelist verified bots | E |
| T10 | Images without alt (1 of 4 on Tableau page), heading hierarchy | Minor | Batch fixes via template | O |
| T11 | Core Web Vitals field data | Unknown: likely too little traffic for CrUX | Lab data via PageSpeed API; field later | H |

Not recommended: changing URLs for keyword reasons, chasing audit-tool scores, `llms.txt` (§10).

---

## 8. Course-page and content architecture strategy

**Course pages** (Tier-1 families first, about 25 pages):
- **Possible now from verified data:**
  - specific title and meta description;
  - a single clear H1;
  - "who it's for" and outcomes from the catalogue excerpt;
  - links to related courses and articles;
  - a consistent enquiry, demo and advisor-call CTA (price questions go to the advisor, as now);
  - JSON-LD description from real text.
- **Needs client facts** (one consolidated request, §24): duration, schedule or batch cadence, prerequisites,
  audience, trainer credentials, lab or tool access.
- **Never:** invented outcomes, placement claims, prices, or removing existing course content (client decision).
  Existing guarantee wording stays (client decision); agents do not reuse it.

**Clusters** (each item is approved like any other change):

| Cluster | Course pages | Supporting content (blog agent) | Hub? |
|---|---|---|---|
| Financial crime tech (Actimize, AML) | 1 (after URL consolidation) | "What is NICE Actimize", "Actimize SAM vs RCM", "AML analyst skills" | No (too few courses) |
| Retail POS (Xstore) | 2 | "Xstore architecture", "Xstore developer role" | No |
| ETL and data governance (Ab Initio, Informatica, DataStage, Collibra, ODI) | 6 | Tool comparisons, governance roles | **Yes, if demand confirms** |
| Test automation (Tosca, accelQ, Selenium ×4, SDET, API testing) | 9 | Codeless vs coded, framework guides | **Yes** |
| SAP Finance (FICO, S/4HANA Finance, FSCM, FICA, Product Costing) | 6 | Module explainers, career paths | **Yes, if demand confirms** |
| Salesforce (Commerce Cloud, Lightning, Admin, Dev, Marketing Cloud, Vlocity) | 8 | Role guides | Later |

**Blog coordination:** the SEO agent writes *candidates* into the existing topic pipeline (a new evidence source
`seo_gap`). The blog agent, Gate 1 and the calendar stay as they are. There is no second content system.

---

## 9. Brand authority and legitimate off-page strategy

| Activity | Automatable? | Class |
|---|---|---|
| Entity consistency (name, address, phone, social profiles identical on site, schema, LinkedIn, directories) | Agent checks; humans update | E |
| LinkedIn Company Page and the profiles in `sameAs` | Human (client) | E |
| Genuine reviews from real learners (post-course email asking for a review on a chosen platform) | Agent drafts; client sends; never incentivised or fake | H |
| Relevant directories and listings (education and training directories, vendor partner directories **only if eligible**) | Agent finds and drafts; human submits | H |
| Original resources that earn links (e.g. "Actimize and AML tool skills map", "SAP finance module guide") | Blog agent writes; approved | H |
| Unlinked brand mentions | Needs a mention source (§16); low volume today | O |
| Digital PR / industry publications | Human relationships | O |
| Competitor backlink gap | Needs backlink data (paid) | O |
| Google Business Profile | Only if eligible (requires a staffed location; the Dover address looks like a registered-agent office: verify) | Check first |
| Buying links, PBNs, link exchanges, fake reviews, community spam, automated outreach | — | **N** |

The agent never sends, posts, submits or creates accounts. It produces drafts that go to the approval queue,
and a human acts on them.

---

## 10. SEO, AEO and GEO strategy (what the evidence supports)

| Technique | Evidence | Verdict |
|---|---|---|
| Indexable, snippet-eligible, crawlable pages; internal links; page experience | Google "AI features and your website": no special optimisation needed for AI Overviews and AI Mode | **E** |
| Unique, useful, people-first content | Google AI optimisation guide; helpful-content guidance | **E** |
| Bing index (powers Copilot; Bing Webmaster Tools now reports Copilot citations) | Bing AI Performance report (public preview Feb 2026) | **E** |
| Allow AI *search* crawlers: OAI-SearchBot, PerplexityBot, Claude-SearchBot | Vendor docs: blocking them removes you from those search answers | **E** (site allows all today; keep) |
| AI *training* crawlers (GPTBot, ClaudeBot, Google-Extended, CCBot) | Separate from search visibility per vendor docs | **Client policy decision**; no visibility effect expected either way |
| User-requested fetchers (ChatGPT-User, Perplexity-User, Claude-User) | robots.txt may not apply | Inform the client; no action |
| Answer-first structure, question headings, tables, cited statistics | GEO paper (KDD 2024): up to 40% visibility gain in a benchmark, 37% on Perplexity; domain-dependent | **X**, already partly in blog templates |
| Organization and Course markup | Course info rich result retired (Sept 2025); markup still machine-readable, no ranking effect | **H** for accuracy only; no visual result promised |
| FAQPage markup for rich results | FAQ rich results retired | **N** for rich results (emit only where real Q&A exists) |
| `llms.txt` | Google says Search does not use it; studies show crawlers rarely request it | **N** (cheap to add later if evidence changes) |
| Brand mentions and citations on third-party sites | Industry correlation studies; plausible, not guaranteed | **H** (via §9) |

Nothing here guarantees featured snippets, rich results or AI citations.

---

## 11. AI visibility measurement methodology

- **Free, real signals (E):**
  - GA4 AI-assistant referrals (chatgpt.com, perplexity.ai, copilot, gemini);
  - Bing Webmaster AI Performance (Copilot and Bing AI citations, after verification);
  - Search Console (AI Overviews and AI Mode traffic is included in its totals, not separable).
- **Question panel (X, small paid):**
  - 40 US learner questions across the Tier-1 families: recommendations ("best online Actimize training for US
    analysts"), comparisons, careers and certifications.
  - Run **monthly**, 3 repetitions each, on 2 engines with web search (OpenAI web search tool, Perplexity Sonar).
  - Record: mentioned, recommended, cited URL, cited competitors, cited sources, model and version, date,
    location setting.
- **Limits stated on the page:**
  - API answers are not the consumer apps; results vary run to run; personalisation is absent.
  - A 40-question panel is a trend indicator, not market share.
- **Cost:** 40 × 3 × 2 = 240 calls a month ≈ $2–4 in search fees plus tokens (verified list prices §16). Under
  $10/month with a hard cap in the gateway.

---

## 12. Conversion optimisation strategy

**Measure first (E):**
- the approved tracking snippet: `course_view`, `intent_click`, `blog_read` plus the three that already arrive;
- campaign tagging standard (UTM) on all agent-published links;
- `form_submit` as a key event. This is a GA4 settings change, and the client asked us to keep settings, so it
  needs the client's OK.

**Privacy (E):**
- no personal data, form contents or query strings with emails in events;
- honour Global Privacy Control (about 12 states require it; California treats it as opt-out of sale/sharing);
- the privacy policy must mention analytics (client and counsel).

**Funnel:** search → landing → engagement → course view → intent click → form start → submit. Reported per Tier-1
family in the portal.

**Likely improvements to propose** (estimate; verify with data):
- a clear above-the-fold CTA on course pages;
- shorter enquiry forms;
- a visible US phone or advisor-call option;
- current "upcoming demos" information (`/upcoming-demos.html` exists);
- blog → course links;
- filtering bot traffic from reporting.

**Experiments:** not yet. 56 submissions in 90 days is too few for A/B tests. Use before/after comparisons with
caveats until volume allows.

---

## 13. Autonomous SEO and growth agent: operating model

One new module, **`app/seo/`**, reusing jobs, gateway, approvals, audit, net and the portal:

```
collect (GSC, GA4, Bing, crawl, PageSpeed, [DataForSEO], [AI panel])
  → detect (rules: technical issues, decliners, striking distance, cannibalisation, conversion drop-off)
  → score (deterministic, §13 formula) → recommend (AI only for wording and synthesis)
  → approval queue (exact change, before/after) → apply (website connector) → verify → measure (28/56 days)
  → learn (reuse the blog learning-loop pattern: lessons need owner acceptance)
```

**Every recommendation stores:**
- page or area;
- issue;
- evidence (with source and date);
- proposed action;
- expected benefit;
- effort;
- risk;
- dependencies;
- measurement method;
- approval requirement;
- rollback.

**Opportunity score (0–100)** = business fit (client priority, family tier) 25 + demand evidence 20 + intent 15
+ winnability (current position, competitor tier) 15 + conversion potential 10 + confidence 10 − effort/risk/cost
penalty. Weights are configurable and audited.

**Buckets:**
- critical fix;
- quick win (metadata on pages already ranking 11–30);
- high-value growth;
- authority (medium term);
- long-term;
- experimental;
- not worth doing.

**Schedule:**

| Daily | Weekly (Mon, ET night) | Monthly | Quarterly |
|---|---|---|---|
| GSC/GA4 incremental pull; 20 key URLs status check; drift check of live templates | Incremental crawl (changed URLs by sitemap/ETag/hash); detect, score, recommend; feed blog topics; measure applied changes | Full crawl (≤ 500 URLs, 1 request / 2 s); AI panel; competitor sitemap diff; SERP snapshot of ~200 tracked queries [paid]; authority opportunity list | Keyword universe refresh; strategy review with the client |

No daily full crawls, no repeated market research, no model calls for deterministic work.

---

## 14. Dashboard integration plan

Extend the existing portal; no new app, login or approval system.

| Page | New or extended | Content |
|---|---|---|
| Search visibility (`/search`) | Extended | US vs all, branded vs non-branded, position distribution, striking-distance list |
| **Site health** | New | Findings by impact, trend, evidence, status |
| **Opportunities** | New | Scored recommendations by bucket and family; send to approval or blog topics |
| **AI visibility** | New | Panel results, AI referrals, Bing citations, with limits shown |
| **Conversions** | New | Funnel per family, key events, bot-filtered |
| **Competitors** | New (monthly) | Tier-A coverage of our families, cited competitors |
| Approvals (`/approvals`) | Extended | New item kind `seo_change` with before/after and rollback |
| Usage (`/usage`) | Extended | Paid API spend alongside model spend, with caps |

Roles: decisions by `marketing_owner` as today. `executive` sees aggregates.

---

## 15. Approval-based execution and rollback

- **Changes the platform may apply (after approval):** course and page **metadata** (title, meta description,
  JSON-LD description, image alt), plus new pages created as drafts. A **new signed website endpoint**
  (HMAC, idempotent by `external_ref`, allow-listed fields only) is a website change: built and tested locally,
  live only with approval.
- **Binding:** approval binds to the exact change (field, old value hash, new value). Editing returns it to
  pending (existing approvals model).
- **Safety:**
  - snapshot of the live value before applying;
  - refuse if the live value no longer matches the snapshot (concurrent change by the maintainer);
  - batch limit (e.g. 10 pages a day);
  - protected fields (URLs, course body, prices, guarantee text never touched);
  - change-freeze switch;
  - verify after apply;
  - one-click rollback to the snapshot.
- **Not reversible, so never automatic:** outreach, directory submissions, third-party posts. These are drafts
  only, and a human acts on them.
- **Separate approval:** URL consolidation (301 plan), hub pages, template or performance changes.

---

## 16. API and tool requirements

Prices are from vendor pages where stated; third-party reports are marked; all to re-check before purchase.

| Service | Purpose | Cost | Limits / conditions | Class | Status |
|---|---|---|---|---|---|
| Google Search Console API | Our queries, pages, positions | Free | Own property only; no competitor or market volumes | E | ✓ |
| GA4 Data API | Traffic, events, funnel | Free | Own property | E | ✓ |
| Bing Webmaster Tools + API | Bing queries, keyword stats, **Copilot citations** | Free | Site verification needed (client: DNS TXT, or import from Search Console by an owner) | E | ◐ collector exists, ⧗ verification |
| PageSpeed Insights API | Lab performance, CrUX when available | Free with API key (anonymous quota was exhausted on 20 Dec) | Key from our Google Cloud project | H | ✗ |
| Own crawler (existing `app/net.py`) | Technical audit | Free | Rate-limited, robots-aware, own site and allow-listed competitors | E | ✗ |
| Competitor sitemaps | Topic coverage of Tier A | Free | robots.txt honoured | H | ✓ (4 competitors) |
| DataForSEO (pay as you go) | US keyword volumes, Google top-10 snapshots, backlinks | $50 minimum deposit, does not expire; SERP ~$0.0006, keyword data ~$0.06 per 1,000 keywords, backlinks ~$0.024 per request (third-party reported) | Commercial use allowed per their terms (verify) | H | ✗ ⧗ approval |
| Google Ads Keyword Planner API | Volumes | Free, needs an Ads account and a developer token; volumes may be ranges without spend (verify) | Approval process | O | ✗ |
| Google Trends API | Trend direction | Free, alpha, by application | Not guaranteed | O | ✗ |
| OpenAI API web search | AI panel | $10 / 1,000 calls + tokens (vendor page) | API ≠ ChatGPT app | X | ✗ ⧗ approval |
| Perplexity Sonar API | AI panel | $5–12 / 1,000 requests + $1 / M tokens (vendor docs) | API ≠ consumer app | X | ✗ ⧗ approval |
| Semrush / Ahrefs | All-in-one | Subscription (≈ $100+/month; not verified) | — | N now | — |
| AI-visibility SaaS (Profound, Otterly, Peec…) | Panel tracking | Subscription | Same API limits | N now | — |

**Cannot be done reliably on free data alone:** market-wide keyword volumes, competitor rankings and traffic,
backlink profiles, and AI answers at scale. Search Console covers only queries where we already appear.

---

## 17. Cost and operational resource estimates (monthly)

| Scenario | Includes | New spend |
|---|---|---|
| **Minimum** | Free APIs, own crawler, local models, Bing AI report, GA4 AI referrals; no keyword volumes, no AI panel | **$0** |
| **Recommended** | Minimum + DataForSEO (~200 tracked queries monthly, one-off keyword research ~5,000 keywords, quarterly backlink check) + AI panel (240 calls) + hosted model for wording only if the pending comparison approves it | **≈ $10–25** (estimate; DataForSEO from one $50 deposit lasting several months) |
| **Advanced** | Recommended + a commercial SEO suite or AI-visibility SaaS + weekly panel | **≈ $150–350** (not justified at today's traffic) |

Infrastructure: no change; the jobs run in the existing worker. All paid calls go through caps with alerts and a
hard stop. **The gateway caps model spend only today; extending caps to non-model APIs is part of the build.**

---

## 18. Prioritised opportunity matrix

| # | Opportunity | Value | Effort | Risk | Class | Status |
|---|---|---|---|---|---|---|
| 1 | Reconcile live-site drift before any deploy | Avoids damage | S | Low | E | ✗ |
| 2 | Early phased production approval for metadata-only changes | Unblocks all results | Client | Low | E | ⧗ |
| 3 | Conversion measurement (snippet, key event, bot filter) | High | S | Low | E | ◐ |
| 4 | Bing verification + AI Performance report | High | S | Low | E | ⧗ |
| 5 | Titles and descriptions for ~25 Tier-1 course pages | High | M | Low | E | ✗ |
| 6 | Duplicate course URL consolidation (redirect plan) | High | M | Med | E | ✗ |
| 7 | Site audit crawler + Site health page | Med-High | M | Low | E | ✗ |
| 8 | Opportunity engine + keyword map + blog feed | High | M | Low | E | ◐ (topics exist) |
| 9 | Change engine + website metadata endpoint | High | M | Med | E | ✗ |
| 10 | Client course facts for Tier-1 courses | High | Client | Low | E | ⧗ |
| 11 | Keyword volumes and SERP snapshots (DataForSEO) | Med-High | S | Low | H | ✗ ⧗ |
| 12 | 2–3 hub pages (testing, ETL/governance, SAP finance) | Med | M | Med | H | ✗ |
| 13 | Genuine reviews and entity consistency | Med-High | Client | Low | H | ✗ |
| 14 | AI question panel | Med (insight) | S | Low | X | ✗ ⧗ |
| 15 | Server page caching (anonymous pages) | Med | M | Med | H | ✗ (maintainer) |
| 16 | Directory listings and outreach drafts | Med | S | Low | H | ✗ |
| 17 | `llms.txt`, FAQ rich results, mass hubs, daily full crawls, A/B tests now | Low | — | — | N | — |

---

## 19. 30-, 60- and 90-day roadmap (from approval; build is local until production approval)

| Window | Build | Client and live |
|---|---|---|
| **Days 1–30** | Measurement (snippet, events, privacy), drift check, crawler and Site health, GSC/Bing opportunity scoring v1, recommendations for Tier-1 course metadata, consolidated client request | Bing verification; key-event OK; production approval request for metadata; facts for Tier-1 courses |
| **Days 31–60** | Website metadata endpoint and change engine (bench + staging), Opportunities, Conversions, AI visibility pages, keyword map with volumes (if approved), first cluster topics into the blog calendar | First approved metadata changes live (only if approved); redirect plan decision |
| **Days 61–90** | Measurement of applied changes (28-day scorecards), authority list and outreach drafts, conversion proposals, first monthly AI panel and competitor review, re-prioritisation | Reviews programme; hub-page decision |

---

## 20. Business KPIs and success criteria (baseline 19 Sep–17 Dec 2026)

| Level | KPI | Baseline | 90-day ambition (provisional; reset at day 30 with volume data) |
|---|---|---|---|
| Leading | Tier-1 course pages indexed, unique title and description | Partial | 100% of ~25 |
| Leading | Technical findings (critical) open | Unknown (audit pending) | 0 critical |
| Intermediate | US non-branded impressions | 5,928 | +50% |
| Intermediate | Tier-1 queries in top 20 / top 10 | 1 / 0 | 10 / 3 |
| Intermediate | US organic clicks per month | ≈ 0 | 20–40 |
| Intermediate | Blog → course click-through | Not measured | Measured, then baseline |
| Intermediate | AI referrals (GA4) | 47 / 90 days | Tracked; panel mention rate baselined |
| Outcome | Qualified enquiries (form submits, bot-filtered) | 56 / 90 days unfiltered | Key event live; +25% on Tier-1 pages |
| Outcome | Cost per qualified lead | Not measurable | Measurable once spend and key events exist |

Number-one rankings are an ambition for a few niche queries, not a promise. Attribution: every applied change is
logged with its date. Results are compared with matched unchanged pages and the previous year, and Google update
dates are noted.

---

## 21. Security, privacy and reliability assessment

**Confirmed now:**
- Live/snapshot drift (deploy overwrite risk).
- Anonymous PageSpeed quota exhausted (an operational detail).
- The gateway does not yet cap non-model paid APIs.
- `site/testing/` duplicate app and the other known site defects (`docs/SITE-FINDINGS.md`, unchanged).

**Safeguards that exist and will be reused:**
- SSRF-safe fetcher (https, allow-list, public-IP pinning);
- approval binding with re-check;
- append-only audit;
- HMAC + idempotent website API;
- HTML sanitiser on the site;
- spend caps and alerts (models);
- least-privilege database role;
- TOTP 2FA.

**New safeguards in the build:**

| Risk | Safeguard |
|---|---|
| Prompt injection from competitor or research pages | Treated as data; models get extracted text only, no tools; outputs validated against a schema; no model output reaches the site without approval and the sanitiser |
| Unauthorised or unsafe site changes | Allow-listed fields, snapshot-match check, batch limits, freeze switch, rollback, audit |
| Paid API runaway | Per-module caps for every paid API, hard stop, alerts |
| Crawl load on shared hosting / WAF bans | 1 request / 2 s, off-peak, ≤ 500 URLs, honest user agent, robots.txt |
| Analytics privacy | No PII or form contents; GPC honoured; data minimisation |
| Outreach abuse | Drafts only; no sending capability in the platform |
| Duplicate execution | Existing job idempotency keys |

**Theoretical, monitored:** model or provider changes affecting the AI panel; Google policy changes;
dependency vulnerabilities (pip-audit in CI as today).

---

## 22. Existing implementation gap analysis

| Capability | Status | Note |
|---|---|---|
| GSC + GA4 baseline and dashboards (Overview, Search) | ✓ | US filter exists |
| Tracking-gap check | ✓ | Shows 3 of 6 events missing |
| Topic research, scoring, Gate 1, blog agent, calendar, learning loop | ✓ | SEO feeds it, no duplication |
| Competitor sitemaps (4) | ✓ | Extend list per family |
| Bing, USAJOBS, O*NET collectors | ◐ | Need keys or verification |
| Website publishing API (blog) | ✓ (local) | Pattern reused for the metadata endpoint |
| Tracking snippet | ✗ | Approved by the client; build |
| Crawler, findings, Site health | ✗ | Build |
| Opportunity engine, keyword map, recommendations | ✗ | Build |
| Change engine and metadata endpoint | ✗ | Build (website change) |
| AI visibility | ✗ | Build after approval |
| Conversions view, bot filtering | ✗ | Build |
| Non-model spend caps | ✗ | Build |

---

## 23. Implementation phases and acceptance criteria

| Phase | Scope | Acceptance criteria | Effort (estimate) |
|---|---|---|---|
| **3A Measurement** | Snippet (6 events, UTM, GPC, no PII), drift check job, PageSpeed key, Bing collector wiring, bot filter | Snippet passes tests on the bench; no PII in any event payload (tested); drift job flags a changed live template; reports show filtered vs raw | 3–4 days |
| **3B Site audit** | Crawler on `net.py`, checks of §7, impact ranking, Site health page | Read-only crawl of the live site within rate limits; every finding has URL, evidence and severity; re-run is reproducible | 3–4 days |
| **3C Opportunities** | Keyword universe, mapping, cannibalisation, scoring, recommendations, blog feed, Opportunities page | Top-25 list with all 11 recommendation fields; cluster topics appear in Gate 1 with evidence | 4–5 days |
| **3D Change engine** | Website metadata endpoint (local), `seo_change` approvals, apply, verify, rollback, caps | End to end on the bench: approve → apply → verify → rollback; edit resets approval; concurrent change refused; website tests pass | 4–5 days |
| **3E AI visibility, conversions, authority** | Panel (after approval), AI referrals, Bing citations, Conversions page, authority list and drafts | Panel run stored with model and version; limits shown; funnel per family; no outbound sending possible | 3–4 days |

**Total: about 17–22 working days.** Wave 3 was scheduled to finish on 19 December, so the waves after it move
with it. That date change needs to be agreed with the client.

---

## 24. Information, permissions and approvals required

**From you:**
1. Approve this strategy, or tell me what to change.
2. Approve DataForSEO (a $50 deposit, usage-based) — optional, but needed for keyword volumes and SERPs.
3. Approve the AI panel budget (under $10/month, capped) — experimental.
4. The revised Wave 3 timeline and how it is communicated to the client.

**From the client (one consolidated request):**
1. **Early, phased production approval** for metadata-only changes through the signed API (plus the deploy
   conditions in `docs/OPEN-ITEMS.md`).
2. **Who changed the live site since 2 Dec**, and an agreement on a merge or freeze process with that maintainer.
3. Bing Webmaster verification (DNS TXT record, or import from Search Console by an owner).
4. OK to mark `form_submit` (and later `intent_click`) as GA4 key events.
5. Facts for the ~25 Tier-1 courses: duration, schedule or batch cadence, prerequisites, audience, trainer
   credentials, lab or tool access.
6. A one-line positioning (enterprise IT training for US professionals?) and proof points they can substantiate
   (years operating, learners trained, client logos with permission).
7. AI training-crawler policy (allow or block GPTBot, ClaudeBot, Google-Extended, CCBot). Search crawlers stay
   allowed.
8. Reviews: which platform, and permission to ask past learners. Plus LinkedIn Company Page status and whether a
   Google Business Profile is eligible.
9. Privacy policy update for analytics and GPC (client's counsel).

---

## 25. Final recommendation

Approve a **niche-first Wave 3**, phases 3A–3E, in that order, with the **minimum-cost scenario as the default**.
Add DataForSEO and the AI panel only if you approve their small budgets.

Send the client the consolidated request now. The two items that decide whether any of this produces results are
**the early metadata approval** and **reconciling the live-site changes**.

Do not build hub pages, outreach automation, experiments or paid suites until the 60-day review shows traction.

---

## References (accessed 20 Dec 2026)

- Google Search Central, AI features and your website: https://developers.google.com/search/docs/appearance/ai-features
- Google, Top ways to ensure your content performs well in AI experiences (May 2025): https://developers.google.com/search/blog/2025/05/succeeding-in-ai-search
- Google, Simplifying the search results page (Course info retired): https://developers.google.com/search/blog/2025/06/simplifying-search-results · changelog: https://developers.google.com/search/updates
- Google spam policies (scaled content, doorways): https://developers.google.com/search/docs/essentials/spam-policies
- Google Trends API alpha: https://developers.google.com/search/apis/trends
- Google Ads API keyword planning: https://developers.google.com/google-ads/api/docs/keyword-planning
- Bing Webmaster Tools AI Performance (Feb 2026): https://blogs.bing.com/webmaster/2026/2/Introducing-AI-Performance-in-Bing-Webmaster-Tools-Public-Preview/
- OpenAI crawlers: https://developers.openai.com/api/docs/bots · pricing: https://developers.openai.com/api/docs/pricing
- Anthropic crawlers (secondary report): https://searchengineland.com/anthropic-claude-bots-470171
- Perplexity pricing: https://docs.perplexity.ai/getting-started/pricing
- GEO paper (Aggarwal et al., KDD 2024): https://arxiv.org/abs/2311.09735
- llms.txt evidence (secondary): https://www.optimizely.com/field-notes/articles/does-llms-txt-work
- DataForSEO pricing (secondary; verify on vendor site): https://lempile.com/guides/dataforseo-pricing
- GPC state requirements (secondary): https://cookie-script.com/privacy-laws/universal-opt-out-mechanisms-in-us-privacy-laws-gpc-requirements-by-state
- NICE Actimize University catalogue (access restriction): https://resources.niceactimize.com/wp-content/uploads/2026/05/2026-Actimize-University-Course-Catalog.pdf
- Oracle Retail Xstore learning paths: https://learn.oracle.com/ols/learning-path/oracle-retail-xstore-point-of-service-2025-solution-engineer-specialist/89350/140356
- Competitor example: https://www.igmguru.com/it/actimize-training
- Own data: Search Console `sc-domain:cyberascent.com` (www pages), GA4 property 535352480, live pages fetched 20 Dec.
