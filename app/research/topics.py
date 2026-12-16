"""Topic discovery and scoring (proposal v2 §7). Deterministic: the score, confidence and timing are computed by
code from stored signals, and every card explains its components. A model may only polish the wording of the
title and angle, which is then validated in code (and falls back to a template).

Score 0–100: business fit 25, US demand 20, intent 15, gap 15, momentum 10, evidence 10, cluster 5, penalties.
Google search volume is never claimed: demand comes from our own Search Console, Bing (when configured) and
federal postings, each labelled.
"""
import math
import re
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, compliance, gateway
from app.blog import schedule
from app.models import ContentItem, Course, ResearchSignal, Topic, User
from app.research.collectors import sources
from app.research.text import terms
from app.security import utcnow

NEWS_WORDS = re.compile(r"\b(?:new|now|latest|launch(?:es|ed)?|announc\w*|introduc\w*|releas\w*|general "
                        r"availability|generally available|preview|deprecat\w*|retire\w*|changes?|update[sd]?)\b",
                        re.IGNORECASE)
PILLARS = {  # topical clusters (proposal v2 §9); categories from the course master
    "Business Intelligence": "Data, BI and governance", "Database Technologies": "Data, BI and governance",
    "Big Data": "Data, BI and governance", "ETL": "Data, BI and governance", "QA/Testing": "Test automation",
    "Selenium": "Test automation", "Cloud Computing": "Cloud and identity", "IAM Technologies": "Cloud and identity",
    "Networking": "Cloud and identity", "Microsoft": "Enterprise apps", "Middleware Technologies": "Enterprise apps",
    "ORACLE Technologies": "Enterprise apps", "ERP": "Enterprise apps", "CRM": "Enterprise apps",
    "AML & Compliance": "Enterprise apps",
}
ACRONYMS = {"bi": "BI", "aws": "AWS", "hdfs": "HDFS", "sccm": "SCCM", "spfx": "SPFx", "aml": "AML", "lod": "LOD",
            "api": "API", "yarn": "YARN", "devops": "DevOps", "sharepoint": "SharePoint", "mulesoft": "MuleSoft",
            "servicenow": "ServiceNow", "identityiq": "IdentityIQ", "xstore": "Xstore", "webdriver": "WebDriver",
            "codepipeline": "CodePipeline", "codebuild": "CodeBuild", "vs": "vs"}
TITLE_SCHEMA = {"type": "object", "required": ["title", "angle"], "properties": {
    "title": {"type": "string"}, "angle": {"type": "string"}}}


SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "vs", "with"}


def nice(s: str) -> str:
    """Title case for headlines (US style): acronyms kept, short function words lower case except the first."""
    out = []
    for i, w in enumerate(s.split()):
        lw = w.lower()
        out.append(ACRONYMS.get(lw) or (lw if i and lw in SMALL_WORDS else w[:1].upper() + w[1:]))
    return " ".join(out)


def _plural(k: str) -> bool:
    last = k.split()[-1] if k.split() else ""
    return last.endswith("s") and not last.endswith("ss") and not last.isupper()


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


@dataclass
class Candidate:
    course: Course
    keyword: str
    intent: str  # comparison | career | explainer | news | commercial
    timing: str = "evergreen"
    news: ResearchSignal | None = None
    components: dict = field(default_factory=dict)
    signals: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    excluded: str | None = None
    lessons: list = field(default_factory=list)  # accepted lesson ids applied to the score

    @property
    def score(self) -> float:
        return max(0.0, round(sum(self.components.values()), 1))


def overlaps(keyword: str, other_keyword: str, other_title: str) -> bool:
    """Would an article on `keyword` cannibalise an existing topic? Same keyword, mostly the same keyword terms,
    or every keyword term already in the other topic's title."""
    kt = terms(_core(keyword))
    if not kt:
        return False
    return keyword == other_keyword or jaccard(kt, terms(_core(other_keyword))) >= 0.5 or kt <= terms(other_title)


def intent_of(keyword: str) -> str:
    k = keyword.lower()
    if " vs " in f" {k} " or "versus" in k or "compare" in k:
        return "comparison"
    if re.search(r"\b(career|salary|salaries|jobs?|roles?|skills)\b", k):
        return "career"
    if re.search(r"\b(training|course|certification|learn)\b", k):
        return "commercial"
    return "explainer"


