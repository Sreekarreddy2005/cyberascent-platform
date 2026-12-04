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

# Currency amounts and price language, in the forms Indian ads actually use.
_PRICE_PATTERNS = [
    r"(?:₹|\brs\.?|\binr|\$|\busd|€|£)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:k|lakh|lakhs|l|cr|crore))?",
    r"\d[\d,]*(?:\.\d+)?\s*(?:/-|rupees|rs\b|inr\b|dollars?)",
    r"\b(?:price|pricing|fees?|discount(?:ed)?|offer price|emi|installments?|cashback)\b",
    r"\b\d{1,3}\s*%\s*off\b",
    r"\b(?:free of cost|pay (?:only|just|now))\b",
]
PRICE_RE = re.compile("|".join(f"(?:{p})" for p in _PRICE_PATTERNS), re.IGNORECASE)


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

    m = PRICE_RE.search(text)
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

    courses = db.scalar(select(Course.id).where(Course.active.is_(True)).limit(1))
    checks.append(Check("Course catalogue available", courses is not None,
                        "Active catalogue loaded" if courses else "Course catalogue not loaded yet"))
    return [c.as_dict() for c in checks]


def passed(checks: list[dict]) -> bool:
    return all(c["ok"] for c in checks)
