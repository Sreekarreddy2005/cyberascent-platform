"""Content approval (CLAUDE.md rule 8).

* Every change makes a new immutable version with a SHA-256 of its content.
* An approval records the version id **and** its hash. It counts only while that version is current.
* Editing approved content creates a new version and returns the item to pending.
* Only the marketing owner decides. Items that fail a compliance check cannot be approved.
* Approving enqueues the publish job with a business key bound to the version, so it runs once.
"""
import hashlib
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, compliance
from app.jobs import queue
from app.models import Approval, ContentItem, ContentVersion, User
from app.permissions import can
from app.security import utcnow

REJECT_REASONS = {
    "off_brand": "Off brand or wrong tone",
    "inaccurate": "Inaccurate course facts",
    "claim": "Makes a claim we cannot support",
    "timing": "Wrong timing or channel",
    "duplicate": "Duplicate of other content",
    "other": "Other (see note)",
}


class ApprovalError(Exception):
    pass


def content_hash(title: str, body: str, meta: dict) -> str:
    canonical = json.dumps({"title": title, "body": body, "meta": meta}, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def submit(db: Session, *, external_ref: str, module: str, kind: str, channel: str, title: str, body: str,
           meta: dict | None = None, rationale: str | None = None, scheduled_for=None, author: str,
           user: User | None = None, is_sample: bool = False) -> ContentItem:
    """Create an item or add a new version to it. Idempotent: an identical version is not duplicated."""
    meta = meta or {}
    item = db.scalar(select(ContentItem).where(ContentItem.external_ref == external_ref).with_for_update())
    if item is None:
        item = ContentItem(external_ref=external_ref, module=module, kind=kind, channel=channel,
                           rationale=rationale, scheduled_for=scheduled_for, status="pending", is_sample=is_sample)
        db.add(item)
        db.flush()
        audit.record(db, "content.created", user=user, actor=None if user else author, entity_type="content",
                     entity_id=item.id, detail={"external_ref": external_ref, "channel": channel})
    elif item.status in ("published",):
        raise ApprovalError("Published content cannot be changed here; withdraw it first")

    h = content_hash(title, body, meta)
    if item.current_version is not None and item.current_version.content_hash == h:
        return item  # same content again: nothing to do

    next_no = (db.scalar(select(func.max(ContentVersion.version_no)).where(ContentVersion.item_id == item.id))
               or 0) + 1
    checks = compliance.run_checks(db, title, body, meta)
    version = ContentVersion(item_id=item.id, version_no=next_no, title=title, body=body, meta=meta,
                             content_hash=h, checks=checks, checks_passed=compliance.passed(checks),
                             created_by=user.email if user else author)
    db.add(version)
    db.flush()

    previous = item.status
    item.current_version_id = version.id
    item.status = "pending"
    item.updated_at = utcnow()
    if rationale is not None:
        item.rationale = rationale
    if scheduled_for is not None:
        item.scheduled_for = scheduled_for
    db.flush()
    db.refresh(item)
    audit.record(db, "content.version_added", user=user, actor=None if user else author, entity_type="content",
                 entity_id=item.id, detail={"version": next_no, "hash": h, "checks_passed": version.checks_passed,
                                            "previous_status": previous})
    if previous == "approved":
        audit.record(db, "approval.invalidated_by_edit", user=user, actor=None if user else author,
                     entity_type="content", entity_id=item.id, detail={"new_version": next_no})
    return item


def _locked_item(db: Session, item_id: int) -> ContentItem:
    item = db.scalar(select(ContentItem).where(ContentItem.id == item_id).with_for_update())
    if item is None:
        raise ApprovalError("Item not found")
    return item


def approve(db: Session, item_id: int, version_id: int, user: User, ip: str | None = None) -> ContentItem:
    if not can(user.role, "approvals.decide"):
        raise ApprovalError("Only the marketing owner can decide")
    item = _locked_item(db, item_id)
    v = item.current_version
    if v is None or v.id != version_id:
        raise ApprovalError("This item changed since you opened it. Review the latest version.")
    if item.status != "pending":
        raise ApprovalError(f"Item is {item.status}, not pending")
    if not v.checks_passed:
        raise ApprovalError("A compliance check failed. Edit the content to fix it first.")
    appr = Approval(item_id=item.id, version_id=v.id, content_hash=v.content_hash, decision="approved",
                    decided_by=user.id, scheduled_for=item.scheduled_for)
    db.add(appr)
    db.flush()
    item.status = "approved"
    item.updated_at = utcnow()
    audit.record(db, "approval.approved", user=user, entity_type="content", entity_id=item.id,
                 detail={"version": v.version_no, "hash": v.content_hash}, ip=ip)
    # One publish job per approval decision. The target side is idempotent by external_ref as well.
    # It waits for the item's scheduled time; an item with no (or a past) schedule goes out at once.
    run_after = item.scheduled_for if item.scheduled_for and item.scheduled_for > utcnow() else None
    queue.enqueue(db, "content.publish", f"publish:{item.id}:{v.id}:{appr.id}",
                  {"item_id": item.id, "version_id": v.id, "content_hash": v.content_hash, "approval_id": appr.id},
                  run_after=run_after)
    return item


def reject(db: Session, item_id: int, version_id: int, user: User, reason: str, note: str | None = None,
           ip: str | None = None) -> ContentItem:
    if not can(user.role, "approvals.decide"):
        raise ApprovalError("Only the marketing owner can decide")
    if reason not in REJECT_REASONS:
        raise ApprovalError("Choose a reason")
    if reason == "other" and not (note or "").strip():
        raise ApprovalError("Add a note when the reason is Other")
    item = _locked_item(db, item_id)
    v = item.current_version
    if v is None or v.id != version_id:
        raise ApprovalError("This item changed since you opened it. Review the latest version.")
    if item.status != "pending":
        raise ApprovalError(f"Item is {item.status}, not pending")
    db.add(Approval(item_id=item.id, version_id=v.id, content_hash=v.content_hash, decision="rejected",
                    reason=reason, note=(note or "").strip() or None, decided_by=user.id))
    item.status = "rejected"
    item.updated_at = utcnow()
    audit.record(db, "approval.rejected", user=user, entity_type="content", entity_id=item.id,
                 detail={"version": v.version_no, "reason": reason, "note": note}, ip=ip)
    return item


def reopen(db: Session, item_id: int, user: User, ip: str | None = None) -> ContentItem:
    """Undo a decision before anything is published. A queued publish job will see the approval is gone."""
    if not can(user.role, "approvals.decide"):
        raise ApprovalError("Only the marketing owner can decide")
    item = _locked_item(db, item_id)
    if item.status not in ("approved", "rejected"):
        raise ApprovalError(f"Item is {item.status}; only approved or rejected items can be reopened")
    previous = item.status
    item.status = "pending"
    item.updated_at = utcnow()
    audit.record(db, "approval.reopened", user=user, entity_type="content", entity_id=item.id,
                 detail={"previous_status": previous}, ip=ip)
    return item


def batch_approve(db: Session, pairs: list[tuple[int, int]], user: User, ip: str | None = None) -> dict:
    """Approve many at once. Items that fail checks or changed meanwhile are skipped, never forced."""
    done, skipped = [], []
    for item_id, version_id in pairs:
        try:
            with db.begin_nested():
                approve(db, item_id, version_id, user, ip)
            done.append(item_id)
        except ApprovalError as e:
            skipped.append({"item_id": item_id, "why": str(e)})
    audit.record(db, "approval.batch", user=user, detail={"approved": done, "skipped": skipped}, ip=ip)
    return {"approved": done, "skipped": skipped}


def valid_approval(db: Session, item_id: int, version_id: int, content_hash_: str, approval_id: int) -> bool:
    """The publish step calls this inside its own transaction: is this exact content still approved?"""
    item = db.get(ContentItem, item_id)
    if item is None or item.status != "approved" or item.current_version_id != version_id:
        return False
    if item.current_version.content_hash != content_hash_:
        return False
    latest = db.scalar(select(Approval).where(Approval.item_id == item_id)
                       .order_by(Approval.decided_at.desc(), Approval.id.desc()).limit(1))
    return latest is not None and latest.id == approval_id and latest.decision == "approved" \
        and latest.version_id == version_id and latest.content_hash == content_hash_ \
        and latest.scheduled_for == item.scheduled_for  # the approved time, too


def reschedule(db: Session, item_id: int, when, user: User, ip: str | None = None) -> ContentItem:
    """Change the publish time of a pending item (the approver accepts or edits the slot before approving).
    An approved item must be reopened first: its approval covers the time it was approved for."""
    from app.blog import schedule
    if not can(user.role, "approvals.decide"):
        raise ApprovalError("Only the marketing owner can decide")
    item = _locked_item(db, item_id)
    if item.status != "pending":
        raise ApprovalError("Reopen the item first: its approval covers the time it was approved for")
    issues = schedule.problems(db, when, exclude_item_id=item.id) if item.channel == "blog" else []
    if issues:
        nxt = schedule.next_slot(db, exclude_item_id=item.id, after=max(when, utcnow()))
        raise ApprovalError(f"That time is not available ({'; '.join(issues)}). Next free slot: "
                            f"{schedule.fmt_et_pt(nxt)}")
    previous = item.scheduled_for
    item.scheduled_for = when
    item.updated_at = utcnow()
    audit.record(db, "content.rescheduled", user=user, entity_type="content", entity_id=item.id,
                 detail={"from": previous.isoformat() if previous else None, "to": when.isoformat()}, ip=ip)
    return item


def recheck_pending(db: Session, user: User | None = None) -> int:
    """Re-run compliance checks on pending items, e.g. after the claims list or catalogue changes.
    Only the check result is refreshed; the content and its hash never change."""
    n = 0
    for item in db.scalars(select(ContentItem).where(ContentItem.status == "pending")):
        v = item.current_version
        if v is None:
            continue
        checks = compliance.run_checks(db, v.title, v.body, v.meta)
        if checks != v.checks:
            v.checks, v.checks_passed = checks, compliance.passed(checks)
            n += 1
    audit.record(db, "content.rechecked", user=user, actor=None if user else "system", detail={"changed": n})
    return n
