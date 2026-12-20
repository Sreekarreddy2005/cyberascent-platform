"""Compliance guard. Runs on every content version before an approver sees it.

Rules come from two places:
  * fixed platform rules (no prices, no payment talk) — CLAUDE.md rule 7, cannot be switched off
  * the client's banned-claims list in the knowledge base (kb_claims, kind = banned)

Each check returns {"rule", "ok", "note"} so the approval card can name the rule that failed.
"""
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Claim, Course

# Money amounts: never allowed anywhere, in any form (US and Indian notations).
_AMOUNT_PATTERNS = [
    r"(?:₹|\brs\.?|\binr|\$|\busd|€|£)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:k|lakh|lakhs|l|cr|crore))?",
    r"\d[\d,]*(?:\.\d+)?\s*(?:/-|rupees|rs\b|inr\b|dollars?|bucks)",
    r"\b\d{1,3}\s*%\s*off\b",
]
# Price and payment words. "Price"/"pricing" are also course topics (Salesforce Commerce Cloud "Catalog,
# Pricing, Inventory", SAP IS-U "Rates and Prices", SME Finance loan pricing), so those two are excused when
# they sit inside a recognised teaching phrase (TOPIC_RE). Everything else here is always blocked.
_PRICE_WORD_PATTERNS = [
    r"\b(?:prices?|pricing|fees?|tuition|discount(?:ed|s)?|offer price|emi|installments?|cashback)\b",
    r"\b(?:free of cost|pay (?:only|just|now)|payment plan|scholarships?)\b",
]
AMOUNT_RE = re.compile("|".join(f"(?:{p})" for p in _AMOUNT_PATTERNS), re.IGNORECASE)
PRICE_WORD_RE = re.compile("|".join(f"(?:{p})" for p in _PRICE_WORD_PATTERNS), re.IGNORECASE)
PRICE_RE = re.compile(f"{AMOUNT_RE.pattern}|{PRICE_WORD_RE.pattern}", re.IGNORECASE)  # strict: either
# Only the topic phrases that occur in the course catalogue, kept deliberately narrow: wording such as
# "pricing models" or "product pricing" could just as well be sales copy, so it stays blocked.
TOPIC_RE = re.compile(
    r"\bcatalog(?:ue)?s?,?\s+pricing\b|\bpricing,?\s+(?:and\s+)?inventory\b|\brates and prices\b"
    r"|\bpricing (?:procedures?|conditions?)\b|\b(?:loan|risk-based|transfer) pricing\b",
    re.IGNORECASE)


MAX_PATTERN = 400
# A cyberascent.com course link, or a bare relative /course/ link; other sites' /course/ paths are not ours.
_COURSE_LINK_RE = re.compile(r"(?:(?<![\w.-])(?:https?://)?(?:www\.)?cyberascent\.com|(?<![\w.~%/-]))"
                             r"/course/([A-Za-z0-9._%~-]+)", re.IGNORECASE)


def unsafe_pattern(p: str) -> str | None:
    """Why an admin-supplied banned-claim regex is refused, or None if it is acceptable.

    Python's `re` has no time limit, so a pattern with nested unbounded repetition such as `(a+)+` can stall
    every compliance check (catastrophic backtracking). Refused: back-references, nested unbounded repetition,
    and very long patterns. Bounded repetition such as `[^.\\n]{0,40}` stays allowed.
    """
    if len(p) > MAX_PATTERN:
        return f"pattern is longer than {MAX_PATTERN} characters"
    if re.search(r"\\[1-9]|\(\?P=", p):
        return "back-references are not allowed"
    stack, i, in_class = [False], 0, False  # stack: does the open group contain a repetition?
    while i < len(p):
        c = p[i]
        if c == "\\":
            i += 2
            continue
        if in_class:
            in_class = c != "]"
        elif c == "[":
            in_class = True
            if p[i + 1:i + 2] == "]" or p[i + 1:i + 3] == "^]":  # a literal ] right after [ or [^
                i += 2 if p[i + 1] == "]" else 3
                continue
        elif c == "(":
            stack.append(False)
        elif c == ")":
            inner = stack.pop() if len(stack) > 1 else False
            rest = p[i + 1:]
            unbounded = rest[:1] in ("*", "+") or re.match(r"\{\d*,\}", rest)
            if inner and unbounded:
                return "nested repetition such as (a+)+ can make every check hang"
            stack[-1] = stack[-1] or inner or rest[:1] in ("*", "+", "{")
        elif c in "*+" or (c == "{" and re.match(r"\{\d*,?\d*\}", p[i:])):
            stack[-1] = True
        i += 1
    return None


