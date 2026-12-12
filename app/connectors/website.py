"""Blog publisher: the website's signed publishing API (CA-AIMA-SPEC-001 + the media endpoint).

Every call is signed: HMAC-SHA256 over ``timestamp.METHOD.path.raw_body`` with the key in
``secrets/website-api.json`` (never in code, Git or logs). Retries are safe: the website is idempotent by
``external_ref`` and media by (external_ref, name).

Publish = upload each approved image (and confirm the stored bytes hash to the approved hash) → create or update
the draft with the approved HTML → publish → verify (API state and hash, page 200, canonical, BlogPosting JSON-LD,
sitemap). Unpublish returns the post to draft; nothing is ever deleted.

Safety: the connector refuses the live site unless the environment is production AND allow_live_publish is set,
both of which need the client's written approval (CLAUDE.md). Locally it talks to the Docker test bench.
"""
import base64
import hashlib
import hmac
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.models import ContentItem


class PublishError(Exception):
    """Temporary or unexpected failure; the job retries."""


class PublishRefused(Exception):
    """Must not be retried: configuration or policy refuses this publish."""


def _key() -> tuple[str, str]:
    p = Path(get_settings().website_key_file)
    try:
        d = json.loads(p.read_text())
    except FileNotFoundError:
        raise PublishRefused(f"Website API key file {p} is missing") from None
    if len(d.get("secret", "")) < 32:
        raise PublishRefused("Website API key is not configured")
    return d["key_id"], d["secret"]


def _base() -> str:
    s = get_settings()
    host = (urlsplit(s.website_api_url).hostname or "").lower()
    if host.endswith("cyberascent.com") and not (s.env == "production" and s.allow_live_publish):
        raise PublishRefused("Publishing to the live website is disabled: it needs the client's written approval, "
                             "CA_ENV=production and CA_ALLOW_LIVE_PUBLISH=true")
    return s.website_api_url.rstrip("/")


class Client:
    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.base = _base()
        self.kid, self.secret = _key()
        self.http = httpx.Client(base_url=self.base, timeout=30, transport=transport, follow_redirects=False)

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        raw = b"" if body is None else json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()
        ts = str(int(time.time()))
        sig = hmac.new(self.secret.encode(), ts.encode() + b"." + method.encode() + b"." + path.encode() + b"." + raw,
                       hashlib.sha256).hexdigest()
        headers = {"X-CA-Key": self.kid, "X-CA-Timestamp": ts, "X-CA-Signature": sig,
                   "Content-Type": "application/json"}
        try:
            r = self.http.request(method, path, content=raw if method != "GET" else None, headers=headers)
        except httpx.HTTPError as e:
            raise PublishError(f"Website API unreachable: {type(e).__name__}") from e
        try:
            data = r.json()
        except ValueError:
            data = {"_raw": r.text[:200]}
        if r.status_code in (429, 500, 502, 503, 504):
            raise PublishError(f"{method} {path}: HTTP {r.status_code} {data.get('code', '')}")
        if r.status_code >= 400:
            raise PublishRefused(f"{method} {path}: HTTP {r.status_code} {data.get('code', '')} "
                                 f"{json.dumps(data.get('detail', {}))[:300]}")
        return data

    def page(self, path: str) -> tuple[int, str]:
        r = self.http.get(path)
        return r.status_code, r.text


def _local_path(url: str) -> str:
    """Live URL → the same path on the configured site (the test bench serves the same paths)."""
    s = get_settings()
    return "/" + url[len(s.live_host):] if url.startswith(s.live_host) else urlsplit(url).path


