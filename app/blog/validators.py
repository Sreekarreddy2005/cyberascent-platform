"""Deterministic checks on a finished blog package (proposal v2 §8). No model is involved.

Each returns {"rule", "ok", "severity" ("block" | "warn"), "note"}. A package with any failed "block" check never
reaches Gate 2.
"""
import re
from urllib.parse import urlsplit

from app.blog import render
from app.research.text import terms

FIRST_PERSON = re.compile(
    r"\b(?:in my (?:experience|years|career)|I have (?:seen|worked|trained|used)|I've (?:seen|worked|used)|"
    r"we have (?:trained|helped|placed|seen)|we've (?:trained|helped|placed|seen)|our (?:learners|students|graduates|"
    r"alumni|trainees)|(?:students|learners) tell us|as a (?:trainer|consultant|developer) I|I recommend|"
    r"in our experience)\b", re.IGNORECASE)
FILLER = re.compile(
    r"\b(?:in today's (?:fast-paced|digital|ever-changing)\w*|ever-evolving|game[- ]changer|delve|unlock(?:ing)? the "
    r"(?:power|potential)|in conclusion|look no further|revolutioni[sz]e|seamless(?:ly)?|cutting-edge|"
    r"it is (?:important|worth) (?:to note|noting) that|in the realm of|embark on|a testament to)\b", re.IGNORECASE)
UK_US = {"optimise": "optimize", "optimisation": "optimization", "organisation": "organization",
         "organisations": "organizations", "analyse": "analyze", "analysed": "analyzed", "analysing": "analyzing",
         "colour": "color", "colours": "colors", "behaviour": "behavior", "centre": "center", "centralised":
         "centralized", "customise": "customize", "customisation": "customization", "licence": "license",
         "licences": "licenses", "modelling": "modeling", "catalogue": "catalog", "favour": "favor",
         "programme": "program", "programmes": "programs", "realise": "realize", "recognise": "recognize",
         "prioritise": "prioritize", "standardise": "standardize", "utilise": "utilize", "minimise": "minimize",
         "maximise": "maximize", "authorise": "authorize", "authorisation": "authorization", "visualise":
         "visualize", "visualisation": "visualization", "virtualisation": "virtualization", "labelled": "labeled",
         "travelling": "traveling", "enrol": "enroll", "defence": "defense", "artefact": "artifact"}
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "buff.ly", "is.gd", "rebrand.ly", "lnkd.in"}
BOILERPLATE_H2 = {"Frequently asked questions", "Where to go next", "Sources", "Further reading"}
MODIFIERS = {"course", "courses", "training", "online", "certification", "skills", "skill", "career", "careers",
             "learn", "learning", "tutorial", "beginners", "guide", "jobs", "job", "class", "classes",
             # generic product nouns: "MuleSoft Anypoint Platform" is named by "MuleSoft Anypoint" (9 Dec audit)
             "platform", "framework", "tool", "tools", "software", "suite", "studio", "service", "services"}
NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?%?")


def check(rule: str, ok: bool, note: str, severity: str = "block") -> dict:
    return {"rule": rule, "ok": bool(ok), "severity": severity, "note": note}


def us_spelling(text: str) -> tuple[str, list[str]]:
    """Convert British spellings to US English (en-US is the brand language). Returns (text, changes)."""
    changed = []

    def fix(m):
        w = m.group(0)
        us = UK_US[w.lower()]
        changed.append(w)
        return us.capitalize() if w[0].isupper() else us
    pat = re.compile(r"\b(" + "|".join(map(re.escape, UK_US)) + r")\b", re.IGNORECASE)
    return pat.sub(fix, text), changed


def numbers(text: str) -> set[str]:
    return {n.rstrip("%").replace(",", "") for n in NUMBER.findall(text)}


