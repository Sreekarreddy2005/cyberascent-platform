"""Editorial template library (knowledge/editorial_templates.json; principles in docs/editorial-research-2026-12.md).

A template is guidance for the writer (audience, intent, headline, intro, section plan, depth, visual, ending), not
text to copy. The agent picks one per topic from the topic's search intent and timing, preferring templates not used
recently so a week's articles do not read alike. Marketing owners can switch templates off in the portal
(Knowledge base); at least one per intent stays available because `select` falls back to any enabled template.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from sqlalchemy.orm import Session

FILE = Path("knowledge/editorial_templates.json")
SETTING_KEY = "editorial_templates"
REQUIRED = ("id", "name", "kicker", "intents", "audience", "search_intent", "headline", "intro", "sections", "depth",
            "examples", "visual", "engagement", "course_placement", "cta", "closing_question", "words", "seo")
HOW_TO = re.compile(r"\b(?:how to|set ?up|install\w*|configur\w*|fix\w*|troubleshoot\w*|migrat\w*|deploy\w*|"
                    r"build\w*|create|connect\w*)\b", re.IGNORECASE)


class TemplateError(ValueError):
    pass


def validate(data: dict) -> list[dict]:
    items = data.get("templates") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise TemplateError("No templates")
    seen = set()
    for t in items:
        missing = [k for k in REQUIRED if k not in t]
        if missing:
            raise TemplateError(f"Template {t.get('id', '?')} lacks {', '.join(missing)}")
        if not re.fullmatch(r"[a-z_]{3,30}", str(t["id"])) or t["id"] in seen:
            raise TemplateError(f"Bad or duplicate id {t['id']!r}")
        if t["visual"] not in ("none", "process", "table", "layers"):
            raise TemplateError(f"{t['id']}: visual must be none, process, table or layers")
        if not (isinstance(t["words"], list) and len(t["words"]) == 2 and 400 <= t["words"][0] < t["words"][1] <= 2000):
            raise TemplateError(f"{t['id']}: words must be [min, max] between 400 and 2000")
        seen.add(t["id"])
    return items


@lru_cache(maxsize=1)
def library() -> tuple[dict, ...]:
    return tuple(validate(json.loads(FILE.read_text())))


def by_id(tid: str | None) -> dict | None:
    return next((t for t in library() if t["id"] == tid), None)


def disabled(db: Session) -> set[str]:
    from app.models import PlatformSetting
    row = db.get(PlatformSetting, SETTING_KEY)
    return set((row.value or {}).get("disabled", [])) if row else set()


def enabled(db: Session) -> list[dict]:
    off = disabled(db)
    return [t for t in library() if t["id"] not in off] or list(library())


def candidates_for(intent: str, timing: str, keyword: str, pool: list[dict]) -> list[dict]:
    """Templates that suit a topic, best first."""
    if timing == "timely" or intent == "news":
        order = ["trend"]
    elif intent == "comparison":
        order = ["comparison"]
    elif intent == "career":
        order = ["career", "explainer"]
    elif HOW_TO.search(keyword):
        order = ["how_to", "explainer", "mistakes"]
    elif intent == "commercial":
        order = ["explainer", "career", "mistakes", "how_to"]
    else:
        order = ["explainer", "how_to", "mistakes", "career"]
    by = {t["id"]: t for t in pool}
    picked = [by[i] for i in order if i in by]
    return picked or [t for t in pool if intent in t["intents"]] or pool


def select(db: Session, intent: str, timing: str, keyword: str, recent: list[str] | None = None,
           prefs: dict[str, int] | None = None) -> dict:
    """The most suitable template, avoiding the ones used most recently (variety across a week). `prefs` (accepted
    lessons, learning.template_preferences) moves preferred templates forward and avoided ones back; an avoided
    template is still used when it is the only suitable one."""
    options = candidates_for(intent, timing, keyword, enabled(db))
    if prefs:
        options = sorted(options, key=lambda t: -prefs.get(t["id"], 0))  # stable: suitability order otherwise
    recent = recent or []
    fresh = [t for t in options if t["id"] not in recent]
    if fresh:
        return fresh[0]
    # `recent` is oldest first: take the suitable template whose last use is longest ago.
    return min(options, key=lambda t: max((i for i, x in enumerate(recent) if x == t["id"]), default=-1))


def guidance(t: dict) -> str:
    """The template as compact writer guidance (about 250 tokens)."""
    return (f"TEMPLATE: {t['name']}\n"
            f"- Reader: {t['audience']}\n- Search intent: {t['search_intent']}\n"
            f"- Opening: {t['intro']}\n- Suggested sections (adapt the wording to the topic; engaging H2s, not "
            f"documentation labels): {'; '.join(t['sections'])}\n- Technical depth: {t['depth']}\n"
            f"- Examples: {t['examples']}\n- Reader engagement: {t['engagement']}\n"
            f"- Length: {t['words'][0]}-{t['words'][1]} words. Shorter and engaging beats longer and repetitive.\n"
            f"- SEO: {t['seo']}")