def _latest(db: Session, source: str, kinds: tuple[str, ...]) -> list[ResearchSignal]:
    run_id = db.scalar(select(ResearchSignal.run_id).where(ResearchSignal.source == source,
                                                           ResearchSignal.simulated.is_(False))
                       .order_by(ResearchSignal.run_id.desc()).limit(1))
    if run_id is None:
        return []
    return list(db.scalars(select(ResearchSignal).where(ResearchSignal.run_id == run_id,
                                                        ResearchSignal.kind.in_(kinds))))


def candidates(db: Session) -> list[Candidate]:
    usable = {c.source_id: c for c in db.scalars(select(Course).where(Course.review_status == "REVIEW"))}
    out: list[Candidate] = []
    for s in sources("seed"):
        c = usable.get(int(s["course_id"]))
        if c:
            out.append(Candidate(c, s["term"], intent_of(s["term"])))
    # A career angle for courses with an official occupation (BLS/O*NET): a different search intent from the
    # product explainer, so it does not cannibalise it (9 Dec: topics are not limited to product documentation).
    first_seed = {}
    for s in sources("seed"):
        first_seed.setdefault(int(s["course_id"]), s["term"])
    for r in sources("soc"):
        cid = int(r["course_id"])
        if cid in usable and cid in first_seed:
            product = " ".join(first_seed[cid].split()[:2]) if " vs " not in first_seed[cid] else \
                first_seed[cid].split(" vs ")[1]
            out.append(Candidate(usable[cid], f"{product} skills", "career"))
    # US queries from our own Search Console that map to a usable course with curated seeds.
    seeded = {int(s["course_id"]): terms(s["term"]) for s in sources("seed")}
    seen = {cand.keyword for cand in out}
    for q in _latest(db, "gsc", ("query",)):
        if q.data.get("period") != "current" or (q.value or 0) < 20 or q.term in seen:
            continue
        qt = terms(q.term)
        best, best_fit = None, 0.0
        for cid, st in seeded.items():  # the course whose seed terms the query covers best
            core = {t for t in st if t not in {"training", "course"}}
            if cid in usable and core and len(core & qt) >= max(1, len(core) - 1) and len(qt) <= 5:
                fit = len(core & qt) / len(core | qt)
                if fit > best_fit:
                    best, best_fit = cid, fit
        if best is not None:
            out.append(Candidate(usable[best], q.term, intent_of(q.term)))
            seen.add(q.term)
    # Release notes and advisories that name a seeded product, or a cleared course by its own name (9 Dec: the
    # trend lane is not limited to the curated seeds): time-sensitive candidates.
    generic = {"data", "analytics", "analysis", "cloud", "security", "testing", "development", "management",
               "developer", "admin", "administration", "engineering", "network", "networking", "business",
               "digital", "marketing", "programming", "database", "science", "intelligence", "web", "design"}
    named = {cid: terms(c.name) - {"training", "course", "certification", "fundamentals", "advanced"}
             for cid, c in usable.items() if len(c.name.split()) <= 3 and "generic_name" not in (c.flags or [])}
    named = {cid: t for cid, t in named.items() if t - generic}  # "Data Analytics" names a field, not a product
    for n in _latest(db, "rss", ("news",)):
        nt = terms(n.term)
        if not NEWS_WORDS.search(n.term):
            continue
        for cid, st in seeded.items():
            core = {t for t in st if len(t) > 3} - {"architecture", "licensing", "pipeline"}
            if cid in usable and core and core <= nt:
                out.append(Candidate(usable[cid], n.term[:120], "news", timing="timely", news=n))
                break
        else:
            for cid, core in named.items():
                if core and len(core) >= 1 and all(len(t) > 3 for t in core) and core <= nt:
                    out.append(Candidate(usable[cid], n.term[:120], "news", timing="timely", news=n))
                    break
    return out