def _name_re(name: str) -> re.Pattern:
    """A course name as a whole phrase; spaces, hyphens and dashes between its words are interchangeable."""
    words = [re.escape(w) for w in re.split(r"[\s\-–—]+", name.strip()) if w]
    return re.compile(r"(?<![\w])" + r"[\s\-–—]+".join(words) + r"(?![\w])", re.IGNORECASE)


def _slug(url: str | None) -> str | None:
    m = _COURSE_LINK_RE.search(url or "")
    return m.group(1).lower().rstrip(".") if m else None


# Official salary statistics (approved 8 Dec 2026): a US-dollar figure is allowed only inside a sentence that
# (a) is about pay, (b) names the official source, and (c) promises nothing. Every other amount stays blocked.
_SALARY_WORD_RE = re.compile(r"\b(?:salar(?:y|ies)|wages?|median (?:annual |hourly )?pay|annual pay|"
                             r"earnings|compensation)\b", re.IGNORECASE)
_OFFICIAL_SOURCE_RE = re.compile(r"\b(?:Bureau of Labor Statistics|BLS|O\*NET|Occupational Employment and Wage "
                                 r"Statistics|OEWS|Occupational Outlook Handbook)\b")
_PROMISE_RE = re.compile(r"\b(?:guarantee[ds]?|assured|promise[ds]?|you(?:'ll| will) (?:earn|make|get)|"
                         r"can earn|could earn|will earn|earn up to|land a|placement|after (?:this|our|the) "
                         r"(?:course|training|program))\b", re.IGNORECASE)
