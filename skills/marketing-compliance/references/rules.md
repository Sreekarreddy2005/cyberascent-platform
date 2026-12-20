# Compliance rules in full

Summary of `knowledge/claims.csv`, `app/compliance.py`, `app/blog/validators.py` and the client decisions in
`cyberascent/CLAUDE.md`. Those sources win on any difference.

Contents: 1 Prices and payment · 2 Banned claims · 3 Approved claims · 4 Courses · 5 People, experience and
disclosure · 6 Actions that need separate approval · 7 Privacy in tracking · 8 Approval binding

## 1. Prices and payment

Never allowed, in any form, anywhere (title, body, metadata, alt text, tags, social copy):

- **Money amounts** in any currency or notation: `$499`, `USD 500`, `₹20,000`, `Rs. 15000`, `20k`, `2 lakh`,
  `500 dollars`, `15000/-`, `20% off`.
- **Price and payment words:** price, pricing, fee(s), tuition, discount, offer price, EMI, instalments,
  cashback, free of cost, pay only / pay now, payment plan, scholarship.

Exceptions (narrow):
- Course-topic phrases from the syllabus: "catalog, pricing and inventory", "rates and prices", "pricing
  procedures/conditions", "loan / risk-based / transfer pricing".
- A US-dollar figure inside an **official salary statistic attributed in the same sentence** (BLS, O*NET), with
  no promise attached.

Price, fee and enrolment questions are always routed to an advisor call.

## 2. Banned claims

Each category, what it catches, and the wording to use instead (from `claims.csv`):

| Banned | Catches, for example | Use instead |
|---|---|---|
| Job guarantee or guaranteed placement | "100% placement", "job guaranteed", "assured interview" | Placement assistance and interview preparation |
| Job, interview or employment within a fixed period | "hired within 90 days" | Career-focused preparation and guidance |
| Guaranteed salary, hike, promotion or stability | "guaranteed salary hike" | Build skills for higher-responsibility roles; verified salary information separately |
| Unsupported superiority | "No. 1", "best training institute", "market leader", "top-rated" | Practical, career-focused live online training |
| Guaranteed exam pass or vendor certification | "100% pass", "pass on your first attempt" | Course completion certificate; verified vendor exam preparation where available |
| Unverified accreditation, partnership or trainer credentials | "official partner", "accredited by", "in partnership with" | State only verified credentials and relationships |
| Fabricated ratings, stories or statistics | "95% of our students", "rated 4.9/5", "trusted by Fortune 500" | Authentic, documented evidence and permitted learner feedback |
| Unverified salary figures or hiring trends | "six-figure salary", "12 LPA package" | Current, attributable data for the geography and role |
| Misleading free or hidden-cost wording | "completely free course", "no hidden costs" | Accurate wording ("Free demo classes" is approved where offered) |
| False urgency | "only 5 seats left", "hurry", "closing soon" | Only genuine batch availability or deadlines |
| Training presented as a job | "we're hiring", "job openings", "walk-in interviews" | Clearly identify the service as training |

**Guarantee wording on existing course pages:** stays on the live site (client decision, 8 Dec 2026); never
reused by any agent.

## 3. Approved claims

Use only these selling points, with their conditions: live online instructor-led training; practical training and
assignments; real-time projects; interview preparation; resume preparation; placement assistance and career
guidance (support, not a promise); recorded sessions where available; free demo classes where offered; certified
trainers (verified only); post-training support within scope; flexible batch timings from those available; course
completion certificate (CyberAscent's, not a vendor's); salary, demand and outcome statements only with current,
independent evidence; testimonials only if authentic and permitted.

## 4. Courses

- Only `REVIEW` courses may be promoted, named in a promoting sentence or linked.
- `HOLD` and `INACTIVE` courses: never, by name or link. Names match as whole phrases; hyphens and spaces are
  interchangeable.
- A course whose name is also a technology (`generic_name` flag) may be mentioned in passing, not promoted.
- Links to a cyberascent.com `/course/…` page must lead to a `REVIEW` course; unknown course pages fail.

## 5. People, experience and disclosure

- No invented people, learner stories, testimonials, quotes, case studies or results.
- No first-person experience ("in my experience", "we have placed", "our students tell us").
- Hypothetical examples must read as hypothetical ("Say your team…").
- Byline: "CyberAscent Editorial Team". No claim of human authorship, expert review or personal experience that is
  not true. Provenance (models used, approvals) is kept internally.
- US awareness (not legal advice): the FTC's rules on fake or AI-generated reviews and on endorsements are where
  marketing-content risk lies; no US rule found requiring AI-assisted articles to be labelled (Dec 2026).

## 6. Actions that need separate approval

Stop and raise these; never assume approval:

- Any change to the live website, production deployment or live database change.
- Publishing, posting, emailing or sending anything (approval of the exact version first).
- Any outreach, review request, directory submission or account creation on a third-party site.
- Any paid service, paid API or subscription.
- Any action on the company WhatsApp number.
- Anything touching a domain other than cyberascent.com (the hosting account holds others).

Never: buying links, link exchanges, private blog networks, fake or incentivised reviews, automated outreach,
community spam.

## 7. Privacy in tracking

- Events carry no personal data: no names, emails, phone numbers, form contents or query strings with personal
  data. Link targets for phone and WhatsApp are not sent.
- Honour Global Privacy Control (treat as consent denied).
- Campaign tags (UTM) identify campaigns, never people.

## 8. Approval binding

- Approval applies to one exact version (content hash). Any edit returns the item to pending.
- At release, the system re-verifies the approval, version and hash and re-runs compliance.
- Approvers are the marketing owners (Uma, Srinivas). An administrator cannot approve (separation of duties).
