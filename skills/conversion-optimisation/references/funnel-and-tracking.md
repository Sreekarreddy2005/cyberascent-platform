# Funnel, tracking and experiments

## Events

| Event | When | Parameters | Status (20 Dec 2026) |
|---|---|---|---|
| `page_view` | Every page | Standard | Arriving |
| `form_start` | First interaction with a form | Standard (enhanced measurement) | Arriving |
| `form_submit` | Form sent | Standard (enhanced measurement) | Arriving; **not yet a key event** |
| `course_view` | A course page loads | `course_slug`, `course_name`, `page_type`, `campaign` | Built (website tracking snippet); live with the deploy |
| `intent_click` | Enquire, demo, brochure, WhatsApp or call clicked | `action_type`, `course_slug`, `campaign` | Built; live with the deploy. Never sends a phone number or link target |
| `blog_read` | 75% of an article scrolled | `campaign` | Built; live with the deploy |

The snippet sends nothing when Global Privacy Control is on, and nothing if GA4 is not on the page. Custom
dimensions `course_slug` and `action_type` must be registered in GA4 (client permission).

## Campaign tags (UTM)

Every link the platform places outside the website carries the standard tags (`app/seo/utm.py`):

| Tag | Values |
|---|---|
| `utm_source` | linkedin, facebook, instagram, x, reddit, whatsapp, email, newsletter, youtube |
| `utm_medium` | social, email, messaging, referral, cpc (cpc only once paid media is approved) |
| `utm_campaign` | `yyyy-mm-<family or topic>`, lower case, hyphens only |
| `utm_content` | Optional post or variant id |

Only cyberascent.com links are tagged. Tags identify campaigns, never people.

## Where funnels leak, and the usual fix

| Leak | Evidence | Usual fix |
|---|---|---|
| Landing → engaged | Low engaged-session share on a course page | The page answers the query in the first screen; clear H1 |
| Engaged → intent | Engagement but few `intent_click` | One clear, visible CTA above the fold; demo or advisor option |
| Article → course | `blog_read` but few `course_view` from articles | A relevant course recommendation at the end; in-text link where natural |
| Form start → submit | Many starts, few submits | Shorter form; move questions to the advisor call |
| Submit → qualified | Not visible yet | Lead write path (a later wave); bot filtering in reports |

Other changes to consider: a visible US phone or advisor-call option; current "upcoming demos" information
(`/upcoming-demos.html` exists); filtering bot traffic from reporting.

## Experiments

- About 56 form submits in 90 days (Dec 2026) is far too few for A/B tests. Use before/after comparisons over 28
  days against matched unchanged pages, with the caveats stated.
- Revisit A/B testing when a page reaches roughly 100 conversions per variant within the test window.
- Never test prices, urgency or offers that are not real.
