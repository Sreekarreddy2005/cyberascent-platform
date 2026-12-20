"""The growth agent's opportunity engine (Wave 3 proposal §13): audit findings + search intelligence + catalogue →
scored recommendations, each with the exact change (where one exists), evidence, effort, risk, how it is measured,
who approves it, and how it is rolled back.

Deterministic. Copy (titles, descriptions, answer blocks) is built from verified catalogue facts only: no outcomes,
no placement or salary claims, no prices, and nothing from the existing guarantee wording (client decision).
Score = business fit 25 + demand 20 + intent 15 + winnability 15 + conversion 10 + confidence 10, minus effort and
risk penalties. The weights are a starting point, revisited at the monthly calibration.
"""
import math
import re
from collections import defaultdict
from decimal import Decimal
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit as audit_log
from app.compliance import find_price, passed, run_checks
from app.models import Course, SeoCrawl, SeoFinding, SeoPage, SeoRecommendation, Topic
from app.security import utcnow
from app.seo import intel
from app.seo.crawl import page_type
from app.seo.families import BY_ID, family_of

EFFORT_PENALTY = {"S": 0, "M": 5, "L": 10}
RISK_PENALTY = {"low": 0, "medium": 3, "high": 8}
BUCKETS = ("critical", "quick_win", "growth", "authority", "long_term", "experimental", "low_value")
INFO_INTENT = re.compile(r"\b(what is|what are|how to|how do|vs\.?|versus|tutorial|interview|questions|salary|"
                         r"jobs?|certification|exam|syllabus|roadmap|career|become|learn|guide|examples?)\b", re.IGNORECASE)
TRANSACTIONAL = re.compile(r"\b(training|course|classes|online|institute|bootcamp)\b", re.IGNORECASE)
# Checks whose fix is a metadata or consolidation recommendation (handled by those kinds, not as a technical task).
COVERED = {"duplicate_title", "duplicate_description", "location_stuffed_title", "title_length", "description_length",
           "missing_description", "missing_title", "duplicate_course", "duplicate_content"}
ALLOWED_FIELDS = {"title", "meta_description", "canonical", "h1", "robots_meta", "redirect_301",
                  "jsonld_course_description", "faq_block", "internal_link", "hub_page", "sitemap", "task"}
# Page-type titles for pages that today carry the shared location-list title. Plain, verifiable, no claims.
PAGE_TITLES = {
    "/": ("Live Online Enterprise Software Training | CyberAscent",
          ("Live, instructor-led online training in enterprise software, data, cloud and testing for working "
          "professionals in the US. Book a demo or talk to an advisor.")),
    "/blog.html": ("CyberAscent Blog: IT Skills and Career Guides",
                   ("Practical guides on enterprise software skills, certifications and IT careers from the "
                   "CyberAscent training team.")),
    "/all-courses": ("All Courses: Live Online IT Training | CyberAscent",
                     ("Browse CyberAscent's live, instructor-led online courses in ERP, CRM, data, cloud, BI and test "
                     "automation. Book a demo or talk to an advisor.")),
    "/about-us.html": ("About CyberAscent | Live Online IT Training",
                       ("CyberAscent provides live, instructor-led online IT training for US working professionals, "
                        "with hands-on projects, interview preparation and career guidance.")),
    "/contact-us.html": ("Contact CyberAscent | Talk to a Training Advisor",
                         ("Questions about a course, schedule or enrollment? Contact CyberAscent and a training advisor "
                          "will get back to you about our live online IT courses.")),
    "/book-demo.html": ("Book a Demo Class | CyberAscent Live IT Training",
                        ("Book a live demo session for a CyberAscent course: meet the trainer, see how classes run and "
                         "ask about the syllabus and batch timings before you decide.")),
    "/upcoming-demos.html": ("Upcoming Live Demo Sessions | CyberAscent",
                             ("See upcoming live demo sessions for CyberAscent's online IT courses and reserve a place "
                              "to meet the trainer and preview the course before enrolling.")),
    "/success-stories.html": ("Learner Success Stories | CyberAscent",
                              ("Read feedback from learners who trained with CyberAscent's live online IT courses, "
                               "with hands-on projects, interview preparation and career guidance.")),
    "/enrollnow.html": ("Enroll in a Live Online IT Course | CyberAscent",
                        ("Enroll in a CyberAscent live online course: choose your course and a preferred demo time, and "
                         "a training advisor will confirm the schedule with you.")),
    "/privacy-policy.html": ("Privacy Policy | CyberAscent Online IT Training",
                             ("How CyberAscent collects, uses and protects the personal information you share through "
                              "this website, its enquiry forms and course enrollment.")),
    "/terms.html": ("Terms of Use | CyberAscent Online IT Training",
                    ("The terms and conditions that apply when you use the CyberAscent website, its enquiry forms and "
                     "its live online IT training services.")),
    "/services/corporate-training": ("Corporate IT Training for Teams | CyberAscent",
                                     ("Live, instructor-led online IT training for corporate teams, tailored to your "
                                      "tools, projects and schedule, from enterprise software to cloud and data.")),
    "/services/customized-training": ("Customized Online IT Training | CyberAscent",
                                      ("Training plans built around your goals: CyberAscent tailors live online IT "
                                       "courses to your current skills, target role and available schedule.")),
    "/services/career-counselling": ("IT Career Counseling | CyberAscent",
                                     ("Talk to a CyberAscent advisor about IT career paths, the skills employers ask "
                                      "for and which live online course fits your background and goals.")),
    "/services/counselling-training": ("Career Counseling and Training | CyberAscent",
                                       ("Career counseling paired with live online training: CyberAscent helps you "
                                        "choose a course that fits your goals and supports you through it.")),
    "/services/evaluations-projects": ("Skill Evaluations and Real-Time Projects | CyberAscent",
                                       ("Practice on real-time project scenarios and get skill evaluations during "
                                        "CyberAscent's live online IT training, so you can explain your work with "
                                        "confidence.")),
    "/services/career-marketing-placement-assistance": (
        "Placement Assistance and Career Guidance | CyberAscent",
        ("Resume preparation, interview practice and placement assistance from CyberAscent, subject to your "
         "readiness and the opportunities available.")),
}
# Not proposed: pricing pages (no prices, ever), the self-service invoice and payment page (dormant payment code) and
# current openings (job data from another domain's database, out of scope).


