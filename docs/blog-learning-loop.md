# Blog learning loop

12 December 2026 · branch `wave-2` · not deployed

## What it does

Weekly autoplanning now learns from results. Each week runs in this order (US Eastern time):

| When | Job | What happens |
|---|---|---|
| Tue 10:00 | `blog.trend_check` | At most one extra time-sensitive topic, if it scores 55 or more |
| **Wed 10:00** | **`blog.weekly_review`** | Collects results, finds the cause of any weak post, proposes lessons, drafts up to 2 revisions |
| Thu 10:00 | `blog.weekly_plan` | Plans next week's slots from demand, trends **and the lessons in use** |

Nothing publishes without Gate 1 and Gate 2, and no lesson changes anything until the marketing owner accepts it on
the **Weekly review** page.

## 1. Review

There is one scorecard per published post. Each post is compared over the same window: its first 7, 28 or 56 days,
the largest that has passed plus 3 days for Search Console to settle.

The scorecard covers:
- US impressions, clicks, CTR and position (Search Console, country = USA);
- engaged sessions and engagement time (GA4);
- visits to course pages from the post (GA4 page referrer);
- index status (URL Inspection on day 3 and day 10);
- the post's top US search queries.

## 2. Cause

Causes are rule-based and judged at 28 days or more. The thresholds are in `learning.py` and are revisited only in a
reviewed change.

| Cause | Rule (28-day window) | Response |
|---|---|---|
| Not indexed | Index verdict not PASS, age ≥ 10 days | Technical check; not a content lesson |
| Little demand | < 50 US impressions | Topic lesson: score similar topics lower |
| Seen, rarely clicked | ≥ 200 impressions; CTR < 1% (or below half the peer median, 3+ peers) | Headline and description revision; template lesson |
| Close to page one | ≥ 100 impressions; average position 8–20 | Rewrite aimed at the queries it ranks for |
| Readers leave quickly | ≥ 20 clicks; engaged sessions per click < 0.4 or < 30 s each | Rewrite; template lesson |
| No course visits | ≥ 50 clicks; no course-page visits | Rewrite; template lesson |
| Doing well | ≥ 20 clicks and ≥ 2× the peer median (3+ peers) | Topic lesson: score similar topics higher |
| Losing clicks | The existing decay rule (−30% over 28 days, 8+ weeks old) | Refresh rewrite |

## 3. Lessons

A lesson has:
- a statement;
- its evidence (the posts or decisions behind it);
- a scope (template, or intent and pillar);
- a confidence: low for one post, medium for 2 or more if at least half the group, high for 4 or more;
- an effect: a topic-score change, a template preference, and/or one writer instruction.

**Where lessons come from:**
- **Results**, grouped by intent and pillar (demand) or by template (headline, engagement, call to action).
- **Approver feedback over the last 90 days:**
  - rejection reasons (inaccurate, claim, off brand, other with a note);
  - headlines approvers rewrote, needing 2 or more;
  - sentences approvers removed, needing 3 or more across 2 or more drafts.

  "Timing" and "duplicate" rejections are scheduling, not writing, so they make no lesson.

**Decisions:**
- **Accept:** applies from the next plan and the next draft.
- **Dismiss:** with an optional note; the lesson is not proposed again for 90 days.
- **Retire:** stops an accepted lesson.

Every decision is audited.

**How accepted lessons apply:**
- **Topic score:** a "learned" component, the sum of matching lessons, half weight at low confidence, capped at ±10.
  Shown on the topic card.
- **Template choice:** an "avoid" lesson moves a template behind the others that suit the topic. It is still used
  when it is the only one that suits.
- **Writer:** up to 4 matching instructions are added to the article prompt. Each package records them in
  `meta.lessons_applied`.

## 4. Revisions

- At most **2 a week**. Never for a post with a revision under review, or one revised or proposed in the last 28 days.
- **Headline and description:** one structured model call, checked like a new package's metadata. The article text
  and images are unchanged.
- **Rewrite:** the normal pipeline (evidence, claim verification, compliance, all checks), with a brief built from
  the cause and the post's US queries. It keeps the same headline and the same address.
- A revision is its own Gate 2 item (`kind = blog_revision`). It shows the text it replaces next to the new text. It
  cannot be previewed on the website, because that would create a second post at the same address.
- **On approval:** the website updates the live post **in place**, using `keep_live` on the signed save endpoint. It
  keeps the same row, address and publish date, with a new modified date. The post's record then gets the approved
  text as a new version.
- **Safety:** if the website does not support `keep_live` (an old deployment), the original approved text is
  restored and published again at once, and the revision is refused.

## Limits

- No agent post is live yet, so search-based learning starts after deployment. New posts need 2–8 weeks in Google
  before their numbers mean much.
- The existing blog posts give almost nothing to learn from. In the last 90 days, one post had 7 US impressions and
  the blog index page had 4.
- Engagement and course clicks are partial until the Wave 3 tracking snippet (`blog_read`, `intent_click`).
- At 3 posts a week, lessons are hypotheses with confidence labels, not proven rules. No machine learning until about
  100 posts. The score check on the review page reports how well scores predicted clicks once there are 5 or more
  posts with 28 days of data.

## Deploy prerequisite

The website change (`controllers/Api.php`: `keep_live`) must be live before the first revision is approved. It is on
the website repository's `wave-2` branch, with tests in `local/test_api.py` (59/59 pass).
