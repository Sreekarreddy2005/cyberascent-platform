"""Revisions of live posts (learning loop, 12 Dec 2026).

A revision is its own Gate 2 item (kind `blog_revision`, external_ref `<post ref>-rev<n>`, meta.revision_of = the
post's item id), so approvals, edits, rejections and audit work as for any package, and the live post is untouched
until the revision is approved. Publishing it updates the live post in place at the same address
(`website.revise`, which relies on the website API's `keep_live`), then the post's own record gets the approved
text as its newest version (`learning.apply_revision`).

Two kinds:
* **snippet**: impressions without clicks. New headline, meta title and description only, from the queries the post
  is shown for. One structured model call, validated like any package's metadata; the article body is unchanged.
* **rewrite**: close to page one, readers leaving, no course visits, or decaying clicks. The full single-request
  pipeline (evidence, claim verification, compliance, checks) with a brief built from the cause and the queries,
  at the same slug.
"""
import re

from sqlalchemy.orm import Session

from app import approvals, compliance, gateway
from app.blog import learning, pipeline, render, validators
from app.blog import templates as T
from app.models import ContentItem, Topic

SNIPPET_SCHEMA = {"type": "object", "properties": {
    "headline": {"type": "string"}, "meta_title": {"type": "string"}, "meta_description": {"type": "string"}},
    "required": ["headline", "meta_title", "meta_description"]}

BRIEFS = {
    "striking_distance": "It ranks on page two for these searches. Answer them directly: give each its own clear "
                         "section or FAQ answer, with concrete steps or examples from the FACTS.",
    "weak_engagement": "Readers left quickly. Open with the reader's problem in the first sentence, give the first "
                       "useful step within 100 words, and use short paragraphs and lists.",
    "weak_cta": "Readers stayed but did not go on to the course. Tie the course to the problem a section solves, "
                "where it is relevant, in one natural sentence.",
    "decay": "It is losing US clicks. Bring it up to date from the FACTS and answer what people search for now.",
}


class RevisionFailed(Exception):
    def __init__(self, message: str, report: dict | None = None):
        super().__init__(message)
        self.report = report or {}


def _queries_text(queries: list[dict]) -> str:
    return "\n".join(f"- “{q['query']}”: {q['impressions']:.0f} US impressions, {q['clicks']:.0f} clicks, "
                     f"average position {q['position']:.1f}" for q in queries[:8]) or "- (no query data yet)"


def create(db: Session, item: ContentItem, cause: str, queries: list[dict], provider=None,
           before_call=None) -> ContentItem:
    if item.status != "published" or item.kind != "blog_post":
        raise RevisionFailed("Only a published blog post can be revised")
    n = len(learning.revisions_of(db, item.id)) + 1
    ref = learning.revision_ref(item, n)
    if cause == "weak_snippet":
        return snippet(db, item, ref, queries, provider, before_call)
    topic = db.query(Topic).filter(Topic.item_id == item.id).one_or_none()
    if topic is None:
        raise RevisionFailed("This post has no topic to rewrite from")
    v = item.current_version
    brief = (f"REVISION BRIEF: this article is live and is being revised. {BRIEFS.get(cause, BRIEFS['decay'])}\n"
             f"US searches it already appears for:\n{_queries_text(queries)}\n"
             f"Keep the same subject and keyword; do not mention that the article was revised.")
    why = (f"Revision of the live post “{v.title}”: {learning.CAUSES[cause][1]}. "
           f"Approving updates the live post in place, at the same address.")
    return pipeline.generate_marketing(
        db, topic, provider, fresh=True, before_call=before_call,
        revision={"ref": ref, "slug": v.meta["slug"], "revision_of": item.id, "cause": cause, "brief": brief,
                  "queries": queries[:8], "title": v.title, "rationale": why})