# --- copy built from verified facts ----------------------------------------------------------------------

def core_name(name: str) -> str:
    """Course name without marketing tails: "Oracle Xstore Training Online | … | Cyber Ascent" → "Oracle Xstore"."""
    n = re.split(r"\s+[|–—]\s+|\s+-\s+(?=[A-Z])", name.strip())[0]
    n = re.sub(r"\b(training|online|course|certification)\b", " ", n, flags=re.IGNORECASE)
    n = " ".join(n.split()).strip(" -–|,")
    if name.strip().isupper():  # a shouted name; a vendor's own capitals ("ACCELQ", "SAP FICO") stay as written
        n = " ".join(w if len(w) <= 3 else w.title() for w in n.split())
    return n or name.strip()


TITLE_ISSUES = {"duplicate_title", "location_stuffed_title", "title_length", "missing_title"}
DESC_ISSUES = {"duplicate_description", "description_length", "missing_description"}
_TERM = re.compile(r"[a-z0-9][a-z0-9+#]*")
GENERIC_TERMS = {"training", "online", "course", "courses", "certification", "certified", "class", "classes",
                 "cyber", "ascent", "cyberascent", "live", "instructor", "led", "program", "the", "and", "for", "with",
                 "in", "of", "to", "a", "an", "on", "best", "near", "me", "us", "usa"}


def missing_query_terms(course: Course, queries: list[dict], current_title: str | None) -> list[str]:
    """Words people search for this page that its title lacks. Kept only when the verified course name or category
    already contains them, so a title never says something the course master does not (no salary, jobs or fees)."""
    verified = f"{course.name} {course.category or ''}"
    verified_terms = set(_TERM.findall(verified.lower()))
    have = set(_TERM.findall((current_title or "").lower()))
    out: list[str] = []
    for r in queries:
        for t in _TERM.findall(r["query"].lower()):
            if t in verified_terms and t not in have and t not in GENERIC_TERMS and len(t) > 1:
                m = re.search(rf"\b{re.escape(t)}\b", verified, re.IGNORECASE)
                word = m.group(0) if m else t
                if word not in out:
                    out.append(word)
    return out[:2]


def trim_description(text: str | None, limit: int = 160, floor: int = 110) -> str | None:
    """Shorten the page's own description instead of replacing it: drop trailing sentences, then trailing list
    items. None when it cannot be kept between floor and limit."""
    t = " ".join((text or "").split())
    if len(t) <= limit:
        return None
    t = t.replace('\\"', '"').replace("\\'", "'")  # backslashes left by the site's addslashes on save
    if (t.count('"') + t.count("“") + t.count("”")) % 2:
        t = t.strip('"“” ')  # an unmatched quote left by the site's 255-character cut
    sentences = re.split(r"(?<=[.!?])\s+", t)
    while len(sentences) > 1 and len(" ".join(sentences)) > limit:
        sentences.pop()
    t = " ".join(sentences)
    if len(t) <= limit:
        return t if len(t) >= floor else None
    parts = [re.sub(r"^(and|or)\s+", "", x) for x in t.rstrip(".!? ").split(", ")]
    if len(parts) < 4 or any(len(x.split()) > 6 for x in parts[1:]):
        return None  # not a list of short items: a comma inside a sentence is not a place to cut
    while len(parts) > 3:
        parts.pop()
        cand = ", ".join(parts[:-1]) + " and " + parts[-1] + "."
        if len(cand) <= limit:
            return cand if len(cand) >= floor else None
    return None


def shorten_title(title: str | None, limit: int = 60, floor: int = 30) -> str | None:
    """Shorten the page's own title instead of replacing it: brand spelt as one word, then "Course" dropped from
    middle segments, then middle segments dropped. None when that does not bring it within limits."""
    t = " ".join((title or "").split())
    if not t:
        return None
    t = re.sub(r"\bCyber\s+Ascent\b", "CyberAscent", t)
    segs = t.split(" | ")
    steps = [segs]
    if len(segs) > 2:
        trimmed = [segs[0]] + [re.sub(r"\s+(Course|Courses|Training)$", "", x) for x in segs[1:-1]] + [segs[-1]]
        steps += [trimmed, [segs[0], segs[-1]]]
    for st in steps:
        cand = " | ".join(x for x in st if x)
        if floor <= len(cand) <= limit:
            return cand
    return None


def course_title(course: Course, extra: list[str] | tuple = ()) -> str:
    c = core_name(course.name)
    words = set(_TERM.findall(c.lower()))
    add = [w for w in extra if w.lower() not in words]
    if add:
        label = f"{c} {' '.join(add)}"
        for t in (f"{label} Training Online | CyberAscent", f"{label} Training | CyberAscent"):
            if len(t) <= 60:
                return t
    return course_title_for(c)


def course_title_for(c: str) -> str:
    for t in (f"{c} Training Online | Live Instructor-Led | CyberAscent", f"{c} Training Online | CyberAscent",
              f"{c} Training | CyberAscent"):
        if len(t) <= 60:
            return t
    return f"{c[:44]} Training | CyberAscent"


def course_description(course: Course) -> str:
    c = core_name(course.name)
    live = "live" in (course.mode or "").lower()
    first = f"{'Live, instructor-led' if live else 'Online'} {c} training online for working professionals in the US."
    cert = " Includes a CyberAscent completion certificate." if course.certification else ""
    tail = " Book a demo or talk to an advisor about the next batch."
    short = f"{'Live, instructor-led' if live else 'Online'} {c} training online for US professionals."
    for d in (first + cert + tail, short + cert + " Book a demo or talk to an advisor.", first + tail,
              short + " Book a demo or talk to an advisor.", first):
        if len(d) <= 160:
            return d
    return d[:157].rsplit(" ", 1)[0] + "…"


