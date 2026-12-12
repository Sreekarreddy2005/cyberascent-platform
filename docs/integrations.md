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
| Bing Webmaster Tools API | US keyword impressions (weekly) | Optional, high value | API key | Site verification can be imported from Search Console | Not configured |
| Stack Exchange API | Practitioner question trends | Optional (works without a key) | App key | — | **Live without a key** (300 requests a day is enough for a weekly run) |
| BLS Public Data API | Official US wages and employment (OEWS) | Optional (works without a key) | Registration key | — | **Live on v1** (no key) |
| O*NET Web Services | Technology skills per occupation | Optional | API key | — | Not configured |
| USAJOBS Search API | US federal job postings per skill | Optional | API key + registered email | Email must match the `User-Agent` | Not configured |
| Wikimedia REST API | Background summaries; pageview trend | No key | Contact in `User-Agent` | Same contact email as USAJOBS | **Live**; contact address to add |
| Vendor RSS, CISA, competitor sitemaps | Releases, advisories, competitor inventory | No key | — | — | **Live** |
| IndexNow | Faster Bing/Yandex indexing | Deferred | Key file on the website | — | Needs a live website change: deferred |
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

- **IndexNow:** needs a key file served from the live website. That is a live change, deferred to the end
  deploy. Google does not use IndexNow.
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
