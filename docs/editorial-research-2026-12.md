# Editorial and market research for the blog agent (9 December 2026)

**Purpose:** a one-time, focused basis for the editorial templates in `knowledge/editorial_templates.json`.

**Why it was needed:** the Phase 2A articles were accurate, but they read as documentation, not marketing. This is
not research for each article. Each article uses the template that fits it, a small set of facts and the course
catalogue.

Labels:
- **[V]** measured here;
- **[R]** published source (listed at the end);
- **[J]** editorial judgement.

## 1. What our own data says about US readers [V]

**Search Console** (US, `sc-domain:cyberascent.com`; access reverified 9 Dec, see §5):
- The demand is course-intent queries for enterprise tools. Examples: "tableau course online", "hadoop training",
  "sharepoint application development", "sap s4 hana simple finance", "aws devops course online",
  "ssis training", "ab initio training", "oracle xstore pos training".
- These rank on page 4–7 (average position about 40–65) with almost no clicks.
- **What it means:** readers already search for these tools as something to learn. Articles should answer the
  learner's real questions:
  - what is it and why do teams use it;
  - what does the job look like;
  - how do I start;
  - what should I avoid;
  - which one should I learn.

  Each article should then hand the reader to the course. Product-documentation depth isn't what these readers
  asked for.

**GA4:**
- US engaged sessions are few and land on niche enterprise course pages.
- Blog readership is close to zero today (proposal v2 §5.1).
- So there is no engagement history to imitate yet. The templates start from market practice and will be tuned
  from Search Console and GA4 data as posts go live (proposal §18).

## 2. How competitors present the same topics [R]

**Sampled pages:**
- 8 Dec: 3 pages read in full (proposal §5.2: MindMajix, ACTE, igmGuru).
- 9 Dec: Simplilearn, "What is Tableau & How to Use It: An Easy Guide for Beginners". Three other US education
  pages (Coursera, DataCamp) returned 404 at their guessed URLs and weren't pursued further.

**Patterns that work and that we keep:**
- **Headlines:**
  - question form ("What is X"), paired with an outcome ("and how to use it");
  - a beginner qualifier;
  - the key words first, because long titles are cut off in results.
- **Structure:**
  - short H2 blocks, each covering one idea or one step;
  - numbered steps for tasks;
  - tables for reference material (editions, types);
  - a list of takeaways.
- **Technical depth:** UI steps and plain explanations; no code for beginner topics.
- **References:** inline links to the vendor and to related internal pages. No numbered references or
  bibliography.
- **Ending:**
  - a short wrap-up;
  - an invitation to comment;
  - one course call to action;
  - related reading.

**Patterns we deliberately avoid:**

| Pattern | Why we avoid it |
|---|---|
| A definition plus an unsourced authority claim as the opening ("X is a leading tool… rated a leader by …") | The weak, definition-first intro the review criticised |
| Five or more course banners per article, "Enroll now" blockquotes, urgency headlines ("Your career is around the corner!") | Conflicts with the brand's one-CTA rule and reads as advertising |
| Unsourced salary ranges, "100% placement", "updated 2026" stamps on stale pages | Banned or misleading under the client's claims list |
| Mixing "free" and paid-certification wording | The client policy keeps prices and fees out of content |

**Where CyberAscent can stand out (unchanged from §5.2):**
- accurate, current facts from primary sources;
- an honest ending that helps the reader;
- no hype.

The niche competitors are thin, not strong.

## 3. Engagement practices [R][J]

**Openings:**
- Open with a relatable moment or problem, then say why it matters, then the plain definition. The first lines
  decide whether a reader stays [R: practitioner sources; no controlled 2026 benchmark found].

**Headlines:**
- Use specific, benefit-led headlines that name the problem or the outcome. Generic "Best Practices for X"
  titles under-perform [R, anecdotal].
- No clickbait: the headline must be honoured by the article.

**Calls to action:**
- One clear, specific CTA that offers value outperforms generic or pushy ones [R: practitioner tests;
  third-party figures such as "+161% conversion" could not be traced to a primary source and are not relied on].
- **[J]** For CyberAscent the CTA set is:
  - the relevant course;
  - the whole catalogue;
  - a free demo class (approved claim) or an advisor.

**Closing question:**
- The website has a comment form for signed-in visitors (`blog-details.php`).
- So a specific, open question with "Share your thoughts in the comments below" is appropriate.
- No new comments system was added.

**Visuals:**
- A branded featured image on every post.
- A small diagram only where steps or parts matter.
- A comparison table for decisions.
- Never a forced technical diagram.

**Length:**
- Not a quality metric.
- The templates target 650–1,100 words; concise and complete beats long and repetitive.

## 4. Trending skills for US learners [R]