def course_faq(course: Course) -> list[dict]:
    """Answer-first questions from verified facts only (HLD SEO-07). FAQ markup earns no rich result since
    7 May 2026; the block is for people and answer engines."""
    c = core_name(course.name)
    out = []
    if course.mode:
        out.append({"q": f"Is the {c} training live or self-paced?",
                    "a": f"It is {course.mode.lower().replace('–', '-')}: you attend scheduled sessions with an "
                         "instructor and can ask questions as you go."})
    if course.certification:
        out.append({"q": f"Do I get a certificate after the {c} course?",
                    "a": f"Yes. You receive a {course.certification} when you complete the course."})
    if course.audience:
        out.append({"q": f"Who is the {c} course for?", "a": course.audience.strip()[:300]})
    if course.duration:
        out.append({"q": f"How long is the {c} course?", "a": f"{course.duration.strip()}."})
    out.append({"q": f"How do I find out when the next {c} batch starts?",
                "a": "Book a demo or talk to an advisor: they will explain the schedule and what the course "
                     "covers."})
    return out


def faq_html(items: list[dict]) -> str:
    from html import escape
    parts = ['<section class="ca-faq"><h2>Questions about this course</h2>']
    for it in items:
        parts.append(f"<h3>{escape(it['q'])}</h3><p>{escape(it['a'])}</p>")
    parts.append("</section>")
    return "".join(parts)


# --- scoring ----------------------------------------------------------------------------------------------

SLUG_STOP = {"training", "online", "course", "courses", "certification", "cyber", "ascent", "cyberascent", "and",
             "ndash", "the", "with", "for", "in", "of", "to", "new", "program", "masterclass"}


def _core(slug: str) -> frozenset[str]:
    return frozenset(t for t in slug.lower().split("-") if t and t not in SLUG_STOP)


def match_course_slug(dead: str, live: list[str]) -> str | None:
    """The one live course a dead course slug obviously meant, or None when it is not obvious.
    Deterministic and conservative: same meaningful words (data-science-training → data-science), or one live slug
    that extends the dead one (okta → okta-iam). Truncated slugs ending in "-" and anything ambiguous are left to a
    person: a wrong redirect is worse than a 404."""
    dead = dead.strip("/").lower()
    core = _core(dead)
    if not core or dead.endswith("-") or dead in live:
        return None
    same = sorted({s for s in live if _core(s) == core})
    if len(same) == 1:
        return same[0]
    if same:
        return None
    if sum(len(t) for t in core) >= 4:
        ext = sorted({s for s in live if s.startswith(dead + "-")})
        if len(ext) == 1:
            return ext[0]
    return None


def score(*, tier: int, impressions: float = 0, organic: float = 0, intent: str = "commercial",
          position: float | None = None, form_starts: float = 0, confidence: str = "high",
          effort: str = "S", risk: str = "low", non_course: bool = False) -> tuple[Decimal, dict]:
    fit = 15 if non_course else {1: 25, 2: 12, 3: 3}[tier]
    demand = min(20, round(4 * math.log10(1 + impressions) + 6 * math.log10(1 + organic), 1))
    intent_pts = {"transactional": 15, "commercial": 11, "informational": 6, "site": 10}[intent]
    if position is None:
        win = 5
    else:
        win = 15 if position <= 10 else 12 if position <= 20 else 6 if position <= 50 else 2
    conv = min(10, round(5 * math.log10(1 + form_starts) * 2, 1))
    conf = {"high": 10, "medium": 6, "low": 3}[confidence]
    comp = {"business_fit": fit, "demand": demand, "intent": intent_pts, "winnability": win, "conversion": conv,
            "confidence": conf, "effort_penalty": -EFFORT_PENALTY[effort], "risk_penalty": -RISK_PENALTY[risk]}
    return Decimal(str(round(max(0, sum(comp.values())), 2))), comp


def bucket(kind: str, sc: Decimal, *, severity: str | None = None, tier: int = 2, effort: str = "S") -> str:
    if severity in ("critical", "high"):
        return "critical"
    if tier == 3:
        return "low_value"
    if kind == "authority":
        return "authority"
    if kind in ("hub",):
        return "long_term"
    if kind == "aeo":
        return "experimental"
    if sc >= 55 and effort == "S":
        return "quick_win"
    return "growth" if sc >= 35 else "low_value"


# --- generation -------------------------------------------------------------------------------------------

def _latest_crawl(db: Session) -> SeoCrawl | None:
    return db.scalar(select(SeoCrawl).where(SeoCrawl.status == "done").order_by(SeoCrawl.id.desc()).limit(1))


def _courses_by_url(db: Session) -> dict[str, Course]:
    out = {}
    for c in db.scalars(select(Course).where(Course.page_url.is_not(None))):
        out[(c.page_url or "").rstrip("/")] = c
    return out


# Client decision (8 Dec): nothing is removed from existing course pages, including the guarantee wording. A change
# that would replace text containing it is not proposed; the client decides separately (docs/OPEN-ITEMS.md 2.29).
GUARANTEE_RE = re.compile(r"\bguarantee", re.IGNORECASE)


def replaces_guarantee(change: dict) -> bool:
    return bool(change.get("before")) and bool(GUARANTEE_RE.search(str(change.get("before"))))


class _Builder:
    def __init__(self, db: Session):
        self.db = db
        self.recs: dict[str, dict] = {}
        self.held_guarantee: list[str] = []

    def add(self, *, key: str, kind: str, title: str, issue: str, action: str, benefit: str, effort: str, risk: str,
            measurement: str, approval: str, rollback: str, score_kw: dict, family: str | None = None,
            target_url: str | None = None, evidence: dict | None = None, proposal: dict | None = None,
            dependencies: str = "", severity: str | None = None):
        if proposal and proposal.get("changes"):
            kept = [c for c in proposal["changes"] if not replaces_guarantee(c)]
            if len(kept) < len(proposal["changes"]):
                self.held_guarantee.append(target_url or key)
                if not kept:
                    return
                proposal = {**proposal, "changes": kept}
        sc, comp = score(effort=effort, risk=risk, **score_kw)
        for ch in (proposal or {}).get("changes", []):
            assert ch["field"] in ALLOWED_FIELDS, ch["field"]
        self.recs[key] = {"kind": kind, "family": family, "target_url": target_url, "title": title[:300], "issue": issue,
                              "evidence": evidence or {}, "action": action, "benefit": benefit, "effort": effort, "risk": risk,
                              "dependencies": dependencies, "measurement": measurement, "approval": approval,
                              "rollback": rollback, "score": sc, "components": comp,
                              "bucket": bucket(kind, sc, severity=severity, tier=score_kw.get("tier", 2), effort=effort),
                              "proposal": proposal or {}, "dedupe_key": key[:200]}