def score(db: Session, cands: list[Candidate]) -> list[Candidate]:
    now = utcnow()
    gsc_q = [q for q in _latest(db, "gsc", ("query",)) if q.data.get("period") == "current"]
    gsc_p = [p for p in _latest(db, "gsc", ("page",)) if p.data.get("period") == "current"]
    se = {s.data.get("course_id"): s for s in _latest(db, "stackexchange", ("tag_activity",))}
    wiki = {s.data.get("course_id"): s for s in _latest(db, "wikipedia", ("pageviews",))}
    bing = {s.term: s for s in _latest(db, "bing", ("keyword_us",))}
    jobs = {s.term: s for s in _latest(db, "usajobs", ("federal_postings",))}
    comp = _latest(db, "competitors", ("competitor_page",))
    docs = {}
    for d in sources("doc"):
        docs.setdefault(int(d["course_id"]), []).append(d)
    wiki_articles = {int(w["course_id"]) for w in sources("wiki")}
    socs = {int(r["course_id"]) for r in sources("soc")}
    recent = db.execute(select(Topic.title, Topic.keyword, Topic.course_ids, Topic.status, Topic.created_at,
                               Topic.evidence)
                        .where(Topic.created_at > now - timedelta(days=180),
                               Topic.status.not_in(("rejected", "expired")))).all()
    published = db.scalars(select(ContentItem).where(ContentItem.channel == "blog",
                                                     ContentItem.kind == "blog_post",
                                                     ContentItem.status.in_(("pending", "approved", "published")),
                                                     ContentItem.is_sample.is_(False))).all()
    from app.blog import learning
    lessons = learning.accepted(db)
    for c in cands:
        kt = terms(c.keyword)
        cid = c.course.source_id
        sig = c.signals
        # Business fit: a usable course is required; course pages already shown to US searchers rank higher.
        page_imp = sum(float(p.value or 0) for p in gsc_p if c.course.page_url and p.term == c.course.page_url)
        c.components["business_fit"] = 15 + 10 * min(1.0, page_imp / 300)
        if page_imp:
            sig.append({"source": "Search Console", "label": "US impressions of the course page (90 days)",
                        "value": int(page_imp), "us": True})
        # US demand: our own US impressions for matching queries, Bing US impressions, federal postings.
        imp = sum(float(q.value or 0) for q in gsc_q if kt and len(kt & terms(q.term)) >= max(1, len(kt) - 1))
        demand = 14 * min(1.0, math.log10(1 + imp) / math.log10(501))
        if imp:
            sig.append({"source": "Search Console", "label": "US impressions of matching queries (90 days)",
                        "value": int(imp), "us": True})
        if c.keyword in bing:
            b = float(bing[c.keyword].value or 0)
            demand += 4 * min(1.0, math.log10(1 + b) / 3)
            sig.append({"source": "Bing", "label": "US Bing impressions, last 4 weeks (not Google volume)",
                        "value": int(b), "us": True})
        if c.keyword in jobs and (jobs[c.keyword].value or 0) > 0:
            demand += 2
            sig.append({"source": "USAJOBS", "label": "Open US federal postings", "value": int(jobs[c.keyword].value),
                        "us": True})
        c.components["us_demand"] = min(20.0, demand)
        c.components["intent"] = {"comparison": 15, "career": 15, "commercial": 12, "explainer": 10,
                                  "news": 8}[c.intent]
        # Gap: competitors' coverage of the same terms, and how fresh it is.
        theirs = [p for p in comp if kt and terms(p.term) <= kt | {"tutorial", "training"} and
                  len(terms(p.term) & kt) >= max(1, len(kt) - 1)]
        if not theirs:
            c.components["gap"] = 10
            c.reasons.append("No competitor page found in their sitemaps for this exact topic")
        else:
            fresh = [p for p in theirs if p.observed_on and (now.date() - p.observed_on).days < 180]
            c.components["gap"] = 5 if fresh else 15
            sig.append({"source": "Competitor sitemaps", "label": f"{len(theirs)} competitor page(s); "
                        f"{len(fresh)} updated in the last 6 months", "value": len(theirs),
                        "url": theirs[0].url})
        # Momentum: growth in two or more independent sources ("watch" if only one).
        ups = []
        if cid in se:
            g = se[cid].data.get("growth")
            sig.append({"source": "Stack Overflow", "label": f"Questions tagged {se[cid].term}, last 28 days",
                        "value": int(se[cid].value or 0), "url": se[cid].url})
            if g is not None and g > 0.1:
                ups.append("Stack Overflow")
        if cid in wiki:
            g = wiki[cid].data.get("growth")
            sig.append({"source": "Wikipedia", "label": f"Monthly pageviews of “{wiki[cid].term}” (global)",
                        "value": int(wiki[cid].value or 0), "url": wiki[cid].url})
            if g is not None and g > 0.1:
                ups.append("Wikipedia")
        if c.keyword in bing and (bing[c.keyword].data.get("growth") or 0) > 0.1:
            ups.append("Bing")
        c.components["momentum"] = 10 if len(ups) >= 2 else 5 if ups else 0
        if ups:
            c.reasons.append("Growing on " + " and ".join(ups) + ("" if len(ups) >= 2 else " (one source: watch)"))
        if c.news is not None:
            sig.append({"source": c.news.data.get("feed", "Release notes"), "label": "Published "
                        f"{c.news.observed_on:%-d %b %Y}", "value": None, "url": c.news.url})
        # Evidence availability: vendor documentation is required for product claims.
        n_docs = len(docs.get(cid, []))
        n_src = n_docs + (cid in wiki_articles) + (cid in socs) + (c.news is not None)
        if n_docs == 0 and c.news is None:
            c.excluded = "waits: no vendor documentation source for this course yet"
        elif n_src < 2:
            c.excluded = "waits: fewer than two sources available"
        c.components["evidence"] = 10 if n_src >= 3 else 6
        c.components["cluster"] = 5 if PILLARS.get(c.course.category or "") else 0
        # Penalties: cannibalisation, cool-down, our own existing page.
        pen = 0
        for t in recent:
            same_intent = (t.evidence or {}).get("intent", intent_of(t.keyword)) == c.intent
            if overlaps(c.keyword, t.keyword, t.title) and (same_intent or c.keyword == t.keyword):
                c.excluded = f"overlaps an existing topic: “{t.title}”"
            elif cid in (t.course_ids or []) and t.status in ("approved", "drafting", "drafted") \
                    and (now - t.created_at).days < 90:
                pen = max(pen, 15)
        for item in published:
            v = item.current_version
            if v and jaccard(kt, terms(v.title)) >= 0.5:
                c.excluded = f"overlaps our post “{v.title}”"
        own = [p for p in gsc_p if "/blog-details/" in p.term and kt and kt <= terms(p.term.replace("-", " "))]
        if own:
            pen += 20
            c.reasons.append("We already have a blog page on this; consider a refresh instead")
        c.components["penalties"] = -pen
        # Learned (accepted lessons only, capped at ±10): what earlier posts of this kind achieved.
        adj, hits = learning.topic_adjustment(lessons, intent=c.intent, pillar=PILLARS.get(c.course.category or "",
                                                                                         "IT careers"))
        if hits:
            c.components["learned"] = adj
            c.lessons = [x.id for x in hits]
            c.reasons.append("Lessons " + ", ".join(f"#{x.id}" for x in hits) + f": {adj:+.1f} "
                             "(results of earlier posts like this)")
    return cands