def shingles(text: str, n: int = 10) -> set[tuple]:
    w = re.findall(r"[a-z0-9]+", text.lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def seo(title: str, meta_title: str, meta_description: str, slug: str, keyword: str, markdown: str,
        words: tuple[int, int] = (800, 2000)) -> list[dict]:
    out = []
    hs = render.headings(markdown)
    text = render.plain(markdown)
    # The product words of the keyword, without search modifiers ("aws devops course online" → aws, devops): a
    # hook-first opening names the product within its first two paragraphs, not the whole query (9 Dec).
    kt = terms(keyword) - MODIFIERS or terms(keyword)
    intro = " ".join(text.split()[:150])
    out.append(check("One H1 (the title); body starts at H2", not [h for h in hs if h[0] == 1],
                     "Body has no H1" if not [h for h in hs if h[0] == 1] else "Body contains an H1"))
    h2 = [h for lv, h in hs if lv == 2]
    content = [h for h in h2 if h not in BOILERPLATE_H2]
    out.append(check("Content sections (H2, excluding FAQ, next steps and sources)", len(content) >= 3,
                     f"{len(content)} content sections (at least 3)"))
    out.append(check("Title length", 20 <= len(title) <= 70, f"{len(title)} characters (20–70)"))
    out.append(check("SEO title length", 20 <= len(meta_title) <= 60, f"{len(meta_title)} characters (≤ 60)"))
    n = len(meta_description)
    out.append(check("Meta description length", 70 <= n <= 155, f"{n} characters (70–155; 120–155 preferred)"))
    out.append(check("Meta description: preferred length", 120 <= n <= 155, f"{n} characters (120–155)", "warn"))
    out.append(check("Slug format", bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)) and 3 <= len(slug) <= 80,
                     slug))
    out.append(check("Keyword in title", bool(kt & terms(title)), keyword))
    out.append(check("Keyword in the opening", len(kt & terms(intro)) >= max(1, len(kt) - 1),
                     "Answer-first introduction mentions the topic"))
    out.append(check("Keyword in at least one H2", any(kt & terms(h) for h in h2), "", "warn"))
    n_words = len(text.split())
    out.append(check("Length: not thin", n_words >= 500, f"{n_words} words (at least 500)"))
    lo, hi = words  # the template's range: a concise, engaging article beats a long one (no reward for length)
    out.append(check("Length: within the template's range", lo * 0.9 <= n_words <= hi * 1.25,
                     f"{n_words} words ({lo}-{hi} for this template)", "warn"))
    return out


def link_checks(markdown: str, *, allowed_urls: set[str], course_urls: set[str], media_prefix: str) -> list[dict]:
    bad = []
    for url in render.links(markdown):
        host = (urlsplit(url).hostname or "").lower()
        if url.startswith(media_prefix):
            continue
        if not url.startswith("https://"):
            bad.append(f"{url[:60]} (not https)")
        elif re.fullmatch(r"[\d.]+|\[[0-9a-f:]+\]", host) or host in SHORTENERS:
            bad.append(f"{url[:60]} (IP address or link shortener)")
        elif url not in allowed_urls and url not in course_urls:
            bad.append(f"{url[:60]} (not a fetched source or a cleared course page)")
    return [check("Links: https, allow-listed, sources or cleared course pages only", not bad,
                  "; ".join(bad[:4]) or "All links are fetched sources or cleared course pages")]


def unstorable(text: str) -> list[str]:
    """Characters the website cannot store yet: its tables are latin1 (MariaDB latin1 = Windows-1252) until CR-001
    change 6. Em dashes and curly quotes are fine; arrows, the rupee sign and emoji are not (the API refuses them)."""
    out = []
    for c in text:
        if ord(c) > 127 and c not in out:
            try:
                c.encode("cp1252")
            except UnicodeEncodeError:
                out.append(c)
    return out


def storable_check(**fields: str) -> dict:
    bad = {k: unstorable(v or "") for k, v in fields.items()}
    bad = {k: v for k, v in bad.items() if v}
    return check("Characters the website can store", not bad,
                 "; ".join(f"{k}: {' '.join(v)}" for k, v in bad.items()) or "All fields fit the website's character set")


def text_checks(markdown: str, source_texts: list[str]) -> list[dict]:
    text = render.plain(markdown)
    out = []
    fp = FIRST_PERSON.findall(text)
    out.append(check("No invented first-person experience", not fp, ", ".join(sorted(set(fp))[:4]) or "None found"))
    fl = FILLER.findall(text)
    out.append(check("Filler phrases", len(fl) <= 2, ", ".join(sorted(set(fl))[:5]) or "None found",
                     "block" if len(fl) > 4 else "warn"))
    src = set().union(*(shingles(s) for s in source_texts)) if source_texts else set()
    copied = shingles(text) & src
    out.append(check("No close copying of sources (10-word overlap)", not copied,
                     " / ".join(" ".join(c) for c in list(copied)[:2]) or "No 10-word overlap with any source"))
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s]
    avg = sum(len(s.split()) for s in sentences) / max(1, len(sentences))
    out.append(check("Readability", avg <= 26, f"average sentence {avg:.0f} words", "warn"))
    return out