def generate(db: Session) -> dict:
    """Rebuild the open recommendation list. Decided recommendations (ticketed, sent, dismissed, done) are kept as
    they are; proposals that no longer apply are removed."""
    crawl = _latest_crawl(db)
    snap = intel.latest(db)
    pages = db.scalars(select(SeoPage).where(SeoPage.crawl_id == crawl.id)).all() if crawl else []
    by_url = {p.url.rstrip("/"): p for p in pages}
    courses = _courses_by_url(db)
    perf = {r["url"].rstrip("/"): r for r in intel.page_table(db, snap)} if snap else {}
    ga = intel.ga_by_path(db, snap) if snap else {}
    qp = intel.query_pages(db, snap) if snap else []
    top_queries: dict[str, list[dict]] = defaultdict(list)
    for r in qp:
        if not r["branded"]:
            top_queries[r["page"].rstrip("/")].append(r)
    findings = db.scalars(select(SeoFinding).where(SeoFinding.status.in_(("open", "ticketed")))).all()
    finding_by_url: dict[str, list[SeoFinding]] = defaultdict(list)
    for f in findings:
        for u in [f.url] + list((f.evidence or {}).get("urls") or []):
            if u:
                finding_by_url[u.rstrip("/")].append(f)
    b = _Builder(db)
    inbound: dict[str, int] = defaultdict(int)
    for p in pages:
        for link in p.links or []:
            inbound[link.rstrip("/")] += 1
    existing_titles = {(p.title or "").lower() for p in pages}

    # 1. Metadata: course pages of usable courses, Tier-1 first; plus pages with the shared location title.
    for url, p in by_url.items():
        if p.status != 200 or not p.fingerprint:
            continue
        path = urlsplit(url).path or "/"
        pf = perf.get(url, {})
        g = ga.get(path, {})
        fs = finding_by_url.get(url, [])
        meta_issues = sorted({f.check for f in fs if f.check in COVERED - {"duplicate_course", "duplicate_content"}})
        if page_type(url) == "course":
            course = courses.get(url)
            if course is None or course.review_status != "REVIEW":
                continue  # HOLD, INACTIVE or unknown courses are never promoted
            fam = family_of(url, course.name)
            tier = fam.tier if fam else 2
            if tier == 3 or not (tier == 1 or pf.get("impressions", 0) >= 20 or meta_issues):
                continue
            q = sorted(top_queries.get(url, []), key=lambda r: -r["impressions"])[:5]
            # Change only what is wrong: a field with an audit issue, or a title missing a verified word people
            # search for. A sound title or description is left as the client wrote it.
            terms = missing_query_terms(course, [r for r in q if r["impressions"] >= 10], p.title)
            changes = []
            if set(meta_issues) & TITLE_ISSUES or not p.title or terms:
                only_long = (set(meta_issues) & TITLE_ISSUES == {"title_length"} and len(p.title or "") > 60
                             and not terms)
                new_title = (only_long and shorten_title(p.title)) or course_title(course, terms)
                if new_title.lower() in existing_titles - {(p.title or "").lower()}:
                    new_title = f"{core_name(course.name)} Course Online | CyberAscent"[:60]
                if (p.title or "") != new_title:
                    changes.append({"url": url, "field": "title", "before": p.title, "after": new_title})
            if set(meta_issues) & DESC_ISSUES or not p.meta_description:
                new_desc = None
                if "duplicate_description" not in meta_issues:
                    trimmed = trim_description(p.meta_description)
                    if trimmed and passed(run_checks(db, "", trimmed)):
                        new_desc = trimmed  # keep the client's own words, shortened
                new_desc = new_desc or course_description(course)
                if (p.meta_description or "") != new_desc:
                    changes.append({"url": url, "field": "meta_description", "before": p.meta_description,
                                    "after": new_desc})
            if not changes or any(find_price(c["after"]) for c in changes):
                continue
            fields = {c["field"] for c in changes}
            what = ("title and description" if len(fields) == 2 else
                    "title" if "title" in fields else "description")
            b.add(key=f"metadata:{path}", kind="metadata", family=fam.id if fam else None, target_url=url,
                  title=f"Specific {what} for {core_name(course.name)}",
                  issue=("Current title: “" + (p.title or "none") + "”. " +
                         (f"Issues: {', '.join(i.replace('_', ' ') for i in meta_issues)}. " if meta_issues else "") +
                         (f"Searchers use “{' '.join(terms)}”, which the title lacks. " if terms else "") +
                         f"US search: {pf.get('impressions', 0):.0f} impressions, {pf.get('clicks', 0):.0f} clicks "
                         f"in 90 days."),
                  action=f"Replace the page {what} with the version below (built from the verified course master"
                         + (", or the page's own description shortened" if "meta_description" in fields else "")
                         + "). Fields without an issue are left as they are.",
                  benefit="A title and snippet that name the course and the live format raise click-through for "
                          "the impressions the page already gets.",
                  effort="S", risk="low",
                  measurement="US click-through and clicks for this URL in Search Console, 28 days before vs after.",
                  approval="Marketing owner (Uma or Srinivas) approves the exact text; production needs the "
                           "client's written approval for website changes.",
                  rollback="Approve the generated rollback ticket: it restores the previous title and description.",
                  dependencies="Applied by the site's developer (or the publishing endpoint once deployed).",
                  score_kw={"tier": tier, "impressions": pf.get("impressions", 0), "organic": g.get("organic", 0),
                                "intent": "transactional", "position": pf.get("position"),
                                "form_starts": g.get("form_start", 0), "confidence": "high"},
                  evidence={"queries": [{k: r[k] for k in ("query", "impressions", "clicks", "position")} for r in q],
                            "findings": meta_issues, "course_id": course.source_id, "course": course.name},
                  proposal={"changes": changes, "targets": [path], "course_ids": []})
        elif path in PAGE_TITLES and any(f.check in ("location_stuffed_title", "duplicate_title",
                                                     "duplicate_description") for f in fs):
            t, d = PAGE_TITLES[path]
            changes = [{"url": url, "field": "title", "before": p.title, "after": t}]
            if (p.meta_description or "") != d:
                changes.append({"url": url, "field": "meta_description", "before": p.meta_description, "after": d})
            b.add(key=f"metadata:{path}", kind="metadata", target_url=url,
                  title=f"Own title for {path if path != '/' else 'the home page'}",
                  issue=f"Title “{p.title}” lists US states and is shared with other pages.",
                  action="Replace the title (and description) with a page-specific version.",
                  benefit="Removes a spam-like pattern from the most visited pages and makes each page's purpose "
                          "clear in results.",
                  effort="S", risk="low", severity=None,
                  measurement="Branded and non-branded click-through for this URL, 28 days before vs after.",
                  approval="Marketing owner approves the text; production needs the client's written approval.",
                  rollback="Approve the generated rollback ticket.",
                  score_kw={"tier": 2, "impressions": pf.get("impressions", 0), "organic": g.get("organic", 0),
                                "intent": "site", "position": pf.get("position"), "confidence": "high", "non_course": True},
                  evidence={"findings": meta_issues}, proposal={"changes": changes, "targets": [path]})

    # 2. Consolidation: two URLs for one course → one 301 plan, keeping the URL with the most evidence.
    for f in findings:
        if f.check not in ("duplicate_course", "duplicate_content"):
            continue
        urls = [u for u in (f.evidence or {}).get("urls", []) if page_type(u) == "course"]
        if len(urls) < 2:
            continue

        def weight(u):
            c = courses.get(u.rstrip("/"))
            return (c is not None and c.review_status == "REVIEW",
                    perf.get(u.rstrip("/"), {}).get("impressions", 0) + 10 * ga.get(urlsplit(u).path, {}).get(
                        "organic", 0))
        keep = max(urls, key=weight)
        fam = family_of(*urls)
        changes = [{"url": u, "field": "redirect_301", "before": "200", "after": keep} for u in urls if u != keep]
        b.add(key=f"consolidate:{f.fingerprint[:16]}", kind="consolidate", family=fam.id if fam else None,
              target_url=keep, severity="high",
              title=f"Merge duplicate course URLs into {urlsplit(keep).path}",
              issue=f.detail.split(" Fix:")[0],
              action="301-redirect the other URLs to the kept one; update internal links and the sitemap.",
              benefit="Search signals and enquiries stop splitting across copies of the same course.",
              effort="M", risk="high",
              measurement="Only the kept URL appears in Search Console for the course's queries within 4–8 weeks.",
              approval="Marketing owner approves; a redirect plan needs the client's written approval "
                       "(CLAUDE.md rule 4 covers blog URLs; course URLs follow the same practice).",
              rollback="Remove the redirect rules; both URLs answer again.",
              dependencies="The site developer adds the rules (.htaccess or routes).",
              score_kw={"tier": fam.tier if fam else 2,
                            "impressions": sum(perf.get(u.rstrip("/"), {}).get("impressions", 0) for u in urls),
                            "organic": sum(ga.get(urlsplit(u).path, {}).get("organic", 0) for u in urls),
                            "intent": "transactional", "confidence": "high"},
              evidence={"urls": urls, "finding": f.id}, proposal={"changes": changes,
                                                                    "targets": [urlsplit(u).path for u in urls]})

    # 2b. Dead course URLs that obviously meant a live course → one exact 301 each (applied automatically on approval
    # through the website's course-redirect field; the website refuses a slug any course uses).
    live_slugs = sorted({urlsplit(p.url).path.split("/course/", 1)[1].strip("/") for p in pages
                         if page_type(p.url) == "course" and p.status == 200 and not p.redirects})
    redirected: set[int] = set()
    for f in findings:
        if f.check != "broken_url" or not f.url or urlsplit(f.url).path.startswith("/index.php"):
            continue
        path = urlsplit(f.url).path
        if not path.startswith("/course/"):
            continue
        target = match_course_slug(path.split("/course/", 1)[1], live_slugs)
        if not target:
            continue
        keep = f"https://www.cyberascent.com/course/{target}"
        ev = f.evidence or {}
        pf = perf.get(f.url.rstrip("/"), {})
        fam = family_of(f.url, keep)
        redirected.add(f.id)
        b.add(key=f"redirect:{path}", kind="redirect", family=fam.id if fam else None, target_url=keep,
              severity="high",
              title=f"Redirect dead {path} to /course/{target}",
              issue=f"{path} answers {ev.get('status', 404)}"
                    + (f"; linked from {len(ev.get('linked_from') or [])} page(s)" if ev.get("linked_from") else "")
                    + (f"; {pf.get('impressions', 0):.0f} US impressions in Search Console" if pf.get("impressions")
                       else "") + f". The live course is /course/{target}.",
              action=f"301-redirect {path} to /course/{target}.",
              benefit="Visitors and search engines reach the live course instead of an error page; links to the old "
                      "URL count for the live one.",
              effort="S", risk="low",
              measurement="The old URL answers 301 to the live course (checked automatically); the 404 finding "
                          "closes on the next crawl.",
              approval="Marketing owner approves; production execution needs the client's written approval.",
              rollback="Approve the generated rollback ticket: the redirect is removed and the old URL answers "
                       "404 again.",
              score_kw={"tier": fam.tier if fam else 2, "impressions": pf.get("impressions", 0),
                        "organic": ga.get(path, {}).get("organic", 0), "intent": "transactional",
                        "confidence": "high"},
              evidence={"finding": f.id, "status": ev.get("status"), "linked_from": ev.get("linked_from") or [],
                        "match": "same words" if _core(target) == _core(path.split("/course/", 1)[1])
                        else "live slug extends the old one"},
              proposal={"changes": [{"url": f.url, "field": "redirect_301", "before": str(ev.get("status", 404)),
                                     "after": keep}], "targets": [path]})

    # 3. Technical tasks: one per check, all affected URLs listed.
    by_check: dict[str, list[SeoFinding]] = defaultdict(list)
    for f in findings:
        if f.check not in COVERED and f.check != "template_change" and f.id not in redirected:
            by_check[f.check].append(f)
    from app.seo.audit import CHECKS, SEVERITY_ORDER
    for check, fs in by_check.items():
        sev = min((f.severity for f in fs), key=SEVERITY_ORDER.get)
        urls = sorted({u for f in fs for u in ([f.url] if f.url else []) + list((f.evidence or {}).get("urls", []))})
        fix = CHECKS[check][2]
        effort = "S" if check in ("sitemap_no_lastmod", "ai_crawler_policy", "h1_multiple", "canonical_missing",
                                  "sitemap_redirect") else "M"
        b.add(key=f"technical:{check}", kind="technical", severity=sev,
              title=CHECKS[check][1] + (f" ({len(urls)} URL{'s' if len(urls) != 1 else ''})" if urls else ""),
              issue=_issue_lines(fs),
              action=fix, benefit="Removes a technical obstacle to crawling, indexing or understanding the page.",
              effort=effort, risk="low" if check not in ("noindex_in_sitemap", "index_php_duplicate") else "medium",
              measurement="The finding is resolved by the next weekly crawl.",
              approval="Marketing owner approves the task; the site developer applies it.",
              rollback="Developer reverts the change; the next crawl re-opens the finding.",
              dependencies="Firewall whitelisting first" if check == "firewall_blocked" else "Site developer.",
              score_kw={"tier": 2, "intent": "site", "confidence": "high", "non_course": True,
                            "impressions": sum(perf.get(u.rstrip("/"), {}).get("impressions", 0) for u in urls)},
              evidence={"findings": [f.id for f in fs], "urls": urls[:50]},
              proposal={"changes": [{"url": None, "field": "task", "before": None, "after": fix}],
                        "findings": [f.id for f in fs], "targets": [urlsplit(u).path for u in urls[:50]]})

    # 4. Content gaps: informational US queries we appear for without a page that answers them → blog topics.
    blog_paths = {urlsplit(p.url).path for p in pages if page_type(p.url) == "blog_post"}
    gaps: dict[str, dict] = {}
    for r in qp:
        if r["branded"] or r["impressions"] < 10 or not INFO_INTENT.search(r["query"]) or r["tier"] == 3:
            continue
        if r["path"] in blog_paths:
            continue
        g = gaps.setdefault(r["query"], {"query": r["query"], "impressions": 0, "position": r["position"],
                                         "pages": [], "family": r["family"], "tier": r["tier"]})
        g["impressions"] += r["impressions"]
        g["pages"].append(r["path"])
        g["position"] = min(g["position"], r["position"])
    for q, g in sorted(gaps.items(), key=lambda kv: -kv[1]["impressions"])[:25]:
        fam = BY_ID.get(g["family"]) if g["family"] else None
        course = next((courses.get(("https://www.cyberascent.com" + p).rstrip("/")) for p in g["pages"]
                       if courses.get(("https://www.cyberascent.com" + p).rstrip("/"))), None)
        b.add(key=f"content_gap:{q}", kind="content_gap", family=g["family"],
              title=f"Article answering “{q}”",
              issue=f"US searchers see us for “{q}” ({g['impressions']:.0f} impressions, best position "
                    f"{g['position']:.0f}) but land on {', '.join(g['pages'][:3])}, which does not answer it.",
              action="Send to the blog agent's Gate 1 topics: an answer-first article linking the related course.",
              benefit="Captures the informational query and passes readers to the course page.",
              effort="M", risk="low",
              measurement="Impressions and position for the query on the new article; clicks to the course page.",
              approval="Gate 1 (topic) and Gate 2 (article) as for every blog post.",
              rollback="Unpublish the article (existing withdraw).",
              score_kw={"tier": fam.tier if fam else 2, "impressions": g["impressions"], "intent": "informational",
                            "position": g["position"], "confidence": "medium"},
              evidence={**g, "course_id": course.source_id if course else None,
                        "course": course.name if course else None,
                        "course_url": course.page_url if course else None})

    # 5. Internal links: Tier-1 course pages with impressions but almost no internal links in.
    for url, p in by_url.items():
        course = courses.get(url)
        if page_type(url) != "course" or course is None or course.review_status != "REVIEW":
            continue
        fam = family_of(url, course.name)
        if not fam or fam.tier != 1 or inbound.get(url, 0) > 3:
            continue
        sources = sorted({s.url for s in pages if s.url.rstrip("/") != url and s.status == 200
                          and family_of(s.url, s.title or "") == fam and url not in [x.rstrip("/") for x in
                                                                                       s.links or []]})[:5]
        if not sources:
            continue
        anchor = f"{core_name(course.name)} training"
        changes = [{"url": s, "field": "internal_link", "before": None, "after": f"{url} | {anchor}"}
                   for s in sources]
        pf = perf.get(url, {})
        b.add(key=f"internal_link:{urlsplit(url).path}", kind="internal_link", family=fam.id, target_url=url,
              title=f"Link related pages to {core_name(course.name)}",
              issue=f"{inbound.get(url, 0)} internal link(s) point here; related pages in the same family do not.",
              action=f"Add a contextual link with the anchor “{anchor}” on each source page.",
              benefit="Helps search engines and readers find the course from related content.",
              effort="S", risk="low",
              measurement="Inbound link count in the next crawl; the page's US impressions after 4–8 weeks.",
              approval="Marketing owner; production needs the client's written approval.",
              rollback="Remove the added links.",
              score_kw={"tier": 1, "impressions": pf.get("impressions", 0), "intent": "commercial",
                            "position": pf.get("position"), "confidence": "high"},
              evidence={"inbound": inbound.get(url, 0), "sources": sources},
              proposal={"changes": changes, "targets": [urlsplit(s).path for s in sources]})

    # 6. Answer-first block (AEO) on Tier-1 course pages without question headings.
    for url, p in by_url.items():
        course = courses.get(url)
        if page_type(url) != "course" or course is None or course.review_status != "REVIEW":
            continue
        fam = family_of(url, course.name)
        if not fam or fam.tier != 1 or (p.fingerprint or {}).get("question_headings"):
            continue
        items = course_faq(course)
        if len(items) < 3:
            continue
        html = faq_html(items)
        if find_price(html):
            continue
        b.add(key=f"aeo:{urlsplit(url).path}", kind="aeo", family=fam.id, target_url=url,
              title=f"Answer-first questions on {core_name(course.name)}",
              issue="The page has no question-and-answer section; assistants and searchers look for direct answers.",
              action="Add the question block below near the end of the page (existing content stays unchanged).",
              benefit="Clear, quotable answers for searchers and AI assistants. No rich result is claimed: Google "
                      "retired FAQ rich results on 7 May 2026.",
              effort="S", risk="low",
              measurement="AI-visibility panel mentions for the family's questions; engagement on the page.",
              approval="Marketing owner approves the exact text; production needs the client's written approval.",
              rollback="Remove the block.",
              dependencies="More answers once the client confirms duration, prerequisites and audience.",
              score_kw={"tier": 1, "impressions": perf.get(url, {}).get("impressions", 0), "intent": "commercial",
                            "confidence": "high" if course.audience else "medium"},
              evidence={"facts_used": [k for k in ("mode", "certification", "audience", "duration")
                                       if getattr(course, k)]},
              proposal={"changes": [{"url": url, "field": "faq_block", "before": None, "after": html}],
                        "targets": [urlsplit(url).path], "faq": items})

    # 7. Hub pages: families with at least four usable courses get a staged hub page (new URL, new page).
    fam_courses: dict[str, list[Course]] = defaultdict(list)
    for c in courses.values():
        f = family_of(c.page_url or "", c.name)
        if c.review_status == "REVIEW" and f and f.tier == 1:
            fam_courses[f.id].append(c)
    for fid, cs in fam_courses.items():
        if len(cs) < 4:
            continue
        fam = BY_ID[fid]
        slug = re.sub(r"[^a-z0-9]+", "-", fam.label.lower().split("(")[0]).strip("-")
        hub_url = f"https://www.cyberascent.com/training/{slug}"
        html = hub_html(fam.label, sorted(cs, key=lambda c: c.name))
        b.add(key=f"hub:{fid}", kind="hub", family=fid, target_url=hub_url,
              title=f"Hub page: {fam.label} ({len(cs)} courses)",
              issue=f"{len(cs)} related courses have no page that groups them; family-level searches have no "
                    "matching landing page.",
              action=f"Create {urlsplit(hub_url).path} (new URL, existing URLs unchanged) with the staged content "
                     "below; link it from each course page.",
              benefit="Ranks for the family-level query and spreads internal links to every course in the family.",
              effort="L", risk="medium",
              measurement="Family-level US impressions and clicks to member course pages.",
              approval="Marketing owner approves the page; production needs the client's written approval and the "
                       "site developer (new route).",
              rollback="Remove the page and its links; nothing else depends on it.",
              dependencies="Site developer adds the route; client confirms course facts for richer copy.",
              score_kw={"tier": 1, "intent": "commercial", "confidence": "medium"},
              evidence={"courses": [c.name for c in cs]},
              proposal={"changes": [{"url": hub_url, "field": "hub_page", "before": None, "after": html}],
                        "targets": [urlsplit(hub_url).path]})

    # 8. Conversion and measurement.
    kev = snap.summary.get("key_events") if snap else None
    if snap and kev is not None and "form_submit" not in (kev or []):
        b.add(key="conversion:key_event", kind="conversion", severity="high",
              title="Mark enquiry submissions as a GA4 key event",
              issue=f"GA4 has {len(kev or [])} key events; enquiries (form_submit) are not counted as conversions.",
              action="In GA4 Admin → Events, mark form_submit as a key event (client's GA4 administrator).",
              benefit="Every channel and page can then be judged on enquiries, not visits.",
              effort="S", risk="low", measurement="keyEvents > 0 in the next collection.",
              approval="Client GA4 administrator (OPEN-ITEMS client item 18).", rollback="Unmark the event.",
              score_kw={"tier": 2, "intent": "site", "confidence": "high", "non_course": True, "form_starts": 50},
              evidence={"key_events": kev})
    for path, g in sorted(ga.items(), key=lambda kv: -kv[1].get("organic", 0))[:40]:
        if g.get("organic", 0) >= 15 and not g.get("form_start") and path.startswith("/course/"):
            fam = family_of(path)
            b.add(key=f"conversion:{path}", kind="conversion", family=fam.id if fam else None,
                  target_url="https://www.cyberascent.com" + path,
                  title=f"Visitors land on {path} but never open an enquiry form",
                  issue=f"{g['organic']:.0f} organic landings in 90 days, 0 form starts.",
                  action="Check the enquiry and demo buttons on this page (visible above the fold, working on "
                         "mobile); add the advisor-call link.",
                  benefit="Turns existing search visits into enquiries.", effort="S", risk="low",
                  measurement="form_start per organic session on this page.",
                  approval="Marketing owner; production needs the client's written approval.",
                  rollback="Revert the button change.",
                  score_kw={"tier": fam.tier if fam else 2, "organic": g["organic"], "intent": "transactional",
                                "confidence": "medium"},
                  evidence=g)

    # 9. Authority programme (human work, tracked here). Evidence from the crawl's home page.
    home = by_url.get("https://www.cyberascent.com")
    types = (home.fingerprint or {}).get("jsonld_types", []) if home else []
    for key, title, action in (
        ("authority:bing", "Verify the site in Bing Webmaster Tools",
         ("Verify cyberascent.com (DNS or file), submit the sitemap, then share read access with the platform. "
         "Bing feeds Copilot and ChatGPT search; its AI Performance report shows citations.")),
        ("authority:profiles", "Keep the organisation's facts identical everywhere",
         ("Same name, address, phone and description on the website's Organization data, LinkedIn, Facebook, X, "
         "Google Business Profile (if eligible) and training directories.")),
        ("authority:reviews", "Collect learner reviews on one third-party platform",
         ("Ask completed learners for a review on one platform the client chooses; never incentivised, never "
         "copied onto the site as structured data without consent.")),
        ("authority:trainers", "Publish trainer profiles for Tier-1 courses",
         "Short, factual trainer bios (experience, tools) on Tier-1 course pages, with each trainer's consent."),
    ):
        b.add(key=key, kind="authority", title=title,
              issue="Assistants and search engines rely on consistent third-party evidence about a training "
                    "provider; little exists today." + (f" Home page structured data: {', '.join(types)}."
                                                         if key == "authority:profiles" and types else ""),
              action=action, benefit="More trust signals for search and AI answers; no ranking is guaranteed.",
              effort="M", risk="low", measurement="AI-visibility panel mentions; branded search impressions.",
              approval="Client (accounts and consent); marketing owner.", rollback="Not applicable.",
              dependencies="Client accounts and decisions.",
              score_kw={"tier": 2, "intent": "site", "confidence": "medium", "non_course": True}, evidence={"jsonld": types})

    out = _store(db, b.recs)
    out["held_guarantee_wording"] = len(set(b.held_guarantee))  # not proposed: client decision needed (8 Dec)
    return out