def confidence(c: Candidate) -> str:
    srcs = {s["source"] for s in c.signals}
    us = any(s.get("us") for s in c.signals)
    return "high" if len(srcs) >= 3 and us else "medium" if len(srcs) >= 2 else "low"


# Titles inform; they do not advertise: no superlatives or hype, no course/training/enrolment wording.
HYPE = re.compile(r"\b(?:best|top|ultimate|leading|#1|number one|must[- ]have|secrets?|guaranteed?|revolutionary|"
                  r"game[- ]changer|unlock\w*|master(?:ing)?|courses?|training|enrol\w*|bootcamp|certification "
                  r"course|(?:comprehensive|complete|definitive) guide|powerful|supercharge\w*|skyrocket\w*|"
                  r"today)\b", re.IGNORECASE)


def _angle_ok(angle: str) -> bool:
    from app.blog.validators import FILLER
    return 20 <= len(angle) <= 240 and not HYPE.search(angle) and not FILLER.search(angle)


def _core(keyword: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\b(?:course|courses|training|online|certification|class(?:es)?)\b", " ",
                                     keyword, flags=re.IGNORECASE)).strip()


def _title_ok(db: Session, title: str, keyword: str) -> bool:
    if not (20 <= len(title) <= 70) or not (terms(_core(keyword)) & terms(title)) or HYPE.search(title):
        return False
    return compliance.passed([ch for ch in compliance.run_checks(db, title, "")
                              if ch["rule"] in ("No prices or payment terms", "No banned claims",
                                                "Only courses cleared for marketing")])


