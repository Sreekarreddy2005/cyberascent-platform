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
from app.compliance import AMOUNT_RE, find_price, unsafe_pattern
from app.models import BrandSetting, Claim, Course, User

COURSE_COLUMNS = ["source_id", "name", "category", "review_status", "duration", "mode", "audience", "outcomes",
                  "prerequisites", "certification", "vendor_exam_note", "page_url", "extraction_basis", "flags",
                  "review_notes", "active"]
REVIEW_STATUSES = ("REVIEW", "HOLD", "INACTIVE")
# How the client's files say "we do not know". Stored as missing, never as a fact.
MISSING = {"not recorded", "not explicitly recorded", "n/a", "na", "-", "—", "tbc", "unknown"}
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


def _val(v: str | None) -> str | None:
    v = (v or "").strip()
    return None if not v or v.lower() in MISSING else v


def load_courses(db: Session, raw: bytes, source: str, user: User | None) -> int:
    """Replace the course list. Accepts the client course master export (source_id, review_status, …) and
    the older minimal template (name, duration, mode). Rejects the whole file on any problem."""
    rows = _rows(raw, ["name", "duration", "mode"])
    problems, seen_slug, seen_id = [], set(), set()
    for i, r in enumerate(rows, start=2):
        if not r.get("name"):
            problems.append(f"Row {i}: name is empty")
        slug = _slug(r.get("name", ""))
        if slug in seen_slug:
            problems.append(f"Row {i}: duplicate course “{r['name']}”")
        seen_slug.add(slug)
        sid = r.get("source_id", "")
        if sid:
            if not sid.isdigit():
                problems.append(f"Row {i}: source_id must be a whole number")
            elif sid in seen_id:
                problems.append(f"Row {i}: duplicate source_id {sid}")
            seen_id.add(sid)
        status = (r.get("review_status") or "").upper()
        if status and status not in REVIEW_STATUSES:
            problems.append(f"Row {i}: review_status must be REVIEW, HOLD or INACTIVE")
        for col, val in r.items():
            if col not in COURSE_COLUMNS or not val or col in ("page_url", "review_notes", "flags"):
                continue
            # Syllabus excerpts may name pricing as a topic taught (e.g. SAP IS-U "Rates and Prices");
            # only money amounts are refused there. Every other field refuses price words too.
            hit = AMOUNT_RE.search(val) if col == "outcomes" else find_price(val, allow_salary=False)
            if hit:
                problems.append(f"Row {i}: column “{col}” contains a price or fee (“{hit.group(0)}”). Remove "
                                f"it: the platform never states prices.")
        if any(c in r and r[c] for c in ("price", "fee", "fees", "cost", "tuition")):
            problems.append(f"Row {i}: has a price/fee column. Remove that column.")
        url = r.get("page_url", "")
        if url and not url.startswith("https://www.cyberascent.com/"):
            problems.append(f"Row {i}: page_url must be a https://www.cyberascent.com/ address")
    if problems:
        raise LoadError(problems)
    db.execute(delete(Course))
    counts = dict.fromkeys(REVIEW_STATUSES, 0)
    for r in rows:
        status = (r.get("review_status") or "").upper()
        if not status:  # older template: the active column decides
            inactive = r.get("active", "yes").lower() in ("no", "n", "false", "0", "inactive")
            status = "INACTIVE" if inactive else "REVIEW"
        counts[status] += 1
        flags = [f.strip() for f in (r.get("flags") or "").split(";") if f.strip()]
        db.add(Course(slug=_slug(r["name"]), name=r["name"], category=_val(r.get("category")),
                      duration=_val(r.get("duration")), mode=_val(r.get("mode")),
                      audience=_val(r.get("audience")), outcomes=_val(r.get("outcomes")),
                      prerequisites=_val(r.get("prerequisites")), certification=_val(r.get("certification")),
                      page_url=_val(r.get("page_url")), active=status != "INACTIVE", source=source,
                      source_id=int(r["source_id"]) if r.get("source_id") else None, review_status=status,
                      review_notes=_val(r.get("review_notes")), vendor_exam_note=_val(r.get("vendor_exam_note")),
                      extraction_basis=_val(r.get("extraction_basis")), flags=flags))
    audit.record(db, "knowledge.courses_loaded", user=user,
                 detail={"rows": len(rows), "source": source, **{k.lower(): v for k, v in counts.items()}})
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
            else:
                if why := unsafe_pattern(r["pattern"]):
                    problems.append(f"Row {i}: pattern refused: {why}")
        if kind == "approved" and find_price(r.get("text", "")):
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