The 2026 signals agree on three things, even though no single authoritative US employer survey was found:
- **AI and machine learning:** Robert Half counts 49,200 AI, ML and data-science postings in 2025, up 163%.
- **Cybersecurity:** the most important skill to learn in 2026, according to Pluralsight's practitioner data.
- **Cloud:** the most common upskilling field, per Pluralsight.

CIO's 2026 guide adds data management and network and systems management.

**[J] Use:**
- These feed the trend and career templates as framing, for example "why cloud skills matter now".
- They are **never** stated as statistics in an article unless the figure is in that article's evidence pack and
  attributed in the sentence (claim rule).

## 5. Search Console reverified (9 Dec) [V]

The service account `ca-platform-reader@…` now sees both properties, each as a **restricted user**:
- `sc-domain:cyberascent.com`;
- `https://ai-ba.cyberascent.com/`.

The main domain property works:
- the baseline capture and the research collector ran on 9 Dec;
- the 90-day US query and page data are stored and used in topic scoring (US demand component).

The earlier "missing access" note in the completion report is closed. No new credential was needed.

## 6. AI disclosure and the article footer [R][J]

**Google:**
- AI-assisted content isn't against its guidelines.
- What matters is helpful, people-first content.
- It suggests telling readers how content was made **where they would reasonably expect it**.
- It advises against naming AI as the author.
- Who/How/Why is guidance, not a requirement.

**US law:**
- **FTC:** I found no general rule requiring AI-written blog articles to be labelled. FTC exposure for marketing
  content lies elsewhere:
  - fake or AI-generated reviews and testimonials (Consumer Review Rule);
  - endorsements;
  - content that suggests real people or experiences.

  The agent already never invents people, testimonials or experiences (blocking first-person rule).
- **State laws** (for example New York's synthetic-performer advertising law) cover synthetic people in ads, not
  articles.
- **EU AI Act Article 50:** excludes human-reviewed text under editorial responsibility. It's also outside the
  US-only scope.

**Client policy:** none found that requires a per-article statement.

**Decision (implemented):**
- **Byline:** the per-article footer is removed. Articles carry the organisational byline "CyberAscent Editorial
  Team". That's accurate: the content is produced and approved under the company's editorial process.
- **Provenance:** kept internally, in full:
  - package meta `provenance`;
  - model usage per call;
  - the approval, with version and hash;
  - the audit log.
- **No false claims:** no human authorship, personal experience or expert review is claimed.

**Recommended (needs the client and a website change, so not done):**
- One sitewide "How we create content" note, linked from the blog footer or the author line. This is the
  unobtrusive mechanism Google's guidance points to.

This isn't legal advice. The client may want counsel to confirm before scale.

## 7. Principles the templates encode

1. Start with the reader's situation, not a definition.
2. Explain why it matters before how it works.
3. Use plain words, explain each term once, and keep paragraphs short.
4. Use headings that promise something ("Running many tests without waiting all day"), not documentation labels.
5. Use examples that are clearly hypothetical ("Say your team…"). Never invent people or stories.
6. Show code or syntax only when it is the point.
7. Facts:
   - exact facts come from primary sources;
   - readers see a few natural links and a short further-reading list;
   - the numbered citations stay in the internal fact-check report.
8. End with a practical next step, then:
   - one or two genuinely related courses;
   - the catalogue;
   - a demo or advisor CTA;
   - a specific closing question.
9. Vary the template through the week so posts don't read alike.
10. Length follows the template's range; it is never a target to maximise.

## Sources

- Google Search Central, "Google Search's guidance about AI-generated content" (8 Feb 2023):
  https://developers.google.com/search/blog/2023/02/google-search-and-ai-content
- Google Search Central, "Using generative AI content on your website":
  https://developers.google.com/search/docs/fundamentals/using-gen-ai-content
- Search Engine Land, Google AI content guidance: https://searchengineland.com/google-search-ai-content-guidance-392840
- Holland & Knight, "The FTC's current approach to AI regulation" (Sep 2026):
  https://www.hklaw.com/en/insights/media-entities/2026/09/the-federal-trade-commissions-current-approach-to-ai-regulation
- JD Supra, "Advertising law compliance in 2026":
  https://www.jdsupra.com/legalnews/advertising-law-compliance-in-2026-five-1601317/
- Robert Half, "The state of US tech hiring": https://www.roberthalf.com/us/en/insights/landing-job/the-state-of-us-tech-hiring
- Pluralsight, "The most in-demand tech skills in 2026":
  https://www.pluralsight.com/resources/blog/upskilling/top-tech-skills-2026-with-tests
- Simplilearn, "What is Tableau & How to Use It" (structure only, read 9 Dec):
  https://www.simplilearn.com/tutorials/tableau-tutorial/what-is-tableau
- Themeisle, "Blog post titles": https://themeisle.com/blog/blog-post-titles/
- Easton Dev, "Tech blog conversion rate optimization" (practitioner; figures not independently verified):
  https://eastondev.com/blog/en/posts/media/20260512-tech-blog-conversion-rate-optimization/
