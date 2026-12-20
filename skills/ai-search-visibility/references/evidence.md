# What the evidence supports (AEO / GEO)

Strength classes: **E** established, **H** helpful, **X** experimental, **O** optional, **N** not recommended.

## Facts as of 20 December 2026

From the Wave 3 strategy, section 10 (sources listed there). Re-check before relying on any row; this field
changes quickly.

| Technique | Evidence | Class |
|---|---|---|
| Indexable, snippet-eligible, crawlable pages; internal links; good page experience | Google: no special optimisation is needed for AI Overviews and AI Mode beyond normal Search eligibility | E |
| Unique, useful, people-first content | Google's guidance on AI features and helpful content | E |
| Being in Bing's index (powers Copilot); Bing Webmaster Tools AI performance report | Bing AI Performance report (public preview, Feb 2026) | E |
| Allow AI search crawlers (OAI-SearchBot, PerplexityBot, Claude-SearchBot) | Vendor documentation: blocking them removes the site from those answers | E (the site allows all today; keep) |
| AI training crawlers (GPTBot, ClaudeBot, Google-Extended, CCBot) | Separate from search visibility per vendor documentation | Client policy decision; no visibility effect expected |
| User-requested fetchers (ChatGPT-User, Perplexity-User, Claude-User) | robots.txt may not apply | Inform the client; no action |
| Answer-first structure, question headings, tables, cited statistics | GEO paper (KDD 2024): up to 40% visibility gain in a benchmark, 37% on Perplexity; domain-dependent | X (already partly in blog templates) |
| Organization and Course markup | Course info rich result retired (Sept 2025); markup still machine-readable; no ranking effect | H, for accuracy only |
| FAQPage markup for rich results | FAQ rich results retired (7 May 2026) | N for rich results; emit only where real Q&A exists |
| llms.txt | Google says Search does not use it; studies show crawlers rarely request it | N (cheap to add later if evidence changes) |
| Brand mentions and citations on third-party sites | Industry correlation studies; plausible, not guaranteed | H |
| IndexNow | Supported by Bing, Yandex, Naver, Seznam, Yep; **not by Google** | O (needs a key file on the website) |

## Answer-first writing

1. The first sentence answers the question.
2. Then the detail that a reader needs to act: who, how, what it takes.
3. Lists for steps or parts; a table for comparisons.
4. Facts from verified sources only; attribute statistics in the sentence.
5. 40–80 words per answer block; one question per block.
