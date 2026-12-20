# External services: what is needed, why, and how to register

**Status:** 8 December 2026. Every service below is free. None is needed to develop or test: collectors without
a key record `not_configured` and the agent ranks topics on the sources it has. Keys go in `.env` (never in Git,
code or chat); each variable is listed in `.env.example`.

**Whose name?** Register in **CyberAscent's** name with a CyberAscent mailbox where you can. The client owns the
data relationships, and the keys survive any change of developer. An Infihive account is fine for development but
then has to be replaced before production.

## Summary

| Service | Needed for | Mandatory? | Credential | Reuses | State on 8 Dec |
|---|---|---|---|---|---|
| Google Search Console API | Our own US queries and pages; per-post clicks; URL Inspection | **Mandatory** | Service account `ca-platform-reader@cyberascent-platform.iam.gserviceaccount.com` | The same Google Cloud project and key as GA4 | **Live, verified**: Restricted user on `sc-domain:cyberascent.com`; www pages only |
| GA4 Data API | Engaged sessions per post; blog → course clicks | **Mandatory** | Same service account (Viewer on property 535352480) | — | **Live** |
| Website publishing API | Publishing, media upload, unpublish | **Mandatory** | HMAC key (`secrets/website-api.json`; `api_keys.php` on the server) | — | **Local test bench only**; production key generated at deploy |
| Bing Webmaster Tools API | US keyword impressions (weekly) | Optional, high value | API key | Site verification imported from Search Console | **Configured 20 Dec**; site intelligence collected (read-only, cyberascent.com only): sitemap, URL index status, crawl, query and page stats |
| Stack Exchange API | Practitioner question trends | Optional (works without a key) | App key | — | **Live without a key** (300 requests a day is enough for a weekly run) |
| BLS Public Data API | Official US wages and employment (OEWS) | Optional (works without a key) | Registration key | — | **Live on v1** (no key) |
| O*NET Web Services | Technology skills per occupation | Optional | API key | — | Not configured |
| USAJOBS Search API | US federal job postings per skill | Optional | API key + registered email | Email must match the `User-Agent` | Not configured |
| Wikimedia REST API | Background summaries; pageview trend | No key | Contact in `User-Agent` | Same contact email as USAJOBS | **Live**; contact address to add |
| Vendor RSS, CISA, competitor sitemaps | Releases, advisories, competitor inventory | No key | — | — | **Live** |
| IndexNow | Faster Bing/Yandex indexing | Built, simulated | Key file on the website | — | Queue, dedupe, limits, retries and history built; submissions recorded as simulated until the key file is live and production is approved |
| PageSpeed Insights API | Core Web Vitals per page | Optional | API key (restricted to this API in Google Cloud) | — | **Configured 20 Dec** (user); collector built: 12 priority pages × mobile and desktop, lab and field kept apart, 7-day cache |
| Anthropic API | Hosted model for production | Deferred (approval condition 13) | API key | — | Not requested; local models only |

## 1. Google: Search Console and GA4 (done)

Nothing more to register. For the record:
- **Search Console:** Settings → Users and permissions → the service account as **Restricted** on the domain
  property `sc-domain:cyberascent.com`. A domain property also covers `ai-ba.cyberascent.com`, so the platform
  filters to `https://www.cyberascent.com/` pages.
- **GA4:** Admin → Property access management → the service account as **Viewer**. The client asked us not to
  change any property setting.
- The JSON key is `secrets/google-service-account.json` (mode 600, never in Git). Rotate it in Google Cloud →
  IAM → Service accounts → Keys if it is ever exposed.

Verify: `docker compose exec web python -m app.cli baseline gsc` succeeds and the Topics page shows `gsc ok`.

## 2. Bing Webmaster Tools (optional, recommended)

Gives US weekly keyword impressions on Bing. That is **not** Google search volume, and the portal labels it as such.

1. Sign in at <https://www.bing.com/webmasters> with a Microsoft account in CyberAscent's name.
2. **Add site** → **Import from Google Search Console**. This needs the Google account that owns the property,
   and verifies the site in one step. Alternatively, verify `https://www.cyberascent.com/` with the XML file or
   meta tag, but that is a live website change and needs approval.
