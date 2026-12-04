import pytest
from sqlalchemy import select

from app import approvals
from app.jobs.handlers import publish
from app.models import Approval, ContentItem, Job
from tests.conftest import load_kb, make_user


def submit(db, body="A clean post about SAP FICO careers.", ref="ref-1"):
    return approvals.submit(db, external_ref=ref, module="social", kind="social_post", channel="linkedin",
                            title="Title", body=body, author="agent:test")


def test_nothing_passes_until_knowledge_base_is_loaded(db):
    item = submit(db)
    assert item.status == "pending" and not item.current_version.checks_passed
    owner = make_user(db, "marketing_owner")
    with pytest.raises(approvals.ApprovalError, match="compliance"):
        approvals.approve(db, item.id, item.current_version_id, owner)


def test_approve_binds_to_version_and_enqueues_one_publish_job(db):
    load_kb(db)
    item = submit(db)
    owner = make_user(db, "marketing_owner")
    approvals.approve(db, item.id, item.current_version_id, owner)
    a = db.scalar(select(Approval))
    assert a.version_id == item.current_version_id and a.content_hash == item.current_version.content_hash
    jobs = db.scalars(select(Job).where(Job.kind == "content.publish")).all()
    assert len(jobs) == 1


def test_only_marketing_owner_decides(db):
    load_kb(db)
    item = submit(db)
    for role in ("admin", "sales", "executive", "delivery_support"):
        with pytest.raises(approvals.ApprovalError, match="marketing owner"):
            approvals.approve(db, item.id, item.current_version_id, make_user(db, role))


def test_edit_after_approval_returns_to_pending_and_stale_publish_refused(db):
    load_kb(db)
    item = submit(db)
    owner = make_user(db, "marketing_owner")
    v1 = item.current_version_id
    approvals.approve(db, item.id, v1, owner)
    job = db.scalar(select(Job).where(Job.kind == "content.publish"))
    item = submit(db, body="An edited post about SAP FICO careers.")
    assert item.status == "pending" and item.current_version_id != v1
    assert publish(db, job)["outcome"] == "refused"


def test_approving_an_old_version_is_refused(db):
    load_kb(db)
    item = submit(db)
    old = item.current_version_id
    submit(db, body="Second version, also clean.")
    with pytest.raises(approvals.ApprovalError, match="changed"):
        approvals.approve(db, item.id, old, make_user(db, "marketing_owner"))


def test_same_content_twice_is_idempotent(db):
    item = submit(db)
    v = item.current_version_id
    assert submit(db).current_version_id == v


def test_price_and_banned_claims_block(db):
    load_kb(db)
    item = submit(db, body="100% placement guarantee! Only ₹4,999.")
    failed = [c["rule"] for c in item.current_version.checks if not c["ok"]]
    assert "No prices or payment terms" in failed and "No banned claims" in failed


def test_batch_skips_failing_items(db):
    load_kb(db)
    good = submit(db, ref="a")
    bad = submit(db, ref="b", body="We are the No.1 institute")
    res = approvals.batch_approve(db, [(good.id, good.current_version_id), (bad.id, bad.current_version_id)],
                                  make_user(db, "marketing_owner"))
    assert res["approved"] == [good.id] and len(res["skipped"]) == 1
    assert db.get(ContentItem, bad.id).status == "pending"


def test_reject_needs_reason_and_reopen(db):
    load_kb(db)
    item = submit(db)
    owner = make_user(db, "marketing_owner")
    with pytest.raises(approvals.ApprovalError):
        approvals.reject(db, item.id, item.current_version_id, owner, "nonsense")
    approvals.reject(db, item.id, item.current_version_id, owner, "off_brand")
    assert approvals.reopen(db, item.id, owner).status == "pending"


def test_sample_items_are_never_published(db):
    load_kb(db)
    item = approvals.submit(db, external_ref="s", module="social", kind="social_post", channel="linkedin",
                            title="T", body="Clean text.", author="agent:sample", is_sample=True)
    approvals.approve(db, item.id, item.current_version_id, make_user(db, "marketing_owner"))
    job = db.scalar(select(Job).where(Job.kind == "content.publish"))
    assert publish(db, job)["outcome"] == "held"
