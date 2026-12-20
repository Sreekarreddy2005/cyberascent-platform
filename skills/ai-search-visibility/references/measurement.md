# Measuring AI visibility

From the Wave 3 strategy section 11 and `app/seo/geo.py`.

## Free, real signals

| Signal | Source | Note |
|---|---|---|
| AI-assistant referrals | GA4 sessions by source: chatgpt.com, perplexity.ai, gemini.google.com, copilot | Trend over 90 days; check engaged sessions and key events too |
| Copilot and Bing AI citations | Bing Webmaster Tools AI performance report | After the site is verified in Bing |
| AI Overviews and AI Mode traffic | Included in Search Console totals | Not separable |

## The question panel

- **Questions:** 40 fixed US learner questions across the Tier-1 families (`knowledge/geo_questions.csv`):
  recommendation (20), comparison (8), career (8), certification (4).
- **Cadence:** monthly. Manual recording in the portal is free; automatic asking through paid APIs is built but
  switched off until the client approves the cost.
- **Per answer, record:** mentioned (brand named or our URL present), recommended (our brand in a recommending
  sentence), cited (our URL among the sources), competitors named, sources cited, engine and model, date,
  location setting.
- **Report:** mention, recommendation and citation rates over the panel and per family, with the change from the
  previous month.

## Limits to state with every report

- API answers are not the consumer apps; results vary run to run; there is no personalisation.
- A 40-question panel indicates a trend; it is not market share.
- One month's change in a few answers is noise. Look for a direction over several months.