def template_title(c: Candidate, tpl: dict | None = None) -> tuple[str, str]:
    k = nice(_core(c.keyword))
    tid = (tpl or {}).get("id")
    if tid == "career":
        return f"Thinking About a Career With {k}? What the Work Looks Like", \
            f"What people who work with {k} do, the skills that matter and a realistic way to start."
    if tid == "mistakes":
        return f"Learning {k}? Avoid These Common Mistakes", \
            f"Practical habits that make {k} easier to learn and use well."
    if tid == "how_to":
        return f"How to Get Started With {k}", f"A practical walk-through of {k} for people who use it at work."
    if tid == "explainer":
        return f"{k} Explained: What It Does and Why Teams Use It", \
            f"A plain-English guide to {k} and where it fits in real work."
    if c.intent == "commercial":
        return f"How to Learn {k}: Skills, Tools and a Practical Path", \
            f"What {k} work involves and the skills to build first, from official documentation."
    if c.intent == "comparison":
        a, _, b = c.keyword.partition(" vs ")
        return f"{nice(a)} vs {nice(b)}: Key Differences and When to Use Each", \
            f"An evidence-based comparison of {nice(a)} and {nice(b)} for US teams choosing a tool."
    if c.intent == "news":
        return c.keyword[:70], f"What this change means in practice for {nice(c.course.name)} teams."
    if c.intent == "career":
        return f"{k}: Skills and Roles Explained", "What the role involves and the skills it needs, from official sources."
    if _plural(k):
        return f"{k}: How They Work and When to Use Them", f"A source-backed explainer of {k} for practitioners."
    return f"{k}: How It Works and When to Use It", f"A source-backed explainer of {k} for practitioners."


def write_title(db: Session, c: Candidate, tpl: dict | None = None) -> tuple[str, str]:
    """An engaging, specific headline in the template's style and a one-line angle. The model proposes wording;
    code validates it (length, topic words, no hype, no course or training wording, no numbers)."""
    title, angle = template_title(c, tpl)
    style = (f"Headline approach: {tpl['headline']}\nReader: {tpl['audience']}\n" if tpl else "")
    prompt = (f"Topic: {_core(c.keyword)}\nSearch intent: {c.intent}\n{style}"
              f"Write one engaging, specific blog headline (under 65 characters) for US readers that includes the "
              f"topic words and makes a potential learner want to click, without clickbait: no hype or "
              f"superlatives, no years or numbers, and not the words course or training. Also write a "
              f"one-sentence angle saying what the reader gets. JSON only.")
    try:
        out = gateway.generate(db, "blog", prompt, task="blog.meta", schema=TITLE_SCHEMA,
                               system="You write precise technical blog titles. Output JSON only.")
        t = re.sub(r"[*_`#]+", "", str(out.data.get("title", ""))).strip().strip('"“”')
        a = re.sub(r"[*_`#]+", "", str(out.data.get("angle", ""))).strip().strip('"“”')
        if _title_ok(db, t, c.keyword) and not re.search(r"\d", t.replace(c.keyword, "")):
            return t, (a if _angle_ok(a) else angle)
    except (gateway.ModelError, gateway.SpendCapReached, AttributeError):
        pass
    return title, angle