3. Settings (gear icon) → **API access** → **API Key** → Generate.
4. Put it in `.env` as `CA_BING_WEBMASTER_API_KEY=...` and restart the worker.

**Permissions:** the key acts for every site in that Bing account and also allows write calls such as URL
submission. The platform only calls `GetKeywordStats` (read). Keep the key in `.env` only. The worker no longer
logs request URLs, because this API carries the key in the query string.

**Redaction (20 Dec):** every API key is removed by `app/redact.py` before text is stored or shown: HTTP error
messages and returned URLs (`app/net.py`), collector notes, job errors and results, alerts, audit details, portal
flash messages, and worker and web logs (a log filter). It matches by name (`apikey=`, `key=`, `token=`, …,
also URL-encoded and in JSON or headers) and by value (every `*_key`, `*_password`, `*_token`, `*_secret` setting,
raw and URL-encoded). A new key setting is covered by naming it that way. Tests in `tests/test_redact.py` use
dummy keys; `tests/conftest.py` blanks every real credential so the suite never calls a real API.

**Site intelligence (20 Dec):** `app/seo/bing.py` calls only the read methods in `READ_METHODS`, always with
`siteUrl=https://www.cyberascent.com/`, and refuses any `url`/`page` parameter on another host. `GetUserSites`
(which would list the other sites in the account) is never called. Collected weekly: query and page stats,
traffic, crawl stats and issues, sitemaps, link counts, and `GetUrlInfo` for up to 30 priority URLs. Bing answers
HTTP 400 for a URL it has never seen, which is recorded as "not known to Bing", not as an error.
**Not available from Bing's API:** AI/Copilot citation data, Site Scan, SEO reports and a country filter, so Bing
figures are all-countries. First real run: sitemap read on 20 Dec, 197 URLs; 19 of 30 priority URLs crawled; no
query data yet (site added recently).

**Hardening (final pass, 20 Dec):** read methods only, `siteUrl` fixed to `https://www.cyberascent.com/`, any
`url`/`page` on another host refused, `GetUserSites` never called, no write method reachable (`SubmitUrl`,
`SubmitFeed` and the rest are outside `READ_METHODS`). Each call: 1 s pacing (`CA_BING_DELAY`), connection and read
timeouts, at most 3 attempts for a network error or HTTP 429/5xx (2 s, then 8 s; `Retry-After` honoured up to 60 s),
never a retry for a refusal. A section that fails is stored as missing (`None`) with the reason on the run, never as
0; a missing average position is unknown, never "position 0" (test
`test_bing_missing_position_is_unknown_not_first_place`). A failed URL check is left out, not counted as "not crawled".

**Dedicated production account (to do before go-live; the user, about 15 minutes):**

1. Create a new Microsoft account used only for CyberAscent (a company mailbox such as a cPanel address on
   cyberascent.com, not a personal one). Turn on two-step verification.
2. Sign in at <https://www.bing.com/webmasters> with it and add **only** `https://www.cyberascent.com/`
   (**Import from Google Search Console** with the account that owns the property, or the XML-file / meta-tag method).
   Add no other site to this account, ever: the API key acts for every site in the account.
3. In the account that holds the current key: **Settings → Users** and remove nothing of the client's; just stop using
   that key for production.
