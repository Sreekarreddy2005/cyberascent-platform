# Headline, metadata and the article's ending

From `app/blog/pipeline.py` (`meta_request`, `meta_problems`, `clean_tags`, `recommendation`, `closing_question`)
and `app/research/topics.py` (headline rules).

## Headline (the H1)

- Names the problem or the outcome for the reader; specific and benefit-led; honoured by the article.
- Key words first (long titles are cut off in results).
- Follow the template's headline pattern, e.g. explainer "X Explained: What It Does and Why Teams Use It";
  comparison "X vs Y: Which One Fits Your Team?".
- Never: best, top, ultimate, leading, #1, must-have, secrets, guaranteed, revolutionary, game-changer, unlock,
  master, course, training, enrol, bootcamp, "complete / comprehensive / definitive guide", powerful, supercharge,
  skyrocket, today. No clickbait.

## Search metadata

| Field | Rule |
|---|---|
| Meta title | 30–55 characters; includes the keyword; no brand name (the site appends it; 20–60 with the suffix); no hype |
| Meta description | 130–150 characters; tells a searcher what they will learn, using only what the opening and sections cover; no number that is not in the introduction; no price, filler or first person |
| Tags | 4–6 short lowercase topic words (not slugs); the keyword's core first; no price words |
| Closing question | One open, specific question, 5–30 words, ending with "?", inviting the reader's own view or experience; no link, citation or first person |

Fallback closing questions by template: career "Which {topic} skill would you like to build next?"; comparison
"Which option would you choose for your next project, and why?"; trend "How do you think this change will affect
the way your team uses {topic}?"; mistakes "Which of these mistakes have you run into while learning {topic}?";
how-to "How do you handle this in your own {topic} work today?"; otherwise "Where could {topic} make a difference in
your own work?".

## The ending (assembled from the course record, not written freely)

Heading: **Where to go next**. Then, in order:

1. The planned course, linked by its `page_url`: "If you would like to build these skills with guidance, the
   [Course] course covers this area with live online, instructor-led sessions and practical assignments." (only
   the approved claims that apply).
2. At most one genuinely related second course (rules in `cyberascent-course-catalogue`): "If you are also curious
   about a neighboring tool, take a look at [Course]."
3. The catalogue and one action: "You can also explore all courses or book a free demo class." (demo only where
   offered; otherwise "talk to an advisor about schedules and enrollment").
4. **Over to you:** the closing question, then "Share your thoughts in the comments below." (the site has a
   comment form).

Links allowed in the ending: the course page(s), `/all-courses`, `/book-demo.html`, `/contact-us.html`.

## Byline

"CyberAscent Editorial Team". No per-article AI statement; provenance is kept internally.