def _issue_lines(fs: list[SeoFinding], limit: int = 8) -> str:
    """One line per finding, each naming its page, so a group of identical details still says where."""
    lines = []
    for f in fs[:limit]:
        d = f.detail.split(" Fix:")[0].strip()
        lines.append(f"{urlsplit(f.url).path or '/'}: {d}" if f.url and len(fs) > 1 else d)
    more = f" …and {len(fs) - limit} more." if len(fs) > limit else ""
    return (" ".join(lines) + more)[:900]


def hub_html(label: str, courses: list[Course]) -> str:
    from html import escape
    items = "".join(f'<li><a href="{escape(c.page_url or "")}">{escape(core_name(c.name))} training</a></li>'
                    for c in courses)
    return (f"<h1>{escape(label)} training online</h1>"
            f"<p>Live, instructor-led online courses in {escape(label)} for working professionals in the US. "
            "Pick a course below, book a demo, or talk to an advisor about which one fits your role.</p>"
            f"<h2>Courses</h2><ul>{items}</ul>"
            "<h2>Not sure where to start?</h2><p>Talk to an advisor: they will explain the schedule and the "
            "course that fits your experience.</p>")


def _store(db: Session, recs: dict[str, dict]) -> dict:
    now = utcnow()
    existing = {r.dedupe_key: r for r in db.scalars(select(SeoRecommendation))}
    created = updated = removed = 0
    for key, data in recs.items():
        row = existing.get(key)
        if row is None:
            db.add(SeoRecommendation(**data, status="proposed", created_at=now, updated_at=now))
            created += 1
        elif row.status == "proposed":
            for k, v in data.items():
                setattr(row, k, v)
            row.updated_at = now
            updated += 1
    for key, row in existing.items():
        if key not in recs and row.status == "proposed":
            db.delete(row)
            removed += 1
    db.flush()
    audit_log.record(db, "seo.opportunities", actor="agent:seo",
                     detail={"created": created, "updated": updated, "removed": removed, "total": len(recs)})
    return {"created": created, "updated": updated, "removed": removed, "total": len(recs)}


