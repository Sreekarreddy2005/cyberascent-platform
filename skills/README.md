# CyberAscent marketing skill library

Twelve reusable skills that hold the marketing domain knowledge of the CyberAscent platform, separately from the
application code. Each skill is a folder with a `SKILL.md` (metadata plus instructions) and optional
`references/`, `assets/` and `scripts/`, in the open Agent Skills format (agentskills.io specification).

**Status (20 Dec 2026): prepared only.** No agent loads these files yet. The running platform is unchanged: its
prompts, scoring, validators and compliance checks in `app/` are still what executes. Wiring skills into the
agents is a separate, later decision.

## The skills

| Group | Skill | Covers |
|---|---|---|
| Shared | [cyberascent-marketing-foundations](cyberascent-marketing-foundations/SKILL.md) | Brand, US audience, tone and style, content quality standard, business and conversion objectives |
| Shared | [cyberascent-course-catalogue](cyberascent-course-catalogue/SKILL.md) | Reading the course master, which courses may be promoted, course families and tiers, choosing courses to recommend |
| Shared | [marketing-compliance](marketing-compliance/SKILL.md) | Prices, approved and banned claims, guarantee wording, restricted courses, people and testimonials, approval binding, privacy |
| SEO and growth | [seo-opportunity-analysis](seo-opportunity-analysis/SKILL.md) | Strategy, keyword research and search intent, competitor and content gaps, opportunity scoring, performance analysis and continuous improvement |
| SEO and growth | [technical-seo-triage](technical-seo-triage/SKILL.md) | Interpreting crawl and audit findings, separating real defects from artefacts, fix and verification |
| SEO and growth | [on-page-seo](on-page-seo/SKILL.md) | Titles, descriptions, headings, structured data accuracy, internal linking, topical authority and hub pages |
| SEO and growth | [ai-search-visibility](ai-search-visibility/SKILL.md) | AEO and GEO, answer-first content, AI crawler policy, the question panel, brand authority and reputation |
| SEO and growth | [conversion-optimisation](conversion-optimisation/SKILL.md) | Funnel, calls to action, event tracking, enquiry measurement, experiments with small numbers |
| Blog and content | [editorial-planning](editorial-planning/SKILL.md) | Weekly plan, trending topic discovery, topic scoring, template selection, cadence |
| Blog and content | [blog-writing](blog-writing/SKILL.md) | Writing the article, plain technical explanation, headline and metadata, course recommendation, CTA, reader engagement |
| Blog and content | [editorial-review](editorial-review/SKILL.md) | Targeted fact verification and the editorial quality assessment before approval |
| Market intelligence | [market-intelligence](market-intelligence/SKILL.md) | US market and audience, trends, competitors, commercial opportunities, research-source selection, evidence interpretation |

### Why this grouping

- **By decision, not by topic.** A skill covers one kind of judgement made with one set of inputs. Keyword
  research, competitor gaps and performance review all end in the same output (a scored, evidenced opportunity),
  so they are one skill. Writing and reviewing are separate skills because the reviewer must not share the
  writer's assumptions.
- **Shared facts once.** Brand, catalogue and compliance rules are used by nearly every task. They live in three
  shared skills that the others name as prerequisites, instead of being repeated.
- **No skill for its own sake.** Headline writing, course recommendation and CTAs are steps inside
  `blog-writing`; metadata, internal linking and hubs are one `on-page-seo` skill because they change the same
  pages under the same approval.
- **Twelve is small enough to keep current.** Every skill names the platform file it summarises, so a change has
  one obvious place to update.

## Sources of truth

Skills summarise and explain; they do not replace the platform's data. **When a skill and a source below disagree,
the source wins** and the skill must be corrected.

| Source | Holds |
|---|---|
| `knowledge/brand.csv` | Brand facts: positioning, market, language, tone, CTA rule, certificate wording |
| `knowledge/claims.csv` | Approved claims and banned-claim patterns, with the wording to use instead |
| `knowledge/editorial_templates.json` | The six editorial templates |
| `knowledge/sources.csv` | Curated research sources per course |
| `knowledge/geo_questions.csv` | The 40-question AI answer panel |
| Course master (client spreadsheet, loaded into the `courses` table; not in Git) | Course names, categories, status (REVIEW / HOLD / INACTIVE), facts |
| `app/compliance.py` | The authoritative price, claims and restricted-course checks |
| `app/seo/families.py`, `app/seo/audit.py`, `app/seo/opportunities.py` | Course families and tiers, the 33 audit checks, opportunity scoring |
| `app/research/topics.py`, `app/blog/*` | Topic scoring, template selection, writing rules, validators, learning loop |
| `docs/editorial-research-2026-12.md`, `docs/proposals/2026-12-20-wave-3-growth-strategy.md` | The research and decisions behind the rules |
| `cyberascent/CLAUDE.md` (website repo) | Client decisions and authorisation boundary |

## Design standards used

- **Format:** Agent Skills specification. `name` 1–64 characters, lowercase letters, digits and single hyphens,
  equal to the folder name; `description` up to 1,024 characters, third person, saying what the skill does and
  when to use it; optional `license`, `compatibility` and `metadata` (string values). Body under 500 lines;
  longer material in `references/`, linked one level deep from `SKILL.md`.
- **Model-independent.** No instruction assumes a particular model, vendor, tool name or context size. Inputs
  and outputs are plain text or JSON; output schemas are JSON Schema files under `assets/`. Steps that need code
  (scoring, checks) point to the deterministic implementation; a model is used for judgement and wording only.
- **Same section order in every skill:** Purpose; When to use; Inputs; Procedure; Decision criteria; Output;
  Quality acceptance; Example; Limitations; References.
- **One vocabulary.** Evidence labels: **[V]** verified from our own data, **[R]** researched from an external
  source, **[J]** judgement. Strength classes for tactics: **E** established, **H** helpful, **X** experimental,
  **O** optional, **N** not recommended. Confidence: high / medium / low. Course status: REVIEW (may be promoted),
  HOLD and INACTIVE (never promoted).
- **Dated facts stay out of instructions.** Anything that can change (search-engine features, competitor
  observations, figures) sits in a reference file under a "Facts as of" heading with its date.

## Checking the library

```
python3 skills/scripts/validate_skills.py
```

It checks every skill's frontmatter against the specification, the folder name, the body length, that every
linked file exists and that every JSON schema parses. Run it after any edit. (The reference validator,
`skills-ref validate <skill-folder>` from the agentskills project, performs the frontmatter checks too.)

## Maintaining

- Change a rule in its source of truth first (knowledge file or code), then update the skill that summarises it,
  in the same piece of work, and record it in `CLAUDE.md`.
- Every skill carries `metadata.updated`; change it when the skill changes.
- Before any agent uses a skill, test it against real tasks with each model that will run it (at least three
  evaluation cases per skill: a normal case, an edge case and a case where the right answer is "do nothing").
