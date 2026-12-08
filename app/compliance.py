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


def find_price(text: str) -> re.Match | None:
    """First money amount or price/payment word that is not part of a course-topic phrase."""
    m = AMOUNT_RE.search(text)
    if m:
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


def run_checks(db: Session, title: str, body: str) -> list[dict]:
    text = f"{title}\n{body}"
    checks: list[Check] = []

    m = find_price(text)
    checks.append(Check("No prices or payment terms", m is None,
                        f"Found: “{_snippet(text, m)}”" if m else "No price, fee or discount found"))

    banned = db.scalars(select(Claim).where(Claim.kind == "banned", Claim.active.is_(True))).all()
    hits = []
    for c in banned:
        pattern = c.pattern or re.escape(c.text)
        try:
            hit = re.search(pattern, text, re.IGNORECASE)
        except re.error:
            hit = re.search(re.escape(c.text), text, re.IGNORECASE)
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

    # HOLD and INACTIVE courses (client course master) must never be promoted. A course is matched by its
    # full name as a whole phrase; names that are also the name of a usable course are not counted.
    blocked = db.execute(select(Course.name, Course.review_status)
                         .where(Course.review_status.in_(("HOLD", "INACTIVE")))).all()
    if blocked:
        usable_names = {n.lower() for n in db.scalars(select(Course.name).where(Course.review_status == "REVIEW"))}
        named = []
        for name, status in blocked:
            if name.lower() in usable_names or len(name) < 3:
                continue
            if re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text, re.IGNORECASE):
                named.append(f"“{name}” ({'on hold' if status == 'HOLD' else 'inactive'})")
        checks.append(Check("Only courses cleared for marketing", not named,
                            ("Names a course that may not be promoted: " + ", ".join(named[:5])) if named
                            else "No on-hold or inactive course named"))
    return [c.as_dict() for c in checks]


def passed(checks: list[dict]) -> bool:
    return all(c["ok"] for c in checks)
