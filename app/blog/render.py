"""Markdown → safe HTML. The model writes Markdown only; raw HTML in it is never interpreted.

markdown-it-py renders with `html` disabled (any tag in the text becomes literal text); nh3 then keeps only an
allow-list that is a subset of the website's own sanitiser (libraries/Ca_html_sanitizer.php), with https links
only and rel="noopener noreferrer". The website sanitises again on receipt.
"""
import re

import nh3
from markdown_it import MarkdownIt

TAGS = {"p", "br", "hr", "h2", "h3", "h4", "strong", "em", "code", "pre", "blockquote", "ul", "ol", "li", "a",
        "img", "figure", "figcaption", "table", "thead", "tbody", "tr", "th", "td", "sup", "sub"}
ATTRS = {"a": {"href", "title"}, "img": {"src", "alt", "width", "height", "loading"}, "th": {"scope"}}

_md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable("table")


def _safe_url(url: str) -> bool:
    return url.startswith("https://") or (url.startswith("/") and not url.startswith("//"))


def to_html(markdown: str) -> str:
    raw = _md.render(markdown)
    clean = nh3.clean(raw, tags=TAGS, attributes=ATTRS, url_schemes={"https"}, link_rel="noopener noreferrer",
                      strip_comments=True)
    # nh3 keeps relative URLs; drop protocol-relative ones (//host) which would leave the site.
    clean = re.sub(r'(href|src)="//[^"]*"', r'\1="#"', clean)
    return clean


def links(markdown: str) -> list[str]:
    """Every link and image target in the Markdown, as written."""
    tokens = _md.parse(markdown)
    out = []
    for t in tokens:
        for c in t.children or []:
            if c.type == "link_open":
                out.append(c.attrGet("href") or "")
            elif c.type == "image":
                out.append(c.attrGet("src") or "")
    return out


def headings(markdown: str) -> list[tuple[int, str]]:
    tokens = _md.parse(markdown)
    out = []
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            out.append((int(t.tag[1]), tokens[i + 1].content))
    return out


def plain(markdown: str) -> str:
    """Visible text only (for word counts, keyword checks and claim checks)."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", markdown)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#*_`>|]", " ", text)
    return re.sub(r"\s+", " ", text).strip()
