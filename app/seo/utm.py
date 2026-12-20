"""One campaign-tag standard for every link the platform puts outside the website (HLD ANA-02).

utm_source  = where the link is placed (linkedin, facebook, instagram, x, reddit, whatsapp, email, newsletter)
utm_medium  = social | email | messaging | referral | cpc (cpc only once paid media is approved)
utm_campaign = yyyy-mm-<family or topic slug>, lower case, hyphens only
utm_content = optional post or variant id
GA4 reports these as session source / medium / campaign, so every enquiry can be traced to the post that brought it.
"""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SOURCES = {"linkedin", "facebook", "instagram", "x", "reddit", "whatsapp", "email", "newsletter", "youtube"}
MEDIUMS = {"social", "email", "messaging", "referral", "cpc"}
SITE_HOSTS = {"www.cyberascent.com", "cyberascent.com"}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:60]


def tag(url: str, *, source: str, medium: str, campaign: str, content: str | None = None) -> str:
    parts = urlsplit(url)
    if (parts.hostname or "").lower() not in SITE_HOSTS:
        raise ValueError("Only links to cyberascent.com are tagged")
    if source not in SOURCES or medium not in MEDIUMS:
        raise ValueError(f"Unknown source or medium: {source} / {medium}")
    camp = slug(campaign)
    if not re.fullmatch(r"\d{4}-\d{2}-[a-z0-9-]+", camp):
        raise ValueError("Campaign must look like yyyy-mm-topic")
    q = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
    q += [("utm_source", source), ("utm_medium", medium), ("utm_campaign", camp)]
    if content:
        q.append(("utm_content", slug(content)))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), parts.fragment))