_USD_RE = re.compile(r"(?:\$|\busd\s*)\s*\d[\d,]*(?:\.\d+)?(?:\s*k)?", re.IGNORECASE)
_ABBREV_RE = re.compile(r"\b(?:U\.S|e\.g|i\.e|etc|vs|approx|Inc|No|Dr|Mr|Ms)\.", re.IGNORECASE)
_PROMO_RE = re.compile(r"\b(?:courses?|training|classes|class|batch(?:es)?|enrol(?:l|ls|led|ling|ment)?|"
                       r"programs?|programmes?|certifications?|bootcamps?|curriculum|syllabus|instructor-led|"
                       r"demo|sign up|join|cyberascent|our|we)\b", re.IGNORECASE)


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of each sentence. Abbreviations such as "U.S." do not end a sentence."""
    masked = _ABBREV_RE.sub(lambda m: m.group(0).replace(".", "_"), text)
    spans, start = [], 0
    for m in re.finditer(r"(?<=[.!?])\s+|\n+", masked):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(text)))
    return [(a, b) for a, b in spans if b > a]


def _sentence_at(text: str, pos: int, spans: list[tuple[int, int]]) -> str:
    return next((text[a:b] for a, b in spans if a <= pos < b), text)


def is_official_salary_figure(sentence: str) -> bool:
    return bool(_SALARY_WORD_RE.search(sentence) and _OFFICIAL_SOURCE_RE.search(sentence)
                and not _PROMISE_RE.search(sentence))


def find_price(text: str, *, allow_salary: bool = True) -> re.Match | None:
    """First money amount or price/payment word that is not part of a course-topic phrase. With allow_salary,
    a US-dollar figure inside an attributed official salary statistic (BLS, O*NET) is not a price."""
    spans = sentence_spans(text) if allow_salary else []
    for m in AMOUNT_RE.finditer(text):
        if allow_salary and _USD_RE.fullmatch(m.group(0).strip()) \
                and is_official_salary_figure(_sentence_at(text, m.start(), spans)):
            continue
        return m
    topics = [t.span() for t in TOPIC_RE.finditer(text)]
    for w in PRICE_WORD_RE.finditer(text):
        if not any(a <= w.start() and w.end() <= b for a, b in topics):
            return w
    return None


@dataclass
class Check:
    rule: str
    ok: bool
    note: str

    def as_dict(self):
        return {"rule": self.rule, "ok": self.ok, "note": self.note}


def _snippet(text: str, m: re.Match) -> str:
    a, b = max(0, m.start() - 25), min(len(text), m.end() + 25)
    return ("…" if a else "") + text[a:b].strip() + ("…" if b < len(text) else "")


def run_checks(db: Session, title: str, body: str, meta: dict | None = None) -> list[dict]:
    text = f"{title}\n{body}"
    meta = meta or {}
    checks: list[Check] = []

    m = find_price(text)
    checks.append(Check("No prices or payment terms", m is None,
                        f"Found: “{_snippet(text, m)}”" if m else "No price, fee or discount found"))

    banned = db.scalars(select(Claim).where(Claim.kind == "banned", Claim.active.is_(True))).all()
    hits = []
    for c in banned:
        pattern = c.pattern or re.escape(c.text)
        # The loader refuses invalid and unsafe patterns; one stored before that check fails closed here rather
        # than silently weakening to a literal match or stalling the check.
        if c.pattern and unsafe_pattern(c.pattern):
            hits.append(f"“{c.text}” (its pattern is refused: {unsafe_pattern(c.pattern)}; fix the claims file)")
            continue
        try:
            hit = re.search(pattern, text, re.IGNORECASE)
        except re.error:
            hits.append(f"“{c.text}” (its pattern is not valid; fix the claims file)")
            continue
        if hit:
            hits.append(f"“{c.text}”")
    if banned:
        checks.append(Check("No banned claims", not hits,
                            ("Banned: " + ", ".join(hits)) if hits else f"Checked against {len(banned)} banned claims"))
    else:
        checks.append(Check("No banned claims", False,
                            "Banned-claims list not loaded yet: cannot pass until the client's list is in"))

    usable = db.scalar(select(Course.id).where(Course.review_status == "REVIEW").limit(1))
    checks.append(Check("Course catalogue available", usable is not None,
                        "Approved-for-review catalogue loaded" if usable else "Course catalogue not loaded yet"))

    # HOLD and INACTIVE courses (client course master) must never be promoted, by name or by link.
    # Names match as whole phrases (spaces and hyphens interchangeable); a name that is also the name of a usable
    # course is not counted. Every link to a cyberascent.com course page must lead to a usable course: links to
    # on-hold, inactive or unknown course pages fail.
    # A restricted course whose name is a technology or a role ("Cyber Security", "Microsoft Fabric", flag
    # generic_name) may be mentioned in passing, but never in a sentence that promotes training.
    rows = db.execute(select(Course.name, Course.review_status, Course.page_url, Course.flags)).all()
    usable_names = {n.lower() for n, s, _, _ in rows if s == "REVIEW"}
    slugs: dict[str, str] = {}
    for _, status, url, _ in rows:
        if (sl := _slug(url)) and slugs.get(sl) != "REVIEW":
            slugs[sl] = status
    named = []
    prose = re.sub(r"https?://\S+|\]\([^)]*\)", " ", text)  # names are matched in prose; links are checked below
    spans = sentence_spans(prose)
    for name, status, _, flags in rows:
        if status not in ("HOLD", "INACTIVE") or name.lower() in usable_names or len(name) < 3:
            continue
        what = "on hold" if status == "HOLD" else "inactive"
        for m in _name_re(name).finditer(prose):
            sentence = _sentence_at(prose, m.start(), spans)
            if "generic_name" in (flags or []) and not _PROMO_RE.search(sentence.replace(m.group(0), " ")):
                continue  # a passing technical mention
            named.append(f"“{name}” ({what}{', promoted' if 'generic_name' in (flags or []) else ''})")
            break
    # An SEO ticket names the pages it changes (meta "targets"); naming a page to fix it is not promoting it.
    exempt = {(_slug("https://www.cyberascent.com" + t) or "").lower() for t in (meta.get("targets") or [])
              if isinstance(t, str) and t.startswith("/")} if meta.get("type") == "seo_ticket" else set()
    for m in _COURSE_LINK_RE.finditer(text):
        sl = m.group(1).lower().rstrip(".")
        if sl in exempt:
            continue
        status = slugs.get(sl)
        if status != "REVIEW":
            what = {"HOLD": "on hold", "INACTIVE": "inactive"}.get(status, "not in the catalogue")
            named.append(f"link /course/{sl} ({what})")
    # The package declares the courses it promotes (links, call to action); each must be cleared (REVIEW).
    declared = meta.get("course_ids") or []
    if declared:
        status_by_id = dict(db.execute(select(Course.source_id, Course.review_status)
                                       .where(Course.source_id.in_([int(i) for i in declared]))).all())
        for cid in declared:
            if status_by_id.get(int(cid)) != "REVIEW":
                named.append(f"promoted course {cid} ({(status_by_id.get(int(cid)) or 'unknown').lower()})")
    if rows:
        checks.append(Check("Only courses cleared for marketing", not named,
                            ("Names or links a course that may not be promoted: " + ", ".join(named[:5])) if named
                            else "No on-hold, inactive or unknown course named or linked"))
    return [c.as_dict() for c in checks]


def passed(checks: list[dict]) -> bool:
    return all(c["ok"] for c in checks)
