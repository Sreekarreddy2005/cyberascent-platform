"""Turn fetched HTML into plain text and pick the passages relevant to a topic.

Fetched pages are untrusted: only visible text survives (no scripts, no attributes, no links), and the result is
later handed to a model as quoted data inside clearly marked SOURCE blocks, never as instructions.
"""
import re
from html.parser import HTMLParser

_SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "button", "select",
         "template", "iframe", "head"}
_BLOCK = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "br", "section", "article", "main", "pre",
          "blockquote", "dd", "dt", "td", "th", "table", "ul", "ol"}
_HEAD = {"h1", "h2", "h3", "h4"}


class _Extract(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.title, self.in_title = "", False
        self.parts: list[str] = []
        self.main_parts: list[str] | None = None
        self.main_depth = 0

    def _out(self) -> list[str]:
        return self.main_parts if self.main_depth else self.parts

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag in _SKIP:
            self.skip += 1
        if tag in ("main", "article") and self.main_parts is None:
            self.main_parts, self.main_depth = [], 1
        elif self.main_depth and tag in ("main", "article"):
            self.main_depth += 1
        if tag in _BLOCK:
            self._out().append("\n")
        if tag in _HEAD and not self.skip:
            self._out().append("## ")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in _SKIP and self.skip:
            self.skip -= 1
        if tag in _BLOCK:
            self._out().append("\n")
        if self.main_depth and tag in ("main", "article"):
            self.main_depth -= 1

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self._out().append(data)


def html_to_text(html: str) -> tuple[str, str]:
    """(title, text). Prefers the page's <main>/<article> content when present."""
    p = _Extract()
    p.feed(html)
    p.close()
    parts = p.main_parts if p.main_parts and sum(len(x) for x in p.main_parts) > 500 else p.parts
    text = "".join(parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    lines = [ln.strip() for ln in text.split("\n")]
    return re.sub(r"\s+", " ", p.title).strip(), "\n".join(ln for ln in lines if ln).strip()


_WORD = re.compile(r"[a-z0-9][a-z0-9+#.\-]*")
STOP = {"a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "how", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "their", "this", "to", "was", "were", "what", "when", "where", "which", "who", "why", "will", "with", "you", "your", "can", "vs", "versus"}


def terms(s: str) -> set[str]:
    return {w.strip(".-") for w in _WORD.findall(s.lower()) if w.strip(".-") and w not in STOP and len(w) > 1}


def passages(text: str, query_terms: set[str], budget: int = 1800, min_len: int = 60) -> str:
    """The paragraphs that best match the topic, in page order, within a character budget."""
    paras = [p.strip() for p in re.split(r"\n(?=## )|\n{1,}", text) if len(p.strip()) >= min_len]
    scored = []
    for i, p in enumerate(paras):
        overlap = len(terms(p) & query_terms)
        if overlap:
            scored.append((overlap, -i, i, p))
    keep, used = [], 0
    for _, _, i, p in sorted(scored, reverse=True):
        if used + len(p) > budget:
            continue
        keep.append((i, p))
        used += len(p) + 1
    return "\n".join(p for _, p in sorted(keep))