# --- reading and decisions --------------------------------------------------------------------------------

BUCKET_ORDER = {b: i for i, b in enumerate(BUCKETS)}


def ranked(db: Session, *, status: str = "proposed", kind: str | None = None, bucket_: str | None = None,
           family: str | None = None) -> list[SeoRecommendation]:
    q = select(SeoRecommendation).where(SeoRecommendation.status == status)
    if kind:
        q = q.where(SeoRecommendation.kind == kind)
    if bucket_:
        q = q.where(SeoRecommendation.bucket == bucket_)
    if family:
        q = q.where(SeoRecommendation.family == family)
    return sorted(db.scalars(q).all(), key=lambda r: (BUCKET_ORDER.get(r.bucket, 9), -float(r.score)))


def backlog_30_days(db: Session, limit: int = 15) -> list[SeoRecommendation]:
    """HLD SEO-11: the first-30-days order. Critical fixes, then quick wins, then the growth items with the best
    scores; authority and long-term work start in parallel but are listed after."""
    recs = [r for r in ranked(db) if r.bucket != "low_value"]
    return recs[:limit]


def dismiss(db: Session, rec: SeoRecommendation, user, reason: str) -> None:
    rec.status, rec.decided_by, rec.updated_at = "dismissed", user.id, utcnow()
    rec.components = {**rec.components, "dismissed_reason": reason[:300]}
    audit_log.record(db, "seo.recommendation_dismissed", user=user, entity_type="seo_rec", entity_id=rec.id,
                     detail={"reason": reason[:300], "key": rec.dedupe_key})