def snippet(db: Session, item: ContentItem, ref: str, queries: list[dict], provider=None,
            before_call=None) -> ContentItem:
    v = item.current_version
    m = dict(v.meta)
    kw = m.get("keyword") or ""
    tpl = T.by_id((m.get("template") or {}).get("id")) or {}
    intro_plain = re.sub(r"\s+", " ", render.plain(v.body.split("\n## ", 1)[0])).strip()
    lessons_text, lessons_applied = learning.writer_guidance(db, template=tpl.get("id"), intent=m.get("intent"),
                                                             pillar=None)
    prompt = (f"A live blog article is shown in US Google results but rarely clicked. Write a better search "
              f"snippet.\nCurrent headline: {v.title}\nCurrent meta title: {m.get('meta_title')}\n"
              f"Current meta description: {m.get('meta_description')}\nMain keyword: {kw}\n"
              f"The article opens with: {intro_plain[:600]}\n"
              f"US searches it appears for:\n{_queries_text(queries)}\n"
              + (f"\n{lessons_text}\n" if lessons_text else "") +
              "\nReturn JSON: headline (40-70 characters, includes the keyword, promises one concrete outcome); "
              "meta_title (30-47 characters, includes the keyword, no brand name); meta_description (130-150 "
              "characters, says what the reader gets, uses only facts from the opening). No prices, no hype, no "
              "first person.")
    problems: list[str] = []
    for _attempt in range(2):
        out = gateway.generate(db, "blog", prompt, task="blog.meta", schema=SNIPPET_SCHEMA, work_ref=ref,
                               provider=provider, before_call=before_call)
        d = out.data or {}
        headline = re.sub(r"\s+", " ", str(d.get("headline", ""))).strip().strip('"').rstrip(".")
        t_raw = re.sub(r"\s+", " ", str(d.get("meta_title", ""))).strip().strip('"').rstrip(".")
        full = t_raw + " | CyberAscent" if t_raw and len(t_raw) + 13 <= 60 else t_raw
        desc = re.sub(r"\s+", " ", str(d.get("meta_description", ""))).strip().strip('"')
        if len(desc) > 155:  # same rule as a new package: cut at a clause boundary (9 Dec: local models overshoot)
            desc = pipeline.meta_description(desc, kw)
        problems = pipeline.meta_problems(full, desc, kw, intro_plain + " " + headline)
        if not 20 <= len(headline) <= 70:
            problems.append(f"headline is {len(headline)} characters (must be 20-70)")
        if compliance.find_price(headline) or validators.FILLER.search(headline):
            problems.append("headline has a price or filler")
        if headline == v.title and full == m.get("meta_title") and desc == m.get("meta_description"):
            problems.append("nothing changed")
        if not problems:
            break
        prompt += f"\n\nYour previous answer had these problems; fix them: {'; '.join(problems)}"
    if problems:
        raise RevisionFailed("No usable headline and description", {"problems": problems})
    desc = validators.us_spelling(desc)[0]
    checks = (validators.seo(headline, full, desc, m["slug"], kw, v.body,
                             words=tuple(tpl.get("words") or (300, 3000)))
              + [validators.storable_check(title=headline, body=v.body, meta_title=full, meta_description=desc)])
    blocked = [c for c in checks if not c["ok"] and c["severity"] == "block"]
    if blocked:
        raise RevisionFailed("Blocking checks failed", {"blocked": blocked})
    meta = {**m, "meta_title": full, "meta_description": desc, "validation": checks, "meta_source": "model",
            "revision_of": item.id, "lessons_applied": lessons_applied,
            "revision": {"cause": "weak_snippet", "kind": "snippet", "queries": queries[:8],
                         "before": {"title": v.title, "meta_title": m.get("meta_title"),
                                    "meta_description": m.get("meta_description")}},
            "media_ref": m.get("media_ref") or item.external_ref}  # images unchanged: the post's own files
    meta.pop("revised_at", None)
    meta.pop("revised_by_item", None)
    why = (f"Revision of the live post “{v.title}”: {learning.CAUSES['weak_snippet'][1]}. New headline and search "
           f"description only; the article text is unchanged. Approving updates the live post in place.")
    return approvals.submit(db, external_ref=ref, module="blog", kind="blog_revision", channel="blog",
                            title=headline, body=v.body, meta=meta, rationale=why, author="agent:blog")
