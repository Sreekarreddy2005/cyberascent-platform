"""Wave 3 final: automated execution of approved SEO changes, PageSpeed results, discoverability reports and the
IndexNow submission history (21 Dec 2026).

seo_changes gains the execution record: how the change is applied (api | manual), the exact signed operation, the
site's change reference, when it was applied and verified, the search baseline for monitoring and any error.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

J = postgresql.JSONB
STATES_OLD = "'released','applied','not_applied','conflict','rolled_back'"
STATES_NEW = "'released','applied','verified','not_applied','conflict','failed','rolled_back'"


def _ts(name, nullable=False, default=True):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now() if default else None,
                     nullable=nullable)


def upgrade() -> None:
    op.add_column("seo_changes", sa.Column("method", sa.String(8), nullable=False, server_default="manual"))
    op.add_column("seo_changes", sa.Column("op", J, nullable=True))
    op.add_column("seo_changes", sa.Column("site_ref", sa.String(100), nullable=True))
    op.add_column("seo_changes", _ts("applied_at", nullable=True, default=False))
    op.add_column("seo_changes", _ts("verified_at", nullable=True, default=False))
    op.add_column("seo_changes", sa.Column("baseline", J, nullable=True))
    op.add_column("seo_changes", sa.Column("outcome", J, nullable=True))
    op.add_column("seo_changes", sa.Column("error", sa.Text, nullable=True))
    op.drop_constraint("ck_seo_changes_state", "seo_changes", type_="check")
    op.create_check_constraint("ck_seo_changes_state", "seo_changes", f"state IN ({STATES_NEW})")
    op.create_check_constraint("ck_seo_changes_method", "seo_changes", "method IN ('api','manual')")
    op.create_unique_constraint("uq_seo_changes_site_ref", "seo_changes", ["site_ref"])

    op.create_table(
        "indexnow_submissions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),  # what changed; same URL + same change = once
        sa.Column("reason", sa.String(64), nullable=False),  # seo_change | blog_publish | manual
        sa.Column("source_id", sa.Integer, nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="queued"),
        sa.Column("simulated", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("response_code", sa.Integer, nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        _ts("created_at"),
        _ts("sent_at", nullable=True, default=False),
        _ts("next_try_at", nullable=True, default=False),
        sa.UniqueConstraint("url", "fingerprint", name="uq_indexnow_url_fingerprint"),
        sa.CheckConstraint("status IN ('queued','sent','simulated','failed','skipped')", name="ck_indexnow_status"),
    )
    op.create_index("ix_indexnow_status", "indexnow_submissions", ["status"])

    op.create_table(
        "pagespeed_results",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("strategy", sa.String(8), nullable=False),  # mobile | desktop
        _ts("fetched_at"),
        sa.Column("ok", sa.Boolean, nullable=False),
        sa.Column("score", sa.Integer, nullable=True),  # Lighthouse performance 0-100 (lab)
        sa.Column("lab", J, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("field", J, nullable=False, server_default=sa.text("'{}'::jsonb")),  # CrUX; {} when none
        sa.Column("field_scope", sa.String(8), nullable=True),  # url | origin | None
        sa.Column("opportunities", J, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("lighthouse", sa.String(16), nullable=True),
        sa.Column("error", sa.Text, nullable=True),
        sa.CheckConstraint("strategy IN ('mobile','desktop')", name="ck_pagespeed_strategy"),
    )
    op.create_index("ix_pagespeed_url_strategy", "pagespeed_results", ["url", "strategy", "fetched_at"])

    op.create_table(
        "seo_reports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),  # discovery | bing_site
        _ts("created_at"),
        sa.Column("data", J, nullable=False),
    )
    op.create_index("ix_seo_reports_kind", "seo_reports", ["kind", "created_at"])


def downgrade() -> None:
    op.drop_table("seo_reports")
    op.drop_table("pagespeed_results")
    op.drop_table("indexnow_submissions")
    op.drop_constraint("uq_seo_changes_site_ref", "seo_changes", type_="unique")
    op.drop_constraint("ck_seo_changes_method", "seo_changes", type_="check")
    op.drop_constraint("ck_seo_changes_state", "seo_changes", type_="check")
    op.execute("UPDATE seo_changes SET state = 'applied' WHERE state = 'verified'")
    op.execute("UPDATE seo_changes SET state = 'conflict' WHERE state = 'failed'")
    op.create_check_constraint("ck_seo_changes_state", "seo_changes", f"state IN ({STATES_OLD})")
    for c in ("error", "outcome", "baseline", "verified_at", "applied_at", "site_ref", "op", "method"):
        op.drop_column("seo_changes", c)
