"""All tables. Changes go through an Alembic migration (migrations/versions)."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

ROLES = ("admin", "marketing_owner", "sales", "executive", "delivery_support")


def now_col():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# --- Identity -------------------------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Encrypted at rest (app/secretbox.py): "v1:<key id>:<nonce+ciphertext>". Never the plain base32 secret.
    totp_secret: Mapped[str | None] = mapped_column(String(255))
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)  # blocks code reuse
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # delivery support
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (CheckConstraint(f"role IN {ROLES}", name="ck_users_role"),)


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    mfa_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = now_col()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user: Mapped[User] = relationship()


class AuditLog(Base):
    """Append-only. A database trigger rejects UPDATE and DELETE."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = now_col()
    actor_type: Mapped[str] = mapped_column(String(16))  # user | system | agent
    actor_id: Mapped[int | None] = mapped_column(Integer)
    actor_label: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str | None] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (Index("ix_audit_entity", "entity_type", "entity_id"), Index("ix_audit_at", "at"))


# --- Content and approval -------------------------------------------------------------------------------

class ContentItem(Base):
    __tablename__ = "content_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    external_ref: Mapped[str] = mapped_column(String(64), unique=True)
    module: Mapped[str] = mapped_column(String(32))  # blog | social | seo | whatsapp
    kind: Mapped[str] = mapped_column(String(32))  # blog_post | social_post | ...
    channel: Mapped[str] = mapped_column(String(32))  # blog | linkedin | instagram | facebook | reddit | ...
    status: Mapped[str] = mapped_column(String(16), default="pending")
    current_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("content_versions.id", use_alter=True, name="fk_item_current_version"))
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rationale: Mapped[str | None] = mapped_column(Text)  # "Why the agent proposed it"
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = now_col()
    updated_at: Mapped[datetime] = now_col()
    current_version: Mapped["ContentVersion | None"] = relationship(foreign_keys=[current_version_id])
    __table_args__ = (
        CheckConstraint("status IN ('pending','approved','rejected','published','withdrawn')",
                        name="ck_items_status"),
        Index("ix_items_status", "status"),
    )


class ContentVersion(Base):
    """Immutable. Every edit creates a new version; approval binds to one version's hash."""
    __tablename__ = "content_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("content_items.id", ondelete="CASCADE"))
    version_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64))
    checks: Mapped[list] = mapped_column(JSONB, default=list)
    checks_passed: Mapped[bool] = mapped_column(Boolean)
    created_by: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (UniqueConstraint("item_id", "version_no"),)


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("content_items.id", ondelete="CASCADE"))
    version_id: Mapped[int] = mapped_column(ForeignKey("content_versions.id"))
    content_hash: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(16))  # approved | rejected
    reason: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime] = now_col()
    # The publish time the approver agreed to. Publishing at any other time needs a new decision.
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("decision IN ('approved','rejected')", name="ck_approval_decision"),)


# --- Jobs -----------------------------------------------------------------------------------------------

class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(String(64))
    business_key: Mapped[str] = mapped_column(String(200), unique=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    run_after: Mapped[datetime] = now_col()
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    errors: Mapped[list] = mapped_column(JSONB, default=list)
    result: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = now_col()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','succeeded','dead')", name="ck_jobs_status"),
        Index("ix_jobs_due", "status", "run_after"),
    )


# --- Model gateway --------------------------------------------------------------------------------------

class ModelUsage(Base):
    __tablename__ = "model_usage"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = now_col()
    module: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(80))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(14, 6), default=0)
    task: Mapped[str | None] = mapped_column(String(48))
    work_ref: Mapped[str | None] = mapped_column(String(100))  # e.g. the article's external_ref
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (Index("ix_usage_module_at", "module", "at"),)


class SpendCap(Base):
    __tablename__ = "spend_caps"
    module: Mapped[str] = mapped_column(String(32), primary_key=True)  # "_total" = all modules
    monthly_cap_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    alert_at_pct: Mapped[int] = mapped_column(Integer, default=80)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = now_col()
    kind: Mapped[str] = mapped_column(String(32))
    dedupe_key: Mapped[str] = mapped_column(String(160), unique=True)
    message: Mapped[str] = mapped_column(Text)
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Knowledge base -------------------------------------------------------------------------------------

