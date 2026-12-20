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


def _key(key_file: str | None = None) -> tuple[str, str]:
    p = Path(key_file or get_settings().website_key_file)
    try:
        d = json.loads(p.read_text())
    except FileNotFoundError:
        raise PublishRefused(f"Website API key file {p} is missing") from None
    if len(d.get("secret", "")) < 32:
        raise PublishRefused("Website API key is not configured")
    return d["key_id"], d["secret"]


def is_live_target() -> bool:
    return (urlsplit(get_settings().website_api_url).hostname or "").lower().endswith("cyberascent.com")


def _base(purpose: str = "publish") -> str:
    s = get_settings()
    if purpose == "seo":
        if is_live_target() and not (s.env == "production" and s.allow_live_seo_execution):
            raise PublishRefused("Automated SEO changes on the live website are disabled: they need the client's "
                                 "written approval, CA_ENV=production and CA_ALLOW_LIVE_SEO_EXECUTION=true")
    elif is_live_target() and not (s.env == "production" and s.allow_live_publish):
        raise PublishRefused("Publishing to the live website is disabled: it needs the client's written approval, "
                             "CA_ENV=production and CA_ALLOW_LIVE_PUBLISH=true")
    return s.website_api_url.rstrip("/")


class Client:
    """purpose="publish" uses the publishing key; purpose="seo" uses the SEO executor's own key (seo scope only)."""

    def __init__(self, transport: httpx.BaseTransport | None = None, purpose: str = "publish"):
        self.base = _base(purpose)
        self.kid, self.secret = _key(get_settings().website_seo_key_file if purpose == "seo" else None)
        self.http = httpx.Client(base_url=self.base, timeout=30, transport=transport, follow_redirects=False)

    def call(self, method: str, path: str, body: dict | None = None, allow: tuple[int, ...] = ()) -> dict:
        """Signed call. Statuses in `allow` are returned (with "_status") instead of raised."""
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
        if r.status_code in allow:
            return {**data, "_status": r.status_code}
        if r.status_code in (429, 500, 502, 503, 504):
            raise PublishError(f"{method} {path}: HTTP {r.status_code} {data.get('code', '')}")
        if r.status_code >= 400:
            raise PublishRefused(f"{method} {path}: HTTP {r.status_code} {data.get('code', '')} "
                                 f"{json.dumps(data.get('detail', {}))[:300]}")
        return data

    def page(self, path: str) -> tuple[int, str]:
        r = self.http.get(path)
        return r.status_code, r.text

    def head_location(self, path: str) -> tuple[int, str | None]:
        """Status and Location of a page, without following redirects."""
        try:
            r = self.http.get(path)
        except httpx.HTTPError as e:
            raise PublishError(f"Website unreachable: {type(e).__name__}") from e
        return r.status_code, r.headers.get("location")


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
    if item.kind == "blog_revision":
        raise PublishRefused("A revision of a live post cannot be previewed on the website (it would create a "
                             "second post at the same address). Compare it with the live version on this page.")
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


def revise(db: Session, revision: ContentItem, client: Client | None = None) -> dict:
    """Apply an approved revision (kind blog_revision) to the live post in place: same external_ref, same slug,
    `keep_live` so the website does not return it to draft. If the website answers with a draft (a site without
    keep_live support), the original approved text is saved and published again at once and the revision is
    refused, so a live post is never left offline or showing text the platform does not record as live."""
    v = revision.current_version
    m = v.meta
    original = db.get(ContentItem, m.get("revision_of"))
    if m.get("type") != "blog_package" or original is None:
        raise PublishRefused("Not a revision of a blog post")
    if original.status != "published":
        raise PublishRefused("The original post is not published; a revision only updates a live post")
    if original.current_version.meta.get("slug") != m["slug"]:
        raise PublishRefused("A revision must keep the live post's address")
    client = client or Client()
    ref = original.external_ref
    if client.call("GET", f"/api/v1/posts/{ref}").get("state") != "published":
        raise PublishRefused("The website does not show the original post as published; revision refused")
    body = _post_body(ref, v.title, m, _upload_images(client, m.get("media_ref") or revision.external_ref, m))
    body["keep_live"] = True
    saved = client.call("POST", "/api/v1/posts", body)
    if saved.get("state") != "published":
        ov = original.current_version
        om = ov.meta
        client.call("POST", "/api/v1/posts",
                    _post_body(ref, ov.title, om, _upload_images(client, om.get("media_ref") or ref, om)))
        client.call("POST", f"/api/v1/posts/{ref}/publish")
        raise PublishRefused("The website does not support in-place updates yet (keep_live). The live post was "
                             "restored to its approved text at once; deploy the website API change first.")
    result = verify(client, ref, m["slug"], saved.get("content_sha256"))
    if not result["verified"]:
        audit.record(db, "publish.verification_failed", actor="system:worker", entity_type="content",
                     entity_id=revision.id, detail=result)
    return {"channel": "blog", "revision_of": original.id, **result}


def unpublish(db: Session, item: ContentItem, client: Client | None = None) -> dict:
    client = client or Client()
    d = client.call("POST", f"/api/v1/posts/{item.external_ref}/unpublish")
    return {"state": d.get("state"), "url": d.get("url")}