def send_to_topics(db: Session, rec: SeoRecommendation, user) -> Topic:
    """A content-gap recommendation becomes a Gate 1 topic for the blog agent (same pipeline, same gates)."""
    from datetime import timedelta

    from app.blog import schedule
    if rec.kind != "content_gap" or rec.status != "proposed":
        raise ValueError("Only an open content-gap recommendation can be sent to topics")
    ev = rec.evidence or {}
    now = utcnow()
    batch = f"{now:%G-W%V}-seo"
    kw = (ev.get("query") or rec.title)[:120]
    if db.scalar(select(Topic.id).where(Topic.batch == batch, Topic.keyword == kw)):
        raise ValueError("This query is already a topic in this week's batch")
    cid = ev.get("course_id")
    topic = Topic(batch=batch, title=f"{kw[:1].upper()}{kw[1:]}"[:200], keyword=kw,
                  angle="Answer the searcher's question first, then link the related course.",
                  course_ids=[cid] if cid else [], score=rec.score, confidence="medium", timing="evergreen",
                  rationale=f"Growth agent: {rec.issue}"[:2000],
                  evidence={"source": "seo_gap", "components": rec.components,
                            "signals": [{"source": "Search Console", "label": "US impressions, 90 days",
                                         "value": ev.get("impressions")},
                                        {"source": "Search Console", "label": "Best position",
                                         "value": ev.get("position")}],
                            "intent": "informational", "lane": "new",
                            "proposed_slot": schedule.next_slot(db, timing="evergreen").isoformat(),
                            "template": None, "audience": None, "lessons": [],
                            "course": {"id": cid, "name": ev.get("course"), "page_url": ev.get("course_url")}
                            if cid else None, "news_url": None, "seo_rec": rec.id},
                  status="proposed", expires_on=(now + timedelta(days=60)).date())
    db.add(topic)
    db.flush()
    rec.status, rec.topic_id, rec.decided_by, rec.updated_at = "sent_to_topics", topic.id, user.id, now
    audit_log.record(db, "seo.sent_to_topics", user=user, entity_type="seo_rec", entity_id=rec.id,
                     detail={"topic": topic.id, "keyword": kw})
    return topic
