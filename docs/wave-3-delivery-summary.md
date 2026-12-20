# Wave 3 delivery summary: search growth agent

For: CyberAscent (Uma, Srinivas). Prepared 20 December 2026.

**Status: complete and tested in our development environment, including automatic changes on a test copy of the
website. Nothing on the live website has changed.** Going live needs your written approval of the deployment itself.

## What you get

A **growth agent** inside the marketing portal you already use (same sign-in, approvals and audit trail). Every week it:

1. **Reads your search data**: Google Search Console, GA4 and Bing, US searchers only.
2. **Checks the website**: reads up to 400 pages slowly, never changes anything, records technical issues and page
   speed.
3. **Proposes improvements, ranked**: niche enterprise courses first (Actimize, Xstore, Ab Initio, Collibra, test
   automation, Salesforce), each with evidence and a preview of the Google result.
4. **Waits for your approval** of the exact text. Prices and banned claims are blocked; the course-page guarantee
   wording is never reused.
5. **Makes the approved change itself** at the time you choose, then reads the page to confirm it. It can change:
   - course page titles, search descriptions, main headings, image descriptions, question-and-answer blocks, links
     between courses and short sections;
   - blog titles and descriptions;
   - **new: the titles and descriptions of 17 main pages** (home, about, all courses, contact, demos and others);
   - redirects from dead course addresses.

   If someone changed the page after your approval, it changes nothing and tells you. If the confirmation fails, it
   undoes the change by itself. Anything else (site templates, new pages) goes to your site's developer as a ticket.
6. **Measures the results** 28 days later. Undoing a change is one approved ticket away, and an undo is never delayed
   by the daily limit.

## Proven on the test copy (20 December)

| Change | Applied | Confirmed on the page | Undone and confirmed |
|---|---|---|---|
| Redirect `/course/okta` → `/course/okta-iam` | 2 s after approval | Yes | Yes |
| ACCELQ course title; Oracle Xstore description | 2 s | Yes | Yes |
| About page title and description | Automatically | Yes | Yes, back to the page's own text |
| Home page title and description | Automatically | Yes | Yes |
| Tosca title, edited by "someone else" after approval | **Nothing written** | Conflict shown | Their edit kept |

We also tested a network failure in the middle of a change, a stopped and restarted background service, and repeated
requests. Nothing was applied twice and nothing was lost.

## What we found on the live site (read-only)

**Search (US, last 90 days):**
- 5,952 appearances in Google and 1 click.
- 24 queries are close to page one.
- AI assistants sent 48 visits (mostly ChatGPT): more than US Google search.

**Website security:** during the assessment we noticed security weaknesses in the existing website that are not
part of this project. We have described them, with suggested fixes, in a **separate confidential note** for you and
your website maintainer. They do not affect the marketing platform and are not part of this release.

**Also found (your decision, nothing changed):**
- 58 pages share one generic title listing US states.
- 4 courses are switched off in the database but their pages still show.
- The home page plays another channel's YouTube video ("Web design for beginners").
- The contact form's "thank you" page is a "page not found", so contact enquiries end on an error page and cannot be
  counted. **Fixed in this release** (needed for enquiry tracking).

## Improvements ready to go live

| Area | What it does for you |
|---|---|
| **Speed** | Measured on our test copy: the home page's main image appears in 7.4 s instead of 26.6 s, and the page weighs 2.0 MB instead of 7.5 MB. All Courses: 4.4 s instead of 9.5 s. Same design; images compressed, the video loads only when clicked. Live gains will be measured after the deployment; none is claimed before |
| **Search engines and AI** | Search engines and AI search assistants (ChatGPT search, Perplexity, Google, Bing) can read every public page. **AI training crawlers are refused.** Admin and test areas are closed to crawlers. A short `llms.txt` describes CyberAscent for AI assistants (no prices, no guarantees) |
| **Sitemap** | Now lists your blog posts with their last-updated dates (the live sitemap lists none) |
| **Duplicate addresses** | `/index.php/...` copies of pages redirect to the normal address |
| **Enquiry tracking (GA4)** | A new "lead" event, sent once per accepted enquiry (contact, demo, webinar, enrolment), plus course views, enquiry clicks and blog reading. Only the six reporting fields you registered are sent; never a name, email, phone or message. Visitors who signal "do not track" send nothing |
| **Search engine notification** | Bing and others are told about a page only after a change is confirmed on it (switched on at go-live) |
| **Reliability** | The system restarts itself, retries failed connections a limited number of times, raises alerts in the portal if something stalls or the disk fills, and keeps 14 days of backups, which we restored successfully as a test |

## How go-live will work

1. You approve the deployment in writing; we take and test a backup of the cyberascent.com files and database.
2. We merge our changes into the **current** live files, so your maintainer's recent work is kept (we need a
   read-only copy of those files from them).
3. The website changes, then the portal, go live in a quiet US-night window. Each step can be reversed on its own.
4. **Automatic changes start small.** Week 1: three page descriptions, one at a time, each checked, and one undo
   tested. Then titles and course descriptions, then the rest. You can freeze everything at any time from the portal.

## What we need from you

1. **Written approval of the production deployment**, and separately of automatic changes on the live site (with the
   small database addition, CR-002).
2. A **read-only copy of the current website files** from your maintainer, so we keep their recent work, and pass
   the confidential security note to them.
3. **Hosting for the portal** (a server; we will send the size and cost for approval) and the firewall allow-listing.
4. **Decisions:**
   - the search descriptions containing the guarantee wording;
   - the 4 switched-off courses;
   - the home page video;
   - whether you want a cookie consent banner.
5. **Facts for about 25 priority courses** (duration, schedule, prerequisites, audience): they unlock richer course
   pages.

## Testing

| What | Result |
|---|---|
| Platform automated tests | 492 pass |
| Website checks on the test copy | all pass: signed connections, wrong keys, conflict protection, replay, undo, prices and markup refused |
| Tracking script checks | 35 of 35 |
| Real end-to-end changes | 5 approved tickets (7 page changes) applied, confirmed, undone and confirmed; 1 real conflict correctly refused |
| Backup and restore | Website and portal both restored identically |

Our own platform and its connections to the website were reviewed for security (signed requests, separate keys,
approvals, credential handling, backups). The existing website's own security is outside this project (see the
confidential note).
