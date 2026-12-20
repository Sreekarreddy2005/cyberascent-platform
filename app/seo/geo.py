"""AI-visibility panel (HLD SEO-08, GEO): a fixed set of US learner questions, asked of AI assistants once a month;
each answer is analysed for whether CyberAscent is mentioned, recommended or cited, which competitors appear, and
which sources the assistant used.

Free now: answers are recorded by a person (asked in the assistant's own app, pasted into the portal), with the
date and the assistant named. API providers are an interface only: none is enabled without a configured key AND
the owner's written approval of the spend (OPEN-ITEMS: optional budgets). Answer text is outside data: stored and
matched, never treated as instructions and never passed to a model.

AI answers vary run to run; results are reported as shares over the panel, never as a ranking guarantee (SEO-12).
"""
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.models import GeoQuestion, GeoRun
from app.security import utcnow
from app.seo.families import BRANDED

QUESTIONS_FILE = Path("knowledge/geo_questions.csv")
PROVIDERS = {"chatgpt": "ChatGPT", "perplexity": "Perplexity", "gemini": "Gemini", "copilot": "Microsoft Copilot",
             "claude": "Claude", "google_ai": "Google AI Overview / AI Mode"}
COMPETITORS = ("MindMajix", "igmGuru", "HKR Trainings", "ACTE", "Simplilearn", "Edureka", "Intellipaat", "Udemy",
               "Coursera", "LinkedIn Learning", "Pluralsight", "KnowledgeHut", "Great Learning", "Multisoft",
               "Tekslate", "Trailhead", "Oracle University", "NICE Actimize Academy", "Tricentis Academy",
               "Collibra University", "Microsoft Learn", "Udacity", "edX")
URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
RECOMMEND_RE = re.compile(r"\b(recommend|consider|top|best|good option|try|check out|options? include|such as)\b",
                          re.IGNORECASE)
MAX_ANSWER = 20000


def load_questions(db: Session, path: Path | None = None) -> int:
    """Idempotent: adds new questions, keeps existing ones (and their history)."""
    n = 0
    with (path or QUESTIONS_FILE).open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            text = (row.get("text") or "").strip()
            if not text or db.scalar(select(GeoQuestion.id).where(GeoQuestion.text == text)):
                continue
            db.add(GeoQuestion(text=text, family=row["family"].strip(), intent=row["intent"].strip(), active=True))
            n += 1
    db.flush()
    return n


def current_panel() -> str:
    return f"{utcnow():%Y-%m}"


def analyse(answer: str, sources: list[str] | None = None) -> dict:
    text = answer or ""
    urls = list(dict.fromkeys(URL_RE.findall(text) + list(sources or [])))
    ours = [u for u in urls if (urlsplit(u).hostname or "").endswith("cyberascent.com")]
    mentioned = bool(BRANDED.search(text)) or bool(ours)
    recommended = False
    for m in BRANDED.finditer(text):  # named in a list of options, or next to a recommending word
        before = text[max(0, m.start() - 120):m.start()]
        listed = re.search(r"(\d+[.)]|[-*•])\s*\**\s*$", before[-14:])
        if listed or RECOMMEND_RE.search(before[-80:] + text[m.end():m.end() + 60]):
            recommended = True
            break
    comps = [c for c in COMPETITORS if re.search(rf"\b{re.escape(c)}\b", text, re.IGNORECASE)]
    hosts = [urlsplit(u).hostname or "" for u in urls]
    return {"mentioned": mentioned, "recommended": recommended, "cited": bool(ours), "our_urls": ours[:10],
            "competitors": comps, "sources": [h for h in dict.fromkeys(hosts) if h][:20]}


def record(db: Session, *, question_id: int, provider: str, answer: str, user, panel: str | None = None,
           sources: list[str] | None = None, model: str | None = None) -> GeoRun:
    if provider not in PROVIDERS:
        raise ValueError("Unknown assistant")
    q = db.get(GeoQuestion, question_id)
    if q is None:
        raise ValueError("Unknown question")
    answer = (answer or "").strip()
    if not answer:
        raise ValueError("Paste the assistant's answer")
    panel = panel or current_panel()
    rep = (db.scalar(select(GeoRun.repetition).where(GeoRun.panel == panel, GeoRun.question_id == q.id,
                                                     GeoRun.provider == provider)
                     .order_by(GeoRun.repetition.desc()).limit(1)) or 0) + 1
    a = analyse(answer[:MAX_ANSWER], sources)
    run = GeoRun(panel=panel, question_id=q.id, provider=provider, model=(model or None), repetition=rep,
                 answer=answer[:MAX_ANSWER], recorded_by=user.email, **a)
    db.add(run)
    db.flush()
    audit.record(db, "geo.answer_recorded", user=user, entity_type="geo_run", entity_id=run.id,
                 detail={"panel": panel, "question": q.id, "provider": provider, "mentioned": a["mentioned"]})
    return run


def summary(db: Session, panel: str | None = None) -> dict:
    panels = sorted({p for p in db.scalars(select(GeoRun.panel).distinct())}, reverse=True)
    panel = panel or (panels[0] if panels else current_panel())
    questions = db.scalars(select(GeoQuestion).where(GeoQuestion.active.is_(True)).order_by(GeoQuestion.family,
                                                                                           GeoQuestion.id)).all()
    runs = db.scalars(select(GeoRun).where(GeoRun.panel == panel)).all()
    by_q = defaultdict(list)
    for r in runs:
        by_q[r.question_id].append(r)
    n = len(runs)
    comp = Counter(c for r in runs for c in r.competitors)
    src = Counter(s for r in runs for s in r.sources)
    fam = defaultdict(lambda: {"answers": 0, "mentioned": 0, "cited": 0})
    qfam = {q.id: q.family for q in questions}
    for r in runs:
        f = fam[qfam.get(r.question_id, "other")]
        f["answers"] += 1
        f["mentioned"] += r.mentioned
        f["cited"] += r.cited
    return {"panel": panel, "panels": panels, "questions": questions, "by_question": by_q, "answers": n,
            "asked": len(by_q), "mention_rate": (sum(r.mentioned for r in runs) / n) if n else None,
            "recommend_rate": (sum(r.recommended for r in runs) / n) if n else None,
            "cite_rate": (sum(r.cited for r in runs) / n) if n else None,
            "competitors": comp.most_common(10), "sources": src.most_common(10),
            "families": dict(fam), "providers": PROVIDERS}


class ProviderNotEnabled(Exception):
    pass


def ask_via_api(provider: str, question: str):
    """Interface for an automated panel (Perplexity, OpenAI, Gemini APIs). Deliberately not enabled: each is a
    paid service and needs the owner's written approval and a key (OPEN-ITEMS 'Waiting on you' 8)."""
    raise ProviderNotEnabled(f"{PROVIDERS.get(provider, provider)} API is not enabled: it is a paid service. "
                             "Record answers manually, or approve the budget and add a key.")