def propose_batch(db: Session, *, limit: int = 6, batch: str | None = None, use_model: bool = True,
                  user: User | None = None, slots: list | None = None, timely_only: bool = False,
                  min_score: float = 0.0) -> list[Topic]:
    """Score every candidate, keep the best `limit` (not excluded), store them as Gate 1 proposals, each with the
    editorial template that suits it (varied across the batch) and, when `slots` is given (the weekly plan), its
    planned publishing slot."""
    from app.blog import templates as TPL
    now = utcnow()
    batch = batch or f"{now:%G-W%V}"
    cands = score(db, candidates(db))
    ranked = sorted((c for c in cands if not c.excluded and (c.timing == "timely" or not timely_only)
                     and c.score >= min_score), key=lambda c: (c.timing != "timely", -c.score))
    # A keyword appears once per batch (unique constraint), whatever happened to its earlier topic.
    chosen, used_kw, per_course = [], set(db.scalars(select(Topic.keyword).where(Topic.batch == batch))), {}
    for c in ranked:
        if c.keyword in used_kw or per_course.get(c.course.source_id, 0) >= 2:
            continue
        if any(jaccard(terms(c.keyword), terms(o.keyword)) >= 0.5 for o in chosen):
            continue
        chosen.append(c)
        used_kw.add(c.keyword)
        per_course[c.course.source_id] = per_course.get(c.course.source_id, 0) + 1
        if len(chosen) >= limit:
            break
    booked = schedule.taken(db)
    from app.blog import learning
    prefs = learning.template_preferences(learning.accepted(db))
    recent_tpl = [e.get("template") for e in db.scalars(
        select(Topic.evidence).where(Topic.created_at > now - timedelta(days=21)).order_by(Topic.created_at))
        if e and e.get("template")]
    free = list(slots or [])
    topics = []
    for c in chosen:
        tpl = TPL.select(db, c.intent, c.timing, c.keyword, recent_tpl, prefs)
        recent_tpl.append(tpl["id"])
        title, angle = write_title(db, c, tpl) if use_model else template_title(c, tpl)
        slot = free.pop(0) if free else schedule.next_slot(db, timing=c.timing, booked=booked)
        booked.append(slot)
        expires = (now + timedelta(days=14)).date() if c.timing == "timely" else None
        t = Topic(batch=batch, title=title, keyword=c.keyword[:120], angle=angle, course_ids=[c.course.source_id],
                  score=c.score, confidence=confidence(c), timing=c.timing, expires_on=expires,
                  rationale="; ".join(c.reasons) or "Ranked by the score components shown",
                  evidence={"components": {k: round(v, 1) for k, v in c.components.items()}, "signals": c.signals,
                            "intent": c.intent, "lane": "new", "proposed_slot": slot.isoformat(),
                            "template": tpl["id"], "audience": tpl["audience"], "lessons": c.lessons,
                            "course": {"id": c.course.source_id, "name": c.course.name,
                                       "page_url": c.course.page_url},
                            "news_url": c.news.url if c.news is not None else None},
                  status="proposed")
        db.add(t)
        topics.append(t)
    db.flush()
    audit.record(db, "topics.proposed", user=user, actor=None if user else "agent:blog",
                 detail={"batch": batch, "proposed": [t.id for t in topics],
                         "excluded": [{"keyword": c.keyword, "why": c.excluded} for c in cands if c.excluded][:30]})
    return topics


# --- Gate 1 ---------------------------------------------------------------------------------------------

class TopicError(Exception):
    pass


def decide(db: Session, topic_id: int, user: User, decision: str, *, reason: str | None = None,
           title: str | None = None, ip: str | None = None) -> Topic:
    from app.jobs import queue
    from app.permissions import can
    if not can(user.role, "approvals.decide"):
        raise TopicError("Only the marketing owner can decide")
    t = db.scalar(select(Topic).where(Topic.id == topic_id).with_for_update())
    if t is None or t.status != "proposed":
        raise TopicError("This topic is no longer waiting for a decision")
    if t.expires_on and t.expires_on < utcnow().date():
        t.status = "expired"
        raise TopicError("This time-sensitive topic has expired")
    if title is not None:
        title = title.strip()
        if not _title_ok(db, title, t.keyword):
            raise TopicError("Title must be 20–70 characters, include the keyword and pass the compliance checks")
        if title != t.title:
            audit.record(db, "topic.title_edited", user=user, entity_type="topic", entity_id=t.id,
                         detail={"from": t.title, "to": title}, ip=ip)
            t.title = title
    if decision == "approve":
        t.status, t.decided_by, t.decided_at = "approved", user.id, utcnow()
        queue.enqueue(db, "blog.generate", f"generate:topic:{t.id}", {"topic_id": t.id}, max_attempts=3)
    elif decision == "reject":
        if not (reason or "").strip():
            raise TopicError("Give a reason")
        t.status, t.decided_by, t.decided_at, t.reason = "rejected", user.id, utcnow(), reason.strip()[:500]
    else:
        raise TopicError("Unknown decision")
    audit.record(db, f"topic.{t.status}", user=user, entity_type="topic", entity_id=t.id,
                 detail={"title": t.title, "reason": reason}, ip=ip)
    return t


