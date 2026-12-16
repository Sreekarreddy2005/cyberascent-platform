"""The blog agent's weekly learning loop (12 Dec 2026).

Every week (Wednesday, before Thursday's plan):
1. **Review**: a scorecard per published post at fixed ages (7, 28, 56 days): US impressions, clicks, CTR,
   position (Search Console), engaged sessions and visits to course pages (GA4), index status. Each post is
   compared with our own posts of the same age, not with invented targets.
2. **Cause**: simple, documented rules name *why* a post under-performed, so the fix matches the problem
   (few impressions = topic demand; impressions without clicks = headline and description; ranking 8-20 = depth;
   clicks without engagement = opening and structure; no course visits = call to action).
3. **Lessons**: causes shared by posts, and patterns in approvers' Gate 2 decisions (rejection reasons, edited
   headlines, removed sentences), become proposed lessons. A lesson changes nothing until the marketing owner
   accepts it in the portal (Weekly review).
4. **Apply**: accepted lessons adjust topic scores (bounded), template choice, and add short instructions to the
   writer. Each topic and package records the lessons applied to it.
5. **Revise**: up to two under-performing posts a week get a proposed revision (new headline and description, or
   a rewrite aimed at the queries the post already ranks for). Revisions go through Gate 2 and update the live post
   in place, at the same address.

Small numbers are not learning: below the thresholds a post is "too early" or "too little data", one post makes a
low-confidence lesson at most, and a lesson's effect is capped. No machine learning until about 100 posts
(proposal v2 §7); the monthly score check below only reports how well scores predicted results.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.models import (
    Alert,
    Approval,
    ContentItem,
    ContentVersion,
    Job,
    Lesson,
    MetricRow,
    Snapshot,
    Topic,
    User,
)
from app.security import utcnow

CHECKPOINTS = (7, 28, 56)
SETTLE_DAYS = 3  # Search Console data settles after 2-3 days
# Diagnosis thresholds (28-day window). Revisited at the monthly calibration, in a reviewed change.
LOW_DEMAND_IMPRESSIONS = 50
SNIPPET_MIN_IMPRESSIONS = 200
SNIPPET_CTR_FLOOR = 0.01
STRIKING_MIN_IMPRESSIONS = 100
STRIKING_POSITIONS = (8.0, 20.0)
ENGAGE_MIN_CLICKS = 20
ENGAGED_PER_CLICK = 0.4
CTA_MIN_CLICKS = 50
TOP_MIN_CLICKS = 20
# Lessons
FEEDBACK_DAYS = 90
SCORE_CAP = 10.0  # total learned adjustment to a topic score, either way
WEIGHT = {"low": 0.5, "medium": 1.0, "high": 1.0}
DISMISSED_QUIET_DAYS = 90  # a dismissed lesson is not proposed again for this long
MAX_GUIDANCE = 4
# Revisions
REVISIONS_PER_WEEK = 2
REVISION_COOLDOWN_DAYS = 28
REVISABLE = ("striking_distance", "weak_snippet", "weak_engagement", "weak_cta", "decay")

CAUSES = {
    "not_indexed": ("Not indexed", "Google has not indexed it: a technical issue, not the writing",
                    "Check the URL in Search Console; it is in the sitemap"),
    "low_demand": ("Little search demand", "Few US searchers saw it: the topic or keyword has little demand",
                   "Score similar topics lower"),
    "weak_snippet": ("Seen, rarely clicked", "Shown in US searches but rarely clicked: headline and description",
                     "New headline and description"),
    "striking_distance": ("Close to page one", "Ranks 8-20 for its searches: needs more depth on what people ask",
                          "Expand it for the queries it ranks for"),
    "weak_engagement": ("Readers leave quickly", "Clicked, but readers do not stay: opening and structure",
                        "Rewrite the opening and structure"),
    "weak_cta": ("No course visits", "Readers stay, but none go on to the course page: call to action",
                 "Place the course where it solves the problem"),
    "top_performer": ("Doing well", "Well above our other posts of the same age", "Plan more like it"),
    "decay": ("Losing clicks", "Lost 30% or more of its US clicks against the previous 28 days", "Refresh it"),
}

GUIDANCE = {
    "weak_snippet": ("Search results: make the headline promise one concrete outcome for the reader, with the "
                     "keyword early, and write the description as the answer a searcher is looking for."),
    "weak_engagement": ("Readers left quickly: open with the reader's problem in the first sentence, give the first "
                        "useful step within 100 words, and keep paragraphs to two or three sentences."),
    "weak_cta": ("Readers rarely went on to the course page: mention the course where it solves the problem a "
                 "section describes, not only at the end."),
    "reject_inaccurate": ("Approvers rejected drafts for inaccurate course facts: state only course details given "
                          "in the facts; never add durations, tools or outcomes that are not listed."),
    "reject_claim": ("Approvers rejected drafts for claims: no promises about jobs, salaries or passing exams "
                     "unless an approved claim says so."),
    "reject_off_brand": ("Approvers rejected drafts as off brand: plain, friendly and confident; no hype words and "
                         "no exclamation marks."),
}


# --- 1. Review --------------------------------------------------------------------------------------------

def _pillar(meta: dict, db: Session) -> str:
    from app.models import Course
    from app.research.topics import PILLARS
    cid = (meta.get("course_ids") or [None])[0]
    c = db.scalar(select(Course).where(Course.source_id == cid)) if cid is not None else None
    return PILLARS.get((c.category or "") if c else "", "IT careers")


def _daily(db: Session, grain: str, url: str) -> dict[date, dict]:
    """Daily rows for a URL, the newest snapshot winning for each day."""
    out: dict[date, dict] = {}
    for r in db.scalars(select(MetricRow).where(MetricRow.grain == grain, MetricRow.key == url)
                        .order_by(MetricRow.snapshot_id)):
        out[r.day] = r.values
    return out


def _published_on(item: ContentItem) -> date:
    return (item.scheduled_for or item.updated_at).date()


def scorecard(db: Session, item: ContentItem, url: str, today: date) -> dict:
    """Numbers for the post's first `stage` days (the largest checkpoint it has reached), so posts of different
    ages are compared on the same window."""
    v = item.current_version
    meta = v.meta or {}
    published = _published_on(item)
    age = (today - published).days
    stage = max((c for c in CHECKPOINTS if age - SETTLE_DAYS >= c), default=0)
    card = {"item_id": item.id, "url": url, "title": v.title, "published": published.isoformat(), "age": age,
            "stage": stage, "template": (meta.get("template") or {}).get("id"), "intent": meta.get("intent"),
            "pillar": _pillar(meta, db), "keyword": meta.get("keyword"), "revised_at": meta.get("revised_at"),
            "topic_score": None}
    topic = db.scalar(select(Topic).where(Topic.item_id == item.id))
    if topic is not None:
        card["topic_score"] = float(topic.score)
    idx = db.scalar(select(MetricRow).where(MetricRow.grain == "blog_index", MetricRow.key == url)
                    .order_by(MetricRow.id.desc()).limit(1))
    card["index"] = idx.values.get("verdict") if idx is not None else None
    if not stage:
        return card
    lo, hi = published, published + timedelta(days=stage - 1)
    gsc = {d: x for d, x in _daily(db, "blog_url_us", url).items() if lo <= d <= hi}
    imp = sum(float(x.get("impressions", 0)) for x in gsc.values())
    clicks = sum(float(x.get("clicks", 0)) for x in gsc.values())
    pos = (sum(float(x.get("position", 0)) * float(x.get("impressions", 0)) for x in gsc.values()) / imp
           if imp else None)
    ga = {d: x for d, x in _daily(db, "blog_url_ga4", url).items() if lo <= d <= hi}
    engaged = sum(float(x.get("engagedSessions", 0)) for x in ga.values()) if ga else None
    seconds = sum(float(x.get("userEngagementDuration", 0)) for x in ga.values()) if ga else None
    course_rows = [r for r in db.scalars(select(MetricRow).where(MetricRow.grain == "blog_url_course",
                                                                 MetricRow.key == url)) if lo <= r.day <= hi]
    course = sum(float(r.values.get("views", 0)) for r in course_rows)
    card.update(impressions=imp, clicks=clicks, ctr=(clicks / imp) if imp else None, position=pos,
                engaged=engaged, seconds_per_engaged=(seconds / engaged) if engaged else None,
                course_visits=course if ga else None, has_gsc=bool(gsc), has_ga4=bool(ga))
    card["queries"] = top_queries(db, url)
    return card


def top_queries(db: Session, url: str, n: int = 8) -> list[dict]:
    snap = db.scalar(select(func.max(MetricRow.snapshot_id)).where(MetricRow.grain == "blog_url_query",
                                                                   MetricRow.key == url))
    if snap is None:
        return []
    rows = db.scalars(select(MetricRow).where(MetricRow.grain == "blog_url_query", MetricRow.key == url,
                                              MetricRow.snapshot_id == snap)).all()
    rows = sorted(rows, key=lambda r: -float(r.values.get("impressions", 0)))[:n]
    return [{"query": r.values["query"], "impressions": float(r.values.get("impressions", 0)),
             "clicks": float(r.values.get("clicks", 0)), "position": float(r.values.get("position", 0))}
            for r in rows]


def causes(card: dict, cohort: list[dict]) -> list[str]:
    """The rule-based diagnosis of one scorecard (codes from CAUSES), most actionable first."""
    out = []
    if card.get("index") and card["index"] != "PASS" and card["age"] >= 10:
        out.append("not_indexed")
    if card["stage"] < 28 or not card.get("has_gsc"):
        return out
    imp, clicks, ctr, pos = card["impressions"], card["clicks"], card["ctr"], card["position"]
    peers = [c for c in cohort if c["item_id"] != card["item_id"] and c["stage"] >= card["stage"]
             and c.get("has_gsc")]
    if imp < LOW_DEMAND_IMPRESSIONS:
        out.append("low_demand")
        return out
    if imp >= STRIKING_MIN_IMPRESSIONS and pos and STRIKING_POSITIONS[0] <= pos <= STRIKING_POSITIONS[1]:
        out.append("striking_distance")
    peer_ctr = median([c["ctr"] for c in peers if c.get("ctr") is not None]) if len(peers) >= 3 else None
    floor = max(SNIPPET_CTR_FLOOR, 0.5 * peer_ctr) if peer_ctr else SNIPPET_CTR_FLOOR
    if imp >= SNIPPET_MIN_IMPRESSIONS and (ctr or 0) < floor:
        out.append("weak_snippet")
    if card.get("has_ga4") and clicks >= ENGAGE_MIN_CLICKS and \
            ((card["engaged"] or 0) / clicks < ENGAGED_PER_CLICK or (card.get("seconds_per_engaged") or 0) < 30):
        out.append("weak_engagement")
    if card.get("has_ga4") and clicks >= CTA_MIN_CLICKS and not card.get("course_visits"):
        out.append("weak_cta")
    peer_clicks = median([c["clicks"] for c in peers]) if len(peers) >= 3 else None
    if peer_clicks is not None and clicks >= TOP_MIN_CLICKS and clicks >= 2 * max(peer_clicks, 1):
        out.append("top_performer")
    return out


def review(db: Session, today: date | None = None) -> dict:
    """Scorecards and causes for every published post, stored as one `blog_review` snapshot."""
    from app.blog import performance
    today = today or utcnow().date()
    posts = performance.published_posts(db)
    cards = [scorecard(db, item, url, today) for item, url in posts]
    for c in cards:
        c["causes"] = causes(c, cards)
    snap = Snapshot(source="blog_review", period_start=today - timedelta(days=max(CHECKPOINTS)), period_end=today,
                    is_baseline=False, summary={"posts": len(cards),
                                                "attention": sum(1 for c in cards if set(c["causes"]) -
                                                                 {"top_performer"})})
    db.add(snap)
    db.flush()
    for c in cards:
        db.add(MetricRow(snapshot_id=snap.id, grain="blog_review", key=c["url"], day=today, values=c))
    db.flush()
    return {"snapshot": snap.id, "cards": cards}


def latest_review(db: Session) -> tuple[Snapshot | None, list[dict]]:
    snap = db.scalar(select(Snapshot).where(Snapshot.source == "blog_review").order_by(Snapshot.id.desc()).limit(1))
    if snap is None:
        return None, []
    rows = db.scalars(select(MetricRow).where(MetricRow.snapshot_id == snap.id, MetricRow.grain == "blog_review")
                      .order_by(MetricRow.id)).all()
    return snap, [r.values for r in rows]


# --- 2. Lessons -------------------------------------------------------------------------------------------

def _confidence(n: int, of: int) -> str:
    if n >= 4 and n / max(of, 1) >= 0.5:
        return "high"
    if n >= 2 and n / max(of, 1) >= 0.5:
        return "medium"
    return "low"


def _key(cause: str, scope: dict) -> str:
    return (cause + ":" + ",".join(f"{k}={scope[k]}" for k in sorted(scope)))[:160]


def _propose(db: Session, *, source: str, cause: str, scope: dict, statement: str, guidance: str | None,
             effect: dict, evidence: dict, confidence: str, now: datetime) -> Lesson | None:
    """Create a proposed lesson, or refresh the evidence of an open one. Accepted lessons keep their decision;
    a dismissed one stays quiet for DISMISSED_QUIET_DAYS; a retired one may come back as a new proposal."""
    key = _key(cause, scope)
    row = db.scalar(select(Lesson).where(Lesson.dedupe_key == key).with_for_update())
    if row is None:
        row = Lesson(source=source, cause=cause, scope=scope, statement=statement, guidance=guidance, effect=effect,
                     evidence=evidence, confidence=confidence, status="proposed", dedupe_key=key)
        db.add(row)
        db.flush()
        audit.record(db, "lesson.proposed", actor="agent:blog", entity_type="lesson", entity_id=row.id,
                     detail={"cause": cause, "scope": scope, "confidence": confidence})
        return row
    if row.status == "dismissed" and row.decided_at and (now - row.decided_at).days < DISMISSED_QUIET_DAYS:
        return None
    if row.status in ("dismissed", "retired"):
        row.status, row.decided_by, row.decided_at, row.note = "proposed", None, None, None
        audit.record(db, "lesson.reproposed", actor="agent:blog", entity_type="lesson", entity_id=row.id,
                     detail={"cause": cause, "confidence": confidence})
    row.statement, row.guidance, row.effect, row.evidence = statement, guidance, effect, evidence
    row.confidence, row.updated_at = confidence, now
    return row


def _label(scope: dict) -> str:
    from app.blog import templates as T
    parts = []
    if scope.get("template"):
        t = T.by_id(scope["template"])
        parts.append(f"“{t['name'] if t else scope['template']}” template")
    if scope.get("intent"):
        parts.append(f"{scope['intent']} topics")
    if scope.get("pillar"):
        parts.append(f"in {scope['pillar']}")
    return " ".join(parts) or "all posts"


def performance_lessons(db: Session, cards: list[dict], now: datetime) -> list[Lesson]:
    judged = [c for c in cards if c["stage"] >= 28 and c.get("has_gsc")]
    out = []
    # Topic level: demand (and what does well) by intent and pillar.
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for c in judged:
        groups[(c.get("intent") or "explainer", c["pillar"])].append(c)
    for (intent, pillar), cs in groups.items():
        scope = {"intent": intent, "pillar": pillar}
        for cause, delta, verb in (("low_demand", -5, "drew fewer than 50 US search impressions"),
                                   ("top_performer", 5, "got at least twice the clicks of our other posts")):
            hit = [c for c in cs if cause in c["causes"]]
            if not hit:
                continue
            ev = {"posts": [{"item_id": c["item_id"], "title": c["title"], "impressions": c["impressions"],
                             "clicks": c["clicks"]} for c in hit], "of": len(cs), "window_days": 28}
            row = _propose(db, source="performance", cause=cause, scope=scope,
                           statement=f"{len(hit)} of {len(cs)} {_label(scope)} {verb} in their first 28 days.",
                           guidance=None, effect={"topic_score": delta}, evidence=ev,
                           confidence=_confidence(len(hit), len(cs)), now=now)
            out += [row] if row else []
    # Template level: headline, engagement and call to action.
    by_tpl: dict[str, list[dict]] = defaultdict(list)
    for c in judged:
        if c.get("template"):
            by_tpl[c["template"]].append(c)
    for tpl, cs in by_tpl.items():
        scope = {"template": tpl}
        for cause in ("weak_snippet", "weak_engagement", "weak_cta"):
            hit = [c for c in cs if cause in c["causes"]]
            if not hit:
                continue
            conf = _confidence(len(hit), len(cs))
            effect = {"writer": True}
            if cause == "weak_engagement" and conf != "low":
                effect["template"] = "avoid"
            ev = {"posts": [{"item_id": c["item_id"], "title": c["title"], "ctr": c.get("ctr"),
                             "clicks": c["clicks"], "engaged": c.get("engaged"),
                             "course_visits": c.get("course_visits")} for c in hit], "of": len(cs)}
            row = _propose(db, source="performance", cause=cause, scope=scope,
                           statement=f"{len(hit)} of {len(cs)} posts with the {_label(scope)}: "
                                     f"{CAUSES[cause][1].lower()}.",
                           guidance=GUIDANCE[cause], effect=effect, evidence=ev, confidence=conf, now=now)
            out += [row] if row else []
    return out


def _sentences(text: str) -> list[str]:
    from app.blog.pipeline import sentences
    return [s.strip() for s in sentences(text) if len(s.split()) >= 6]


def feedback_lessons(db: Session, now: datetime) -> list[Lesson]:
    """Patterns in Gate 2 decisions: rejection reasons, and what approvers changed when they edited a draft."""
    since = now - timedelta(days=FEEDBACK_DAYS)
    out = []
    rejected = db.execute(select(Approval, ContentVersion).join(ContentVersion, ContentVersion.id == Approval.version_id)
                          .join(ContentItem, ContentItem.id == Approval.item_id)
                          .where(Approval.decision == "rejected", Approval.decided_at > since,
                                 ContentItem.channel == "blog", ContentItem.kind == "blog_post")).all()
    by: dict[tuple, list] = defaultdict(list)
    for a, v in rejected:
        by[(a.reason, ((v.meta or {}).get("template") or {}).get("id"))].append((a, v))
    for (reason, tpl), rows in by.items():
        if reason in ("timing", "duplicate") or not tpl:
            continue  # scheduling and overlap are not lessons about writing
        notes = [a.note for a, _ in rows if a.note]
        if reason == "other" and not notes:
            continue
        scope = {"template": tpl}
        cause = f"reject_{reason}"
        guidance = GUIDANCE.get(cause) or ("Approver's note on earlier drafts: " + notes[-1][:200])
        row = _propose(db, source="feedback", cause=cause[:32], scope=scope,
                       statement=f"Approvers rejected {len(rows)} draft(s) with the {_label(scope)} in the last "
                                 f"{FEEDBACK_DAYS} days: {_reason_label(reason).lower()}.",
                       guidance=guidance, effect={"writer": True},
                       evidence={"items": [{"item_id": a.item_id, "title": v.title, "note": a.note}
                                           for a, v in rows]},
                       confidence="medium" if len(rows) >= 2 else "low", now=now)
        out += [row] if row else []
    # Approver edits: a human version right after an agent version of the same item.
    edits: dict[str, dict] = defaultdict(lambda: {"titles": [], "removed": [], "items": set()})
    versions = db.scalars(select(ContentVersion).join(ContentItem, ContentItem.id == ContentVersion.item_id)
                          .where(ContentItem.channel == "blog", ContentItem.kind == "blog_post",
                                 ContentVersion.created_at > since)
                          .order_by(ContentVersion.item_id, ContentVersion.version_no)).all()
    prev: dict[int, ContentVersion] = {}
    for v in versions:
        p = prev.get(v.item_id)
        prev[v.item_id] = v
        if p is None or v.created_by.startswith(("agent:", "system:")) or not p.created_by.startswith("agent:"):
            continue
        tpl = ((p.meta or {}).get("template") or {}).get("id")
        if not tpl:
            continue
        e = edits[tpl]
        e["items"].add(v.item_id)
        if v.title.strip() != p.title.strip():
            e["titles"].append((p.title, v.title))
        kept = set(_sentences(v.body))
        e["removed"] += [s for s in _sentences(p.body) if s not in kept and not s.startswith(("#", "!", "["))]
    for tpl, e in edits.items():
        scope = {"template": tpl}
        n = len(e["items"])
        if len(e["titles"]) >= 2:
            ex = "; ".join(f"“{a}” → “{b}”" for a, b in e["titles"][-2:])
            row = _propose(db, source="feedback", cause="edited_title", scope=scope,
                           statement=f"Approvers rewrote the headline of {len(e['titles'])} of {n} edited "
                                     f"draft(s) with the {_label(scope)}.",
                           guidance=f"Write headlines the way approvers rewrote them: {ex}"[:400],
                           effect={"writer": True}, evidence={"titles": e["titles"][-5:]},
                           confidence=_confidence(len(e["titles"]), n), now=now)
            out += [row] if row else []
        if len(e["removed"]) >= 3 and n >= 2:
            ex = " | ".join(f"“{s[:120]}”" for s in e["removed"][-2:])
            row = _propose(db, source="feedback", cause="edited_cuts", scope=scope,
                           statement=f"Approvers cut {len(e['removed'])} sentence(s) from {n} draft(s) with the "
                                     f"{_label(scope)}.",
                           guidance=f"Approvers removed sentences like these; do not write similar ones: {ex}"[:400],
                           effect={"writer": True}, evidence={"removed": e["removed"][-8:]},
                           confidence="medium" if n >= 2 else "low", now=now)
            out += [row] if row else []
    return out


def _reason_label(code: str | None) -> str:
    from app.approvals import REJECT_REASONS
    return REJECT_REASONS.get(code or "other", code or "other")


def derive(db: Session, cards: list[dict], now: datetime | None = None) -> list[Lesson]:
    now = now or utcnow()
    return performance_lessons(db, cards, now) + feedback_lessons(db, now)


def decide(db: Session, lesson_id: int, user: User, decision: str, note: str | None = None,
           ip: str | None = None) -> Lesson:
    from app.permissions import can
    if not can(user.role, "approvals.decide"):
        raise ValueError("Only the marketing owner can decide")
    row = db.scalar(select(Lesson).where(Lesson.id == lesson_id).with_for_update())
    allowed = {"accept": ("proposed",), "dismiss": ("proposed",), "retire": ("accepted",)}
    if row is None or decision not in allowed or row.status not in allowed[decision]:
        raise ValueError("This lesson is no longer waiting for that decision")
    row.status = {"accept": "accepted", "dismiss": "dismissed", "retire": "retired"}[decision]
    row.decided_by, row.decided_at, row.note = user.id, utcnow(), (note or "").strip()[:500] or None
    row.updated_at = row.decided_at
    audit.record(db, f"lesson.{row.status}", user=user, entity_type="lesson", entity_id=row.id,
                 detail={"cause": row.cause, "scope": row.scope, "note": row.note}, ip=ip)
    return row


# --- 3. Apply (accepted lessons only) ----------------------------------------------------------------------

def accepted(db: Session) -> list[Lesson]:
    return list(db.scalars(select(Lesson).where(Lesson.status == "accepted").order_by(Lesson.id)))


def _matches(scope: dict, **facts) -> bool:
    return all(facts.get(k) == v for k, v in scope.items())


def topic_adjustment(lessons: list[Lesson], *, intent: str, pillar: str) -> tuple[float, list[Lesson]]:
    hits = [x for x in lessons if "topic_score" in (x.effect or {}) and _matches(x.scope, intent=intent,
                                                                                    pillar=pillar)]
    total = sum(float(x.effect["topic_score"]) * WEIGHT[x.confidence] for x in hits)
    return max(-SCORE_CAP, min(SCORE_CAP, total)), hits


def template_preferences(lessons: list[Lesson]) -> dict[str, int]:
    """Template id → -1 (avoid) or +1 (prefer), from accepted template lessons."""
    out: dict[str, int] = {}
    for x in lessons:
        pref = (x.effect or {}).get("template")
        if pref and x.scope.get("template"):
            out[x.scope["template"]] = out.get(x.scope["template"], 0) + (1 if pref == "prefer" else -1)
    return out


def writer_guidance(db: Session, *, template: str | None, intent: str | None,
                    pillar: str | None) -> tuple[str, list[int]]:
    """Up to MAX_GUIDANCE accepted instructions that apply to this article, highest confidence first."""
    rank = {"high": 0, "medium": 1, "low": 2}
    hits = [x for x in accepted(db) if x.guidance and _matches(x.scope, template=template, intent=intent,
                                                               pillar=pillar)]
    hits = sorted(hits, key=lambda x: (rank[x.confidence], -x.id))[:MAX_GUIDANCE]
    if not hits:
        return "", []
    text = "LESSONS FROM EARLIER POSTS (approved by the editor; follow them):\n" + \
           "\n".join(f"- {x.guidance}" for x in hits)
    return text, [x.id for x in hits]


# --- 4. Revisions -----------------------------------------------------------------------------------------

def revision_ref(item: ContentItem, n: int) -> str:
    return f"{item.external_ref}-rev{n}"[:64]


def revisions_of(db: Session, item_id: int) -> list[ContentItem]:
    """Revision items of a post (each revision is its own Gate 2 item, linked by meta.revision_of)."""
    q = (select(ContentItem).join(ContentVersion, ContentVersion.id == ContentItem.current_version_id)
         .where(ContentItem.kind == "blog_revision", ContentVersion.meta["revision_of"].as_integer() == item_id)
         .order_by(ContentItem.id))
    return list(db.scalars(q))


def propose_revisions(db: Session, cards: list[dict], tickets: list[dict] | None = None,
                      now: datetime | None = None) -> list[Job]:
    """Queue at most REVISIONS_PER_WEEK revision drafts: never for a post with a revision under review, or one
    revised (or proposed for revision) in the last REVISION_COOLDOWN_DAYS days."""
    from app.jobs import queue
    now = now or utcnow()
    week = f"{now:%G-W%V}"
    order = {c: i for i, c in enumerate(REVISABLE)}
    wanted = []
    for c in cards:
        cs = [x for x in c.get("causes", []) if x in order]
        if cs:
            wanted.append((order[min(cs, key=order.get)], c["item_id"], min(cs, key=order.get), c))
    for t in tickets or []:
        if all(w[1] != t["item_id"] for w in wanted):
            wanted.append((order["decay"], t["item_id"], "decay", {"queries": []}))
    jobs = []
    # The weekly limit counts every revision queued this week, so a second review run cannot exceed it.
    queued = db.scalar(select(func.count(Job.id)).where(Job.kind == "blog.revise",
                                                        Job.business_key.like(f"revise:%:{week}"))) or 0
    for _, item_id, cause, card in sorted(wanted, key=lambda w: w[:2]):
        if queued + len(jobs) >= REVISIONS_PER_WEEK:
            break
        item = db.get(ContentItem, item_id)
        if item is None or item.status != "published":
            continue
        revs = revisions_of(db, item_id)
        if any(r.status in ("pending", "approved") for r in revs):
            continue
        if any((now - r.created_at).days < REVISION_COOLDOWN_DAYS for r in revs):
            continue
        last = (item.current_version.meta or {}).get("revised_at")
        if last and (now - datetime.fromisoformat(last)).days < REVISION_COOLDOWN_DAYS:
            continue
        job, created = queue.enqueue_once(db, "blog.revise", f"revise:{item_id}:{week}",
                                          {"item_id": item_id, "cause": cause,
                                           "queries": (card.get("queries") or [])[:8]}, max_attempts=2)
        if created:
            jobs.append(job)
    return jobs


def apply_revision(db: Session, revision: ContentItem, result: dict) -> ContentVersion:
    """After the website accepted an approved revision in place: the original post's record gets the approved
    text as its newest version (it stays published), so later checks, scorecards and unpublishing see what is
    live."""
    v = revision.current_version
    original = db.get(ContentItem, v.meta["revision_of"], with_for_update=True)
    nxt = (db.scalar(select(func.max(ContentVersion.version_no)).where(ContentVersion.item_id == original.id))
           or 0) + 1
    meta = {**v.meta, "revised_at": utcnow().isoformat(), "revised_by_item": revision.id}
    meta.pop("revision_of", None)
    meta.pop("revision", None)
    nv = ContentVersion(item_id=original.id, version_no=nxt, title=v.title, body=v.body, meta=meta,
                        content_hash=v.content_hash, checks=v.checks, checks_passed=v.checks_passed,
                        created_by=f"revision:{revision.external_ref}"[:160])
    db.add(nv)
    db.flush()
    original.current_version, original.updated_at = nv, utcnow()  # the relationship, so this session sees it too
    audit.record(db, "content.revised_live", actor="system:worker", entity_type="content", entity_id=original.id,
                 detail={"revision_item": revision.id, "version": nxt, "url": result.get("url"),
                         "verified": result.get("verified")})
    return nv


# --- 5. Score check (monthly calibration, reported only) ----------------------------------------------------

def _ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def calibration(cards: list[dict]) -> dict:
    """How well topic scores predicted 28-day US clicks (Spearman rank correlation, 5 posts or more)."""
    pts = [(c["topic_score"], c["clicks"]) for c in cards
           if c["stage"] >= 28 and c.get("has_gsc") and c.get("topic_score") is not None]
    out = {"posts": len(pts), "rho": None}
    if len(pts) >= 5:
        a, b = _ranks([p[0] for p in pts]), _ranks([p[1] for p in pts])
        n = len(pts)
        ma, mb = sum(a) / n, sum(b) / n
        cov = sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True))
        sa = sum((x - ma) ** 2 for x in a) ** 0.5
        sb = sum((y - mb) ** 2 for y in b) ** 0.5
        out["rho"] = round(cov / (sa * sb), 2) if sa and sb else None
    return out


# --- the weekly run ---------------------------------------------------------------------------------------

def weekly(db: Session, *, gsc=None, ga4=None, today: date | None = None) -> dict:
    """Wednesday: collect → review → lessons → revisions → one portal alert with the summary. Google access can
    fail (credentials, quota): the review then uses the data already stored, and feedback lessons still run."""
    from app.blog import performance
    now = utcnow()
    today = today or now.date()
    collected: dict = {}
    try:
        collected = performance.collect(db, gsc=gsc, ga4=ga4, today=today)
    except Exception as e:  # noqa: BLE001 — Google is a data source; the review must still run without it
        collected = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    tickets = performance.decay(db, today=today)
    rev = review(db, today)
    lessons = derive(db, rev["cards"], now)
    jobs = propose_revisions(db, rev["cards"], tickets, now)
    waiting = db.scalar(select(func.count(Lesson.id)).where(Lesson.status == "proposed")) or 0
    attention = [c for c in rev["cards"] if set(c["causes"]) - {"top_performer"}]
    from sqlalchemy.dialects.postgresql import insert
    db.execute(insert(Alert).values(
        kind="blog_review", dedupe_key=f"blog_review:{now:%G-W%V}",
        message=f"Weekly blog review: {len(rev['cards'])} published post(s) reviewed, {len(attention)} need "
                f"attention, {waiting} lesson(s) waiting for your decision, {len(jobs)} revision(s) being drafted. "
                f"Open Weekly review.").on_conflict_do_nothing(index_elements=["dedupe_key"]))
    audit.record(db, "blog.weekly_review", actor="agent:blog",
                 detail={"posts": len(rev["cards"]), "attention": len(attention), "lessons": [x.id for x in lessons],
                         "revisions": [j.id for j in jobs], "collect": collected})
    return {"posts": len(rev["cards"]), "attention": len(attention), "lessons": [x.id for x in lessons],
            "lessons_waiting": waiting, "revision_jobs": [j.id for j in jobs], "collect": collected,
            "snapshot": rev["snapshot"]}