4. In the new account: **Settings → API access → API Key → Generate.** Copy it once, straight into the production
   secret file (`CA_BING_WEBMASTER_API_KEY` in the server's `.env`, mode 600, owned by the service user). Never into
   chat, email, Git or a ticket.
5. Optional: add the client's own Microsoft account to the new site as Administrator, so access does not depend on one
   person.
6. Restart the worker and check the next weekly Bing run on the Jobs page (status `ok`, sitemap read).
7. Then **regenerate the development key** in the current account, so the local key no longer works anywhere.

Bing write operations stay disabled: the platform has no code path that calls them, and adding one needs a separate
authorisation.

The first key, exposed in a chat on 20 Dec, was regenerated; Bing rejects it (`InvalidApiKey`, checked 20 Dec).

## 2b. PageSpeed Insights API (configured)

Free Google API (quota 25,000 requests a day). `CA_PAGESPEED_API_KEY` in `.env` (template in `.env.example`).

**Production key (the user, before go-live):** Google Cloud project `cyberascent-platform` → APIs & Services →
Credentials → **Create credentials → API key**, name it `ca-pagespeed-production`. **Edit → API restrictions →
Restrict key → PageSpeed Insights API only. Application restrictions → IP addresses →** the production server's
outbound address. Put it in the server's `.env` only; delete or restrict the development key afterwards. Calls: 2
attempts at most (network error or 429/5xx), 90 s read timeout, 3 s pacing, 7-day cache; a failed page is retried on
the next weekly run, never stored as a zero score.

- **What:** `app/seo/pagespeed.py` measures the priority pages: the five fixed pages plus the top course and blog
  pages by US impressions, up to `CA_PAGESPEED_MAX_URLS` (12). Each page is measured mobile and desktop.
- **Pacing:** one call every 3 s (`CA_PAGESPEED_DELAY`), 90 s timeout. A page measured in the last 7 days
  (`CA_PAGESPEED_CACHE_DAYS`) is not called again; failed calls are retried on the next run.
- **Lab and field are stored apart and never mixed:**
  - **Lab** (Lighthouse, one simulated load): score, LCP, FCP, TBT, CLS, TTFB, Speed Index and the largest savings.
  - **Field** (Chrome UX Report, real users, 75th percentile): LCP, INP, CLS, FCP and TTFB, only where Google has
    data. When Google substitutes the whole site's figure, it is stored and shown as "site", never as the page's.
- **Findings:** "poor for real users" only from page-level field data. "Low lab performance" for a mobile score
  under 50, or a lab LCP of 10 s or more.
- **First real run (20 Dec):** 24 measurements. No page has real-user data yet (too little Chrome traffic), so
  nothing is claimed about real users. Two lab findings: home on mobile (score 52, LCP 15.8 s) and `/all-courses`
  on mobile (score 42).

## Production secrets (to prepare before go-live)

`scripts/prepare_production_secrets.py OUT_DIR` generates every **new** secret the platform and the website share, on
the machine that will run production (refuses an existing folder or one inside a Git repository; folder mode 700,
files mode 600; prints file names only, never values). Nothing is reused from development. It writes:
`platform.env.secrets` (database owner and app passwords, IndexNow key), `website-api.json` (`platform-2`, scope
`posts`), `website-seo-api.json` (`seo-2`, scope `seo`), the matching `api_keys.php` for the website (scopes
separated, `ca_api_seo_writes = FALSE`), `totp-keys.json`, `indexnow/<key>.txt` and a `README.txt`.

| Secret | Local (now) | Production |
|---|---|---|
| Database passwords | `.env` (mode 600, rotated 20 Dec) | From the kit; never copied from local |
| Website publishing key | `platform-1` in `secrets/website-api.json` | `platform-2` from the kit; `api_keys.php` created on the server from the kit's copy |
| Website SEO key | `seo-1` in `secrets/website-seo-api.json` | `seo-2` from the kit; `ca_api_seo_writes` stays FALSE until the live SEO approval |
| Google service account | `secrets/google-service-account.json` | A new key for the same service account; delete the local key in Google Cloud after the move |
| Bing key | `.env` (development account) | From the dedicated CyberAscent-only account (section 2) |
| PageSpeed key | `.env` (development key) | `ca-pagespeed-production`, restricted to the API and the server's IP (section 2b) |
| TOTP encryption keys | `secrets/totp-keys.json` | From the kit; back it up offline (without it every 2FA enrolment is lost; users re-enrol) |
| IndexNow key | not set (simulated) | From the kit; the key file goes to the site root only at the approved deploy |

Earlier rotations, verified 20 Dec: the Bing key exposed in chat is rejected by Bing; the local database passwords
were rotated. Rules: secrets are never in Git, never in Claude memory, never in logs (redaction is automatic), and are
rotated if ever displayed.

## 3. Stack Exchange (optional)

Already works anonymously. A key raises the daily quota from 300 to 10,000 requests per IP address.

1. Register an app at <https://stackapps.com/apps/oauth/register>. Application name "CyberAscent content
   research". OAuth domain `cyberascent.com`. The website field can be the main site.
2. Copy only the **Key**. The platform does not use OAuth, the client id or the client secret.
3. `.env`: `CA_STACKEXCHANGE_KEY=...`

Licence: questions are CC BY-SA. The agent uses counts and titles as signals only and never copies answers.

## 4. BLS Public Data API (optional)

Already works on v1 without a key: 25 queries a day, and the weekly run needs 1. A v2 key adds more series per
query and more history, which matters only if more occupations are added.

1. Register at <https://data.bls.gov/registrationEngine/> with a CyberAscent email and organisation name.
2. Activate the key from the email.
3. `.env`: `CA_BLS_API_KEY=...`

Salary figures in articles come only from this source (OEWS national estimates). They are always attributed with
the survey and year, and are never phrased as an outcome of training (approval condition 11).

## 5. O*NET Web Services (optional)

Technology skills listed for each occupation (for example, the tools used by QA analysts).

1. Request access at <https://services.onetcenter.org/developer/signup>. Organisation: CyberAscent. Describe the
   use as "skills research for educational blog content".
2. When approved, copy the API key from the developer account.
3. `.env`: `CA_ONET_API_KEY=...`

**Attribution is required** (CC BY 4.0). The platform stores the credit line with every signal. Any article that
uses O*NET data must cite it as a source, and it does so automatically because it enters as a cited source.

## 6. USAJOBS Search API (optional)

Counts of US federal job postings that mention a skill. This is a narrow but official demand signal.

1. Request a key at <https://developer.usajobs.gov/apirequest/> with a CyberAscent email address.
2. `.env`: `CA_USAJOBS_API_KEY=...` and `CA_RESEARCH_CONTACT_EMAIL=<the same email>`.
   USAJOBS requires that email in the `User-Agent` header.

**Decision needed:** which mailbox. I have not used anyone's address.

## 7. Wikimedia (no key)

Wikimedia asks automated clients to identify themselves with a contact address in the `User-Agent`
(<https://meta.wikimedia.org/wiki/User-Agent_policy>). Today it sends `content-research-client/0.1`.
Once the contact email is chosen, set `CA_RESEARCH_USER_AGENT="CyberAscentResearch/0.1 (<email>)"`.

## 8. Deferred on purpose

- **IndexNow (real submission):** needs a key file served from the live website. That is a live change,
  deferred to the end deploy. Until then the queue runs in simulation. Google does not use IndexNow.
  **Activation, in order, after the production approval:** (1) upload `indexnow/<key>.txt` from the secrets kit to the
  site root; (2) check `https://www.cyberascent.com/<key>.txt` returns exactly the key; (3) set `CA_INDEXNOW_KEY` and
  `CA_INDEXNOW_ENABLED=true` on the server; (4) the platform submits only URLs whose change was applied **and
  verified on the rendered page**, deduplicated, at most `CA_INDEXNOW_DAILY_LIMIT` (100) a day; (5) check the
  submission history on the Growth page. Submission asks for a re-crawl; it never guarantees indexing.
- **Anthropic API (hosted model):** the user approval of 8 Dec allows local models only. The hosted benchmark
  and the production model choice are deferred (condition 13). The gateway has prices and caps ready, and
  hosted providers stay disabled (`ProviderDisabled`).
- **DataForSEO / Google Trends API:** paid or invite-only; not needed to launch (proposal v2 §5.3).

## Simulated tests vs live verification

| Source | Automated tests (no network) | Live run, 8 Dec (dev database) |
|---|---|---|
| Search Console | Fake client shape (per-post rows, URL Inspection) | **Live**: 2,309 rows from the latest snapshot |
| GA4 | Fake client | **Live** (baseline job) |
| Stack Exchange | — | **Live**: 18 tags |
| RSS (AWS, SAP, Kubernetes, Databricks, CISA) | — | **Live**: 173 items |
| Competitor sitemaps (4 sites) | DTD/entity refusal; parse | **Live**: 159 URLs (one site partial: timeout) |
| BLS | Parser, series ids | **Live**: 12 values (6 occupations × wage, employment) |
| Wikipedia | — | **Live**: 9 articles |
| Bing, USAJOBS, O*NET | **Simulated** responses shaped like the documented APIs; every stored signal marked `simulated` and never used for scoring | `not_configured` (no keys) |
| Fetcher safety (SSRF) | 21 tests: private IPs, rebinding, redirects, size, type | Every live fetch above went through it |
| Website API | Mock site with real HMAC checking | **Live on the local test bench** (end-to-end run) |
