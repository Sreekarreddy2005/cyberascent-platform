"""Wave 3: SEO and growth agent — crawls, findings, recommendations, ticket changes, AI-visibility panel (20 Dec 2026).

Tickets themselves are content items (module seo, kind seo_ticket), so approval binding, compliance checks and the
audit trail are the existing ones. Search data reuses baseline_snapshots / metric_rows (source "seo").

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

J = postgresql.JSONB


def _ts(name, nullable=False, default=True):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now() if default else None,
                     nullable=nullable)


def upgrade():
    op.create_table(
        "seo_crawls",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("site", sa.String(200), nullable=False),
        _ts("started_at"),
        _ts("finished_at", nullable=True, default=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="running"),
        sa.Column("pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("requests", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note", sa.Text()),
        sa.Column("summary", J(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "seo_pages",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("crawl_id", sa.Integer(), sa.ForeignKey("seo_crawls.id", ondelete="CASCADE"), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("final_url", sa.Text()),
        sa.Column("redirects", J(), nullable=False, server_default="[]"),
        sa.Column("ttfb_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content_type", sa.String(80)),
        sa.Column("x_robots", sa.String(200)),
        sa.Column("title", sa.Text()),
        sa.Column("meta_description", sa.Text()),
        sa.Column("canonical", sa.Text()),
        sa.Column("robots_meta", sa.String(200)),
        sa.Column("h1", J(), nullable=False, server_default="[]"),
        sa.Column("h2_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("jsonld", J(), nullable=False, server_default="[]"),
        sa.Column("links", J(), nullable=False, server_default="[]"),
        sa.Column("external_links", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("images", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("images_no_alt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("words", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("text_hash", sa.String(64)),
        sa.Column("in_sitemap", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("depth", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fingerprint", J(), nullable=False, server_default="{}"),
        sa.Column("error", sa.Text()),
        _ts("fetched_at"),
        sa.UniqueConstraint("crawl_id", "url"),
    )
    op.create_index("ix_seo_pages_crawl", "seo_pages", ["crawl_id"])
    op.create_table(
        "seo_findings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("check", sa.String(48), nullable=False),
        sa.Column("severity", sa.String(8), nullable=False),
        sa.Column("url", sa.Text()),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("evidence", J(), nullable=False, server_default="{}"),
        sa.Column("fingerprint", sa.String(64), nullable=False, unique=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("first_crawl_id", sa.Integer()),
        sa.Column("last_crawl_id", sa.Integer()),
        _ts("first_seen"),
        _ts("last_seen"),
        _ts("resolved_at", nullable=True, default=False),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("content_items.id")),
        sa.CheckConstraint("severity IN ('critical','high','medium','low')", name="ck_seo_findings_severity"),
        sa.CheckConstraint("status IN ('open','ticketed','resolved','ignored')", name="ck_seo_findings_status"),
    )
    op.create_index("ix_seo_findings_status", "seo_findings", ["status"])
    op.create_table(
        "seo_recommendations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("family", sa.String(64)),
        sa.Column("target_url", sa.Text()),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("issue", sa.Text(), nullable=False),
        sa.Column("evidence", J(), nullable=False, server_default="{}"),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("benefit", sa.Text(), nullable=False),
        sa.Column("effort", sa.String(8), nullable=False),
        sa.Column("risk", sa.String(8), nullable=False),
        sa.Column("dependencies", sa.Text(), nullable=False, server_default=""),
        sa.Column("measurement", sa.Text(), nullable=False),
        sa.Column("approval", sa.Text(), nullable=False),
        sa.Column("rollback", sa.Text(), nullable=False),
        sa.Column("score", sa.Numeric(6, 2), nullable=False),
        sa.Column("components", J(), nullable=False, server_default="{}"),
        sa.Column("bucket", sa.String(24), nullable=False),
        sa.Column("proposal", J(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("dedupe_key", sa.String(200), nullable=False, unique=True),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("content_items.id")),
        sa.Column("topic_id", sa.Integer(), sa.ForeignKey("topics.id")),
        _ts("created_at"),
        _ts("updated_at"),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.CheckConstraint("status IN ('proposed','ticketed','sent_to_topics','dismissed','done')",
                           name="ck_seo_recs_status"),
    )
    op.create_index("ix_seo_recs_status_score", "seo_recommendations", ["status", "score"])
    op.create_table(
        "seo_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.Integer(), sa.ForeignKey("content_versions.id"), nullable=False),
        sa.Column("target_url", sa.Text(), nullable=False),
        sa.Column("field", sa.String(32), nullable=False),
        sa.Column("before", sa.Text()),
        sa.Column("after", sa.Text(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default="released"),
        sa.Column("live_value", sa.Text()),
        _ts("checked_at", nullable=True, default=False),
        _ts("released_at"),
        sa.CheckConstraint("state IN ('released','applied','not_applied','conflict','rolled_back')",
                           name="ck_seo_changes_state"),
        sa.UniqueConstraint("version_id", "target_url", "field"),
    )
    op.create_table(
        "geo_questions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False, unique=True),
        sa.Column("family", sa.String(64), nullable=False),
        sa.Column("intent", sa.String(24), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts("created_at"),
    )
    op.create_table(
        "geo_runs",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("panel", sa.String(32), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("geo_questions.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(80)),
        sa.Column("repetition", sa.Integer(), nullable=False, server_default="1"),
        _ts("asked_at"),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("mentioned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("recommended", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cited", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("our_urls", J(), nullable=False, server_default="[]"),
        sa.Column("competitors", J(), nullable=False, server_default="[]"),
        sa.Column("sources", J(), nullable=False, server_default="[]"),
        sa.Column("recorded_by", sa.String(160), nullable=False),
        sa.UniqueConstraint("panel", "question_id", "provider", "repetition"),
    )


def downgrade():
    op.drop_table("geo_runs")
    op.drop_table("geo_questions")
    op.drop_table("seo_changes")
    op.drop_index("ix_seo_recs_status_score", table_name="seo_recommendations")
    op.drop_table("seo_recommendations")
    op.drop_index("ix_seo_findings_status", table_name="seo_findings")
    op.drop_table("seo_findings")
    op.drop_index("ix_seo_pages_crawl", table_name="seo_pages")
    op.drop_table("seo_pages")
    op.drop_table("seo_crawls")
