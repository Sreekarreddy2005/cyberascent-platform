# Review rubric

## Deterministic checks

From `app/blog/validators.py` and `app/compliance.py`. In the platform these run as code; a package with any failed
blocking check never reaches the human approver.

| Check | Rule | Severity |
|---|---|---|
| One H1 | The title is the only H1; the body starts at H2 | block |
| Content sections | At least 3 H2 sections, excluding FAQ, next steps and sources | block |
| Title length | 20–70 characters | block |
| SEO title length | 20–60 characters with the brand suffix | block |
| Meta description length | 70–155 characters | block |
| Meta description, preferred | 120–155 characters | warn |
| Slug format | Lowercase words and hyphens, 3–80 characters | block |
| Keyword in title | At least one keyword term | block |
| Keyword in the opening | All but one keyword term | block |
| Keyword in an H2 | At least one | warn |
| Not thin | At least 500 words | block |
| Within the template's range | 90% of the minimum to 125% of the maximum | warn |
| Links | https, allow-listed hosts, sources or cleared course pages only; no shorteners | block |
| Storable characters | Only characters the website's database can store (no emoji, no ₹) | block |
| No invented first-person experience | None of the first-person patterns | block |
| Filler phrases | At most 2 (more than 4 blocks) | warn / block |
| No close copying | No 10-word run copied from a source | block |
| Readability | Average sentence at most 26 words | warn |
| No prices or payment terms | `marketing-compliance` | block |
| No banned claims | `marketing-compliance` | block |
| Only promotable courses | `marketing-compliance` | block |

## Quality assessment

Score 1 (poor) to 5 (excellent), with a one-line reason each.

| Dimension | 5 looks like | 2 or less looks like |
|---|---|---|
| Reader value | Answers the reader's real question early; they can act afterwards | Generic; could be about any tool |
| Opening | Starts from a recognisable situation, says why it matters, then defines | Definition or authority claim first; scene-setting filler |
| Structure | H2s promise something; logical order; lists and tables where useful | Documentation labels; walls of text |
| Clarity | Each term explained once; one idea per sentence | Jargon unexplained; long, tangled sentences |
| Voice | Friendly, confident, "you", no hype; US English | Salesy, hype words, labels the reader |
| SEO basics | Keyword in title, opening and an H2; metadata accurate to the content | Keyword missing; description promises what the article lacks |
| Engagement | Template's device present; specific closing question | No takeaway; generic question |

Pass needs every dimension at 3 or more. Two or more dimensions at 3 → pass with notes for the approver.

## Common repairs

| Problem | Repair |
|---|---|
| Definition-first opening | Move the definition after one sentence on the reader's problem and one on why it matters |
| Unsupported specific | Cut the detail to what the source states, or remove the sentence |
| Close copy | Rewrite in plain words, keeping the citation |
| Hype or filler | Delete the phrase; say the specific thing instead |
| Long description | Cut the least important clause; keep the keyword and the promise |