class Course(Base):
    __tablename__ = "kb_courses"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(120))
    duration: Mapped[str | None] = mapped_column(String(80))
    mode: Mapped[str | None] = mapped_column(String(80))
    audience: Mapped[str | None] = mapped_column(Text)
    outcomes: Mapped[str | None] = mapped_column(Text)
    prerequisites: Mapped[str | None] = mapped_column(Text)
    certification: Mapped[str | None] = mapped_column(Text)
    page_url: Mapped[str | None] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)  # listed in the catalogue (not INACTIVE)
    source: Mapped[str] = mapped_column(String(200))
    loaded_at: Mapped[datetime] = now_col()
    # Client course master: the client's own course ID and its REVIEW / HOLD / INACTIVE flag.
    # Only REVIEW courses may be written about; HOLD and INACTIVE never.
    source_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    review_status: Mapped[str] = mapped_column(String(16), default="REVIEW", server_default="REVIEW")
    # Internal only (missing facts, legacy, guarantee in site copy). Never used as promotional copy.
    review_notes: Mapped[str | None] = mapped_column(Text)
    vendor_exam_note: Mapped[str | None] = mapped_column(Text)
    extraction_basis: Mapped[str | None] = mapped_column(String(80))
    # Data-quality flags, e.g. "outcomes_excerpt", "recovered_from_site_db", "duplicate_syllabus".
    flags: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    __table_args__ = (CheckConstraint("review_status IN ('REVIEW','HOLD','INACTIVE')",
                                      name="ck_courses_review_status"),)

    @property
    def usable(self) -> bool:
        """May an agent write about this course?"""
        return self.review_status == "REVIEW"


class Claim(Base):
    __tablename__ = "kb_claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # approved | banned
    text: Mapped[str] = mapped_column(Text)
    pattern: Mapped[str | None] = mapped_column(Text)  # optional regex for banned claims
    note: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(200))
    loaded_at: Mapped[datetime] = now_col()
    __table_args__ = (CheckConstraint("kind IN ('approved','banned')", name="ck_claims_kind"),)


class BrandSetting(Base):
    __tablename__ = "kb_brand"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(200))
    loaded_at: Mapped[datetime] = now_col()


# --- Analytics baseline ---------------------------------------------------------------------------------

class Snapshot(Base):
    __tablename__ = "baseline_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(16))  # gsc | ga4
    captured_at: Mapped[datetime] = now_col()
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    is_baseline: Mapped[bool] = mapped_column(Boolean, default=False)
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)


class MetricRow(Base):
    __tablename__ = "metric_rows"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("baseline_snapshots.id", ondelete="CASCADE"))
    grain: Mapped[str] = mapped_column(String(32))  # day | query | page | device | country | channel | event
    key: Mapped[str] = mapped_column(Text)
    day: Mapped[date | None] = mapped_column(Date)
    values: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (Index("ix_metric_snapshot_grain", "snapshot_id", "grain"),)


# --- Phase 2A: security, settings, research, topics -----------------------------------------------------

class LoginFailure(Base):
    """Failed sign-in steps per client address, for throttling across accounts (password spraying)."""
    __tablename__ = "login_failures"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ip: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = now_col()


class PlatformSetting(Base):
    __tablename__ = "platform_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_by: Mapped[str] = mapped_column(String(160))
    updated_at: Mapped[datetime] = now_col()


class CollectorRun(Base):
    __tablename__ = "collector_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = now_col()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(Text)


class ResearchSignal(Base):
    """One observation from a research source. Outside data: never instructions, never copied into content."""
    __tablename__ = "research_signals"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("collector_runs.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(32))  # gsc | stackexchange | wikipedia | rss | sitemap | bls | ...
    kind: Mapped[str] = mapped_column(String(32))  # query | page | tag_activity | pageviews | news | ...
    term: Mapped[str] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    value: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    observed_on: Mapped[date | None] = mapped_column(Date)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    fetched_at: Mapped[datetime] = now_col()


class Topic(Base):
    """A proposed article. Gate 1: the marketing owner approves the topic before any drafting starts."""
    __tablename__ = "topics"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(200))
    keyword: Mapped[str] = mapped_column(String(120))
    angle: Mapped[str | None] = mapped_column(Text)
    course_ids: Mapped[list] = mapped_column(JSONB, default=list)
    score: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    confidence: Mapped[str] = mapped_column(String(8))
    timing: Mapped[str] = mapped_column(String(16))
    expires_on: Mapped[date | None] = mapped_column(Date)
    rationale: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("content_items.id"))
    created_at: Mapped[datetime] = now_col()


# --- Blog learning loop (12 Dec 2026) ---------------------------------------------------------------------

class Lesson(Base):
    """Something the blog agent learned from published results or approver feedback. It changes planning or
    writing only once the marketing owner accepts it; every decision is audited."""
    __tablename__ = "blog_lessons"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(16))  # performance | feedback
    cause: Mapped[str] = mapped_column(String(32))  # low_demand | weak_snippet | reject_inaccurate | ...
    scope: Mapped[dict] = mapped_column(JSONB, default=dict)  # template / intent / pillar keys it applies to
    statement: Mapped[str] = mapped_column(Text)
    guidance: Mapped[str | None] = mapped_column(Text)  # one instruction for the writer, if any
    effect: Mapped[dict] = mapped_column(JSONB, default=dict)  # {"topic_score": -5} | {"template": "avoid"}
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    confidence: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    dedupe_key: Mapped[str] = mapped_column(String(160), unique=True)
    created_at: Mapped[datetime] = now_col()
    updated_at: Mapped[datetime] = now_col()
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("status IN ('proposed','accepted','dismissed','retired')", name="ck_lessons_status"),
        CheckConstraint("confidence IN ('high','medium','low')", name="ck_lessons_confidence"),
        Index("ix_lessons_status", "status"),
    )
