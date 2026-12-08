"""Turn the client's course master workbook into the course CSV the knowledge-base loader accepts.

    uv run --no-project --with openpyxl==3.1.5 python scripts/build_course_csv.py \\
        ../cyberascent/docs/CyberAscent_Course_Master_Sreekar.xlsx knowledge/course_decisions.csv \\
        data/knowledge/courses.csv

openpyxl is used only by this offline conversion step (run with `--with`), not by the platform itself.

What it does, and nothing more:
  * reads "Course master" (headers on row 5) and "Inactive - exclude", and checks the counts against the
    workbook's own Overview sheet (176 active, 25 inactive)
  * keeps "Not recorded" / "Not explicitly recorded" as missing, never as a fact
  * keeps the client's REVIEW / HOLD flags; inactive records become INACTIVE
  * applies `course_decisions.csv`: client-confirmed text corrections, same-name de-duplication, flags.
    Every decision carries its reason; an unknown course ID or action stops the build
  * flags learning text that still looks cut off (exactly 255 characters, or ending in , or ;)
The workbook is never modified.
"""
import csv
import sys
from pathlib import Path

MISSING = {"not recorded", "not explicitly recorded", "batch / trainer dates not recorded", ""}
ACTIONS = {"drop", "set_status", "set_outcomes", "clear_audience", "add_flag"}
OUT_COLUMNS = ["source_id", "name", "category", "review_status", "duration", "mode", "audience", "outcomes",
               "prerequisites", "certification", "vendor_exam_note", "page_url", "extraction_basis", "flags",
               "review_notes", "active"]


def _clean(v) -> str:
    s = "" if v is None else str(v).strip()
    return "" if s.lower() in MISSING else s


def _sheet(wb, name: str) -> list[dict]:
    rows = list(wb[name].iter_rows(values_only=True))
    header = [_clean(h) for h in rows[4][1:]]  # row 5; column A is empty
    out = []
    for r in rows[5:]:
        vals = list(r[1:])
        if vals and vals[0] not in (None, ""):
            out.append({h: ("" if v is None else str(v).strip()) for h, v in zip(header, vals, strict=False)})
    return out


def _overview(wb) -> dict:
    out = {}
    for r in wb["Overview"].iter_rows(values_only=True):
        if len(r) > 2 and r[1] and r[2] is not None:
            out[str(r[1]).strip()] = str(r[2]).strip()
    return out


def looks_truncated(text: str) -> bool:
    return len(text) == 255 or text.rstrip()[-1:] in (",", ";")


def build(workbook: Path, decisions_path: Path) -> list[dict]:
    import openpyxl  # offline tool only

    wb = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
    active, inactive, overview = _sheet(wb, "Course master"), _sheet(wb, "Inactive - exclude"), _overview(wb)
    want_a, want_i = int(overview["Active course records"]), int(overview["Inactive records"])
    if (len(active), len(inactive)) != (want_a, want_i):
        raise SystemExit(f"Count mismatch: read {len(active)} active / {len(inactive)} inactive, "
                         f"workbook says {want_a} / {want_i}")

    courses: dict[str, dict] = {}
    for r in active:
        status = r["Review status"].upper()
        if status not in ("REVIEW", "HOLD"):
            raise SystemExit(f"Course {r['Course ID']}: unexpected review status {r['Review status']!r}")
        flags = ["outcomes_excerpt"]
        if "appears in source" in r["Vendor exam note"]:
            flags.append("vendor_exam_unverified")
        courses[r["Course ID"]] = {
            "source_id": r["Course ID"], "name": r["Course name"], "category": _clean(r["Category"]),
            "review_status": status, "duration": _clean(r["Duration"]), "mode": _clean(r["Delivery mode"]),
            "audience": _clean(r["Target audience (source)"]),
            "outcomes": _clean(r["What students learn (source extract)"]),
            "prerequisites": "", "certification": _clean(r["Certificate"]),
            "vendor_exam_note": _clean(r["Vendor exam note"]), "page_url": _clean(r["Source course URL"]),
            "extraction_basis": _clean(r["Extraction basis"]), "flags": flags,
            "review_notes": _clean(r["Review notes"]), "active": "yes"}
    for r in inactive:
        if r["Course ID"] in courses:
            raise SystemExit(f"Course {r['Course ID']} is both active and inactive")
        blank = dict.fromkeys(("duration", "mode", "audience", "outcomes", "prerequisites", "certification",
                               "vendor_exam_note", "extraction_basis"), "")
        courses[r["Course ID"]] = {
            **blank, "source_id": r["Course ID"], "name": r["Course name"], "category": _clean(r["Category"]),
            "review_status": "INACTIVE", "page_url": _clean(r["Source course URL"]), "flags": [],
            "review_notes": _clean(r["Action"]), "active": "no"}

    dropped = set()
    with decisions_path.open(encoding="utf-8") as f:
        for i, d in enumerate(csv.DictReader(f), start=2):
            sid, action, value, reason = d["source_id"], d["action"], d["value"], d["reason"]
            if action not in ACTIONS or not reason:
                raise SystemExit(f"Decision row {i}: unknown action {action!r} or missing reason")
            if sid not in courses:
                raise SystemExit(f"Decision row {i}: course {sid} is not in the workbook")
            c = courses[sid]
            if action == "drop":
                dropped.add(sid)
            elif action == "set_status":
                if value not in ("REVIEW", "HOLD", "INACTIVE"):
                    raise SystemExit(f"Decision row {i}: status must be REVIEW, HOLD or INACTIVE")
                c["review_status"] = value
            elif action == "set_outcomes":
                c["outcomes"] = value
                c["flags"].append("recovered_from_site_db")
            elif action == "clear_audience":
                c["audience"] = ""
                c["flags"].append("audience_field_held_topics")
            elif action == "add_flag":
                c["flags"].append(value)
            c["review_notes"] = "; ".join(x for x in (c["review_notes"], f"Decision: {reason}") if x)

    out = []
    for sid, c in courses.items():
        if sid in dropped:
            continue
        if c["outcomes"] and looks_truncated(c["outcomes"]):
            c["flags"].append("source_truncated")
        c["flags"] = ";".join(dict.fromkeys(c["flags"]))
        out.append(c)
    names = [c["name"].lower() for c in out]
    if len(names) != len(set(names)):
        raise SystemExit("Two kept courses share a name; add a decision for them")
    return out


def main(argv: list[str]) -> None:
    if len(argv) != 4:
        raise SystemExit(__doc__)
    rows = build(Path(argv[1]), Path(argv[2]))
    dest = Path(argv[3])
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=OUT_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    by = {}
    for r in rows:
        by[r["review_status"]] = by.get(r["review_status"], 0) + 1
    trunc = [r["source_id"] for r in rows if "source_truncated" in r["flags"]]
    print(f"Wrote {len(rows)} courses to {dest}: {by}. Still cut off: {trunc or 'none'}")


if __name__ == "__main__":
    main(sys.argv)
