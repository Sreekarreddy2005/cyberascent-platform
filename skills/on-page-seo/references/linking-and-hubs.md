# Internal linking, topical authority and hub pages

From `app/seo/opportunities.py` (internal_link, hub), `app/blog/pipeline.py` (`naturalize`, recommendation) and
the Wave 3 strategy section 8.

## Internal links

- **Direction that matters most:** blog article → its course page → related courses. Every article ends with one or
  two course links (see `blog-writing`).
- **Anchor text** names the destination ("Tricentis Tosca training"), never "click here", "learn more", "this
  page" or a single generic word.
- **Only real pages:** course pages of `REVIEW` courses (their `page_url`), `/all-courses`, `/book-demo.html`,
  `/contact-us.html`, published blog posts. Never a guessed URL.
- **In articles,** at most about 4 natural in-text links to sources, plus the ending links.
- **Course to course:** link related courses in the same family or category, where a learner would plausibly go
  next (Selenium Java → API Testing is weaker than Selenium Java → Selenium Python).
- **Tier-1 course pages with few inbound links** get links from related course pages and articles first.

## Topical authority (clusters)

A cluster = a family's course pages + supporting articles that answer the questions around them, all linked to each
other. Build it by adding articles to the blog plan (comparisons, role guides, explainers), not by creating thin
pages.

| Cluster | Course pages | Supporting articles (examples) | Hub? |
|---|---|---|---|
| Financial crime tech (Actimize, AML) | 1 after URL consolidation | What is NICE Actimize; SAM vs RCM; AML analyst skills | No |
| Retail POS (Xstore) | 2 | Xstore architecture; the Xstore developer role | No |
| ETL and data governance | 6 | Tool comparisons; governance roles | Yes, if demand confirms |
| Test automation | 9 | Codeless vs coded; framework guides | Yes |
| SAP finance | 6 | Module explainers; career paths | Yes, if demand confirms |
| Salesforce | 8 | Role guides | Later |

## Hub pages

- **Only when** the family has at least 4 promotable courses **and** a distinct family-level query exists.
- **URL:** a new address `/training/<family>`; needs a website-change approval. Existing URLs never move.
- **Content:** what the family covers, who it is for, a list of the family's courses with links, answer-first
  questions from verified facts. No prices, no claims beyond approved ones.
- **Preview** the hub in the portal for approval; it goes live only with the website change.
