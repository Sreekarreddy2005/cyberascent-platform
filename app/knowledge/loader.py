"""Loads the client's knowledge files (CSV, UTF-8; save Excel sheets as "CSV UTF-8").

Templates with the expected headings are in `knowledge_templates/`. Each load replaces the previous set from
the same file kind, is all-or-nothing, and is audited. Any row containing a price is refused (rule 7).
"""
import csv
import io
import re

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import audit
from app.compliance import PRICE_RE
from app.models import BrandSetting, Claim, Course, User

COURSE_COLUMNS = ["name", "category", "duration", "mode", "audience", "outcomes", "prerequisites", "certification",
                  "page_url", "active"]
CLAIM_COLUMNS = ["kind", "text", "pattern", "note"]
BRAND_COLUMNS = ["key", "value"]


class LoadError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems[:5]))
        self.problems = problems


def _rows(raw: bytes, required: list[str]) -> list[dict]:
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in required if c not in headers]
    if missing:
        raise LoadError([f"Missing column(s): {', '.join(missing)}. Use the template headings."])
    out = []
    for row in reader:
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        if any(clean.values()):
            out.append(clean)
    if not out:
        raise LoadError(["The file has no rows"])
    return out


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:120]


def load_courses(db: Session, raw: bytes, source: str, user: User | None) -> int:
    rows = _rows(raw, ["name", "duration", "mode"])
    problems, seen = [], set()
    for i, r in enumerate(rows, start=2):
        if not r.get("name"):
            problems.append(f"Row {i}: name is empty")
        slug = _slug(r.get("name", ""))
        if slug in seen:
            problems.append(f"Row {i}: duplicate course “{r['name']}”")
        seen.add(slug)
        for col, val in r.items():
            if col in COURSE_COLUMNS and col != "page_url" and val and PRICE_RE.search(val):
                problems.append(f"Row {i}: column “{col}” contains a price or fee. Remove it: the platform "
                                f"never states prices.")
        if any(c in r and r[c] for c in ("price", "fee", "fees", "cost")):
            problems.append(f"Row {i}: has a price/fee column. Remove that column.")
    if problems:
        raise LoadError(problems)
    db.execute(delete(Course))
    for r in rows:
        db.add(Course(slug=_slug(r["name"]), name=r["name"], category=r.get("category") or None,
                      duration=r.get("duration") or None, mode=r.get("mode") or None,
                      audience=r.get("audience") or None, outcomes=r.get("outcomes") or None,
                      prerequisites=r.get("prerequisites") or None, certification=r.get("certification") or None,
                      page_url=r.get("page_url") or None,
                      active=(r.get("active", "yes").lower() not in ("no", "n", "false", "0", "inactive")),
                      source=source))
    audit.record(db, "knowledge.courses_loaded", user=user, detail={"rows": len(rows), "source": source})
    return len(rows)


def load_claims(db: Session, raw: bytes, source: str, user: User | None) -> dict:
    rows = _rows(raw, ["kind", "text"])
    problems = []
    for i, r in enumerate(rows, start=2):
        kind = r.get("kind", "").lower()
        if kind not in ("approved", "banned"):
            problems.append(f"Row {i}: kind must be “approved” or “banned”")
        if not r.get("text"):
            problems.append(f"Row {i}: text is empty")
        if r.get("pattern"):
            try:
                re.compile(r["pattern"])
            except re.error as e:
                problems.append(f"Row {i}: pattern is not valid ({e})")
        if kind == "approved" and PRICE_RE.search(r.get("text", "")):
            problems.append(f"Row {i}: an approved claim cannot mention a price")
    if problems:
        raise LoadError(problems)
    db.execute(delete(Claim))
    counts = {"approved": 0, "banned": 0}
    for r in rows:
        kind = r["kind"].lower()
        counts[kind] += 1
        db.add(Claim(kind=kind, text=r["text"], pattern=r.get("pattern") or None, note=r.get("note") or None,
                     source=source))
    audit.record(db, "knowledge.claims_loaded", user=user, detail={**counts, "source": source})
    return counts


def load_brand(db: Session, raw: bytes, source: str, user: User | None) -> int:
    rows = _rows(raw, BRAND_COLUMNS)
    db.execute(delete(BrandSetting))
    for r in rows:
        db.add(BrandSetting(key=r["key"][:64], value={"value": r["value"]}, source=source))
    audit.record(db, "knowledge.brand_loaded", user=user, detail={"rows": len(rows), "source": source})
    return len(rows)


LOADERS = {"courses": load_courses, "claims": load_claims, "brand": load_brand}
