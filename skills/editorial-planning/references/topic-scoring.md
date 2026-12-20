# Topic scoring, exclusions and cadence

Summary of `app/research/topics.py` and `app/blog/cadence.py`. The code wins on any difference.

## Score (0–100)

| Component | Max | Basis |
|---|---|---|
| Business fit | 25 | 15 + up to 10 for the course page's own US impressions (full at 300) |
| US demand | 20 | Search Console impressions for the keyword; Bing keyword stats and US job postings when configured. Each source labelled |
| Intent | 15 | Comparison 15, career 15, commercial 12, explainer 10, news 8 |
| Gap | 15 | From competitors' sitemaps: 15 when their pages on the topic are all older than 6 months (we can do better); 10 when no competitor page is found; 5 when a competitor updated one in the last 6 months |
| Momentum | 10 | Rising signals: 10 for two or more, 5 for one |
| Evidence | 10 | 10 with three or more sources, 6 with two |
| Cluster | 5 | The course belongs to a topical pillar |
| Penalties | − | −15 if the course already has a recent topic in progress (90 days); −20 if we already have a blog page on it ("refresh instead") |
| Learned | ±10 | Accepted lessons only, capped |

## Exclusions (the candidate waits, with the reason shown)

- Overlaps an existing topic (same keyword, mostly the same terms, or every term already in its title, with the same
  intent).
- Overlaps a published post (half or more of the title terms shared).
- No vendor documentation source for the course yet.
- Fewer than two sources.
- The course is not promotable.

## Confidence

High: three or more signal sources including a US one. Medium: two sources. Low: one.

## Intent from the keyword

"vs", "versus", "compare" → comparison; career, salary, jobs, roles, skills → career; training, course,
certification, learn → commercial; otherwise explainer. A release note behind the topic makes it news / timely.

## Headline and angle rules

Titles inform; they do not advertise. Not allowed: best, top, ultimate, leading, #1, must-have, secrets,
guaranteed, revolutionary, game-changer, unlock, master/mastering, course(s), training, enrol…, bootcamp,
"complete / comprehensive / definitive guide", powerful, supercharge, skyrocket, today. A model may polish wording;
code validates it and falls back to a template title.

## Cadence (recommendations only; the marketing owner decides)

Default 1 post a week. Monthly rules:
- Not enough history (fewer than 6 published posts or under 8 weeks since the first): keep, and say what is missing.
- Quality or review strain (30% or more of packages rejected or failed in 8 weeks): reduce, or keep at 1.
- Budget strain (80% or more of the blog's monthly model budget used): keep.
- Posts gaining (median 28-day US impressions of recent posts above earlier ones, at least 10 approvals, rejection
  under 15%): suggest one more post a week, up to 3.

## Facts as of 20 December 2026: trend framing

Signals agree on AI and machine learning, cybersecurity and cloud as the leading US upskilling areas, with data
management close behind (Robert Half, Pluralsight, CIO; see `docs/editorial-research-2026-12.md` section 4). Use
as framing only; figures appear in articles only from the article's own evidence pack, attributed.