def retry(db: Session, topic_id: int, user: User, ip: str | None = None) -> Topic:
    """A failed draft goes back to the agent (the Gate 1 approval still stands); each retry is a new job."""
    from app.jobs import queue
    from app.permissions import can
    if not can(user.role, "approvals.decide"):
        raise TopicError("Only the marketing owner can decide")
    t = db.scalar(select(Topic).where(Topic.id == topic_id).with_for_update())
    if t is None or t.status != "failed":
        raise TopicError("Only a topic whose draft failed can be retried")
    n = int((t.evidence or {}).get("retries", 0)) + 1
    if n > 3:
        raise TopicError("Retried 3 times already; reject it or propose it again later")
    t.status, t.evidence = "approved", {**t.evidence, "retries": n}
    # A topic that already has a package failed on a regeneration: retrying it is a regeneration (9 Dec audit: a
    # plain retry was a no-op that left the topic stuck in "approved").
    payload = {"topic_id": t.id, **({"regenerate": True} if t.item_id else {})}
    queue.enqueue(db, "blog.generate", f"generate:topic:{t.id}:retry{n}", payload, max_attempts=3)
    audit.record(db, "topic.retry", user=user, entity_type="topic", entity_id=t.id,
                 detail={"retry": n, "previous_failure": (t.evidence.get("failure") or {}).get("why")}, ip=ip)
    return t


REGENERATE_FROM = ("pending", "rejected", "withdrawn")


def regenerate(db: Session, item_id: int, user: User, ip: str | None = None) -> Topic:
    """Gate 2: send a package back to the agent for a fresh draft from the same approved topic. The new draft is a
    new version of the same item (pending again, so no earlier approval can publish it). Not for approved or
    published items: reopen or unpublish first. At most 3 regenerations per topic."""
    from app.jobs import queue
    from app.models import ContentItem
    from app.permissions import can
    if not can(user.role, "approvals.decide"):
        raise TopicError("Only the marketing owner can decide")
    item = db.scalar(select(ContentItem).where(ContentItem.id == item_id).with_for_update())
    if item is None or item.channel != "blog" or item.status not in REGENERATE_FROM:
        raise TopicError("Only a pending, rejected or withdrawn blog package can be regenerated")
    from sqlalchemy.exc import OperationalError
    try:  # the drafting job locks this row briefly at its start and end: answer at once instead of waiting
        t = db.scalar(select(Topic).where(Topic.item_id == item.id).with_for_update(nowait=True))
    except OperationalError as e:
        raise TopicError("The agent is drafting this article right now; try again when it has finished") from e
    if t is None:
        raise TopicError("This package has no topic to draft from")
    if t.status in ("approved", "drafting"):  # a regeneration is already queued or running (double click)
        raise TopicError("A new draft is already being prepared for this package")
    n = int((t.evidence or {}).get("regenerations", 0)) + 1
    if n > 3:
        raise TopicError("Regenerated 3 times already; edit the text, or reject the package")
    t.status, t.evidence = "approved", {**(t.evidence or {}), "regenerations": n}
    queue.enqueue(db, "blog.generate", f"generate:topic:{t.id}:regen{n}", {"topic_id": t.id, "regenerate": True},
                  max_attempts=3)
    audit.record(db, "content.regenerate_requested", user=user, entity_type="content", entity_id=item.id,
                 detail={"topic": t.id, "regeneration": n, "previous_status": item.status}, ip=ip)
    return t