def verify(client: Client, ref: str, slug: str, expect_hash: str | None) -> dict:
    d = client.call("GET", f"/api/v1/posts/{ref}")
    checks = {"state_published": d.get("state") == "published",
              "hash_matches_draft": expect_hash is None or d.get("content_sha256") == expect_hash}
    status, html = client.page(_local_path(d["url"]))
    checks["page_200"] = status == 200
    canonical = re.search(r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"', html)
    checks["canonical"] = bool(canonical) and canonical.group(1).endswith(f"/blog-details/{slug}")
    ld_ok = False
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        items = data.get("@graph", [data]) if isinstance(data, dict) else data
        ld_ok = ld_ok or any(isinstance(i, dict) and i.get("@type") == "BlogPosting" for i in items)
    checks["json_ld_blogposting"] = ld_ok
    status, sitemap = client.page("/sitemap.php")
    checks["in_sitemap"] = status == 200 and f"/blog-details/{slug}<" in sitemap
    return {"url": d["url"], "website_id": d.get("id"), "content_sha256": d.get("content_sha256"),
            "published_at": d.get("published_at"), "checks": checks, "verified": all(checks.values())}


def _upload_images(client: Client, ref: str, m: dict) -> dict:
    """Upload each package image; the stored bytes must hash to the approved hash and land at the approved path."""
    folder = Path(get_settings().media_dir) / ref
    stored = {}
    for img in m.get("images", []):
        data = (folder / f"{img['name']}.png").read_bytes()
        if hashlib.sha256(data).hexdigest() != img["sha256"]:
            raise PublishRefused(f"Image {img['name']} on disk differs from the approved image")
        r = client.call("POST", "/api/v1/media", {"external_ref": ref, "name": img["name"],
                                                  "content_base64": base64.b64encode(data).decode()})
        if r.get("sha256") != img["sha256"] or "/" + r.get("path", "") != img["path"]:
            raise PublishRefused(f"Website stored image {img['name']} differently from the approved one")
        stored[img["name"]] = r["file"]
    return stored


def _post_body(ref: str, title: str, m: dict, stored: dict) -> dict:
    post = {"external_ref": ref, "title": title, "slug": m["slug"], "description": m["html"],
            "short_description": m["meta_description"], "meta_title": m["meta_title"],
            "meta_description": m["meta_description"], "canonical_url": m["canonical_url"],
            "created_by": "ca-platform"}
    if "featured" in stored:
        post["image"] = post["og_image"] = stored["featured"]
    return post


def preview(db: Session, item: ContentItem, client: Client | None = None) -> str:
    """Save the current version as a **draft** on the website and return its signed preview link (noindex, valid
    3 days), so the reviewer sees the article exactly as the site renders it before approving. Refuses a post that
    is published on the website: saving a draft would take it offline (Api::saveDraft always stores a draft).
    Same live-site refusal as publishing."""
    v = item.current_version
    m = v.meta
    if m.get("type") != "blog_package":
        raise PublishRefused("Not a blog package")
    if item.status == "published":
        raise PublishRefused("This post is live; previewing would return it to draft. Unpublish it first.")
    client = client or Client()
    ref = item.external_ref
    try:
        if client.call("GET", f"/api/v1/posts/{ref}").get("state") == "published":
            raise PublishRefused("The website shows this post as published; preview refused")
    except PublishRefused as e:
        if "HTTP 404" not in str(e):
            raise
    draft = client.call("POST", "/api/v1/posts", _post_body(ref, v.title, m, _upload_images(client, ref, m)))
    url = draft.get("preview_url") or ""
    parts = urlsplit(url)
    if not re.fullmatch(r"/blog-details/\d+", parts.path or "") or not parts.query.startswith("preview="):
        raise PublishError("The website returned no usable preview link")
    audit.record(db, "content.preview_created", actor="system:web", entity_type="content", entity_id=item.id,
                 detail={"version": v.version_no, "website_id": draft.get("id")})
    return get_settings().website_preview_base.rstrip("/") + parts.path + "?" + parts.query


def publish(db: Session, item: ContentItem, client: Client | None = None) -> dict:
    v = item.current_version
    m = v.meta
    if m.get("type") != "blog_package":
        raise PublishRefused("Not a blog package")
    client = client or Client()
    ref = item.external_ref
    draft = client.call("POST", "/api/v1/posts", _post_body(ref, v.title, m, _upload_images(client, ref, m)))
    client.call("POST", f"/api/v1/posts/{ref}/publish")
    result = verify(client, ref, m["slug"], draft.get("content_sha256"))
    if not result["verified"]:
        audit.record(db, "publish.verification_failed", actor="system:worker", entity_type="content",
                     entity_id=item.id, detail=result)
    return {"channel": "blog", **result}


def unpublish(db: Session, item: ContentItem, client: Client | None = None) -> dict:
    client = client or Client()
    d = client.call("POST", f"/api/v1/posts/{item.external_ref}/unpublish")
    return {"state": d.get("state"), "url": d.get("url")}
