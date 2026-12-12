"""Phase 2A: research, topics (Gate 1), USD metering with per-article ceilings, encrypted TOTP secrets,
login throttling, approved publish time, platform settings, least-privilege application role.

Revision ID: 0003
Revises: 0002

Money: hosted model providers bill in USD and the approved ceilings are in USD ($5 a month for the blog
module, $0.50 per article), so metering moves from INR to USD. On 8 Dec 2026 no cap was set and every recorded
cost was 0 (local models only), so the rename changes no value.

Application role: the web portal and the worker connect as `ca_app`, which can read and write rows but cannot
change the schema, truncate tables, or update or delete audit and approval records. Migrations keep using the
owner role. The role's password comes from CA_APP_DB_PASSWORD when the migration runs; without it the role is
created without login (and nothing can connect as it until an admin sets one).
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

APP_ROLE = "ca_app"
APPEND_ONLY = ("audit_log", "approvals")


def _grant_app_role():
    conn = op.get_bind()
    pw = os.environ.get("CA_APP_DB_PASSWORD", "")
    exists = conn.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    if not exists:
        op.execute(f"CREATE ROLE {APP_ROLE} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT")
    if pw:
        # Quoted with the server's own function so the password cannot break out of the statement.
        quoted = conn.execute(sa.text("SELECT quote_literal(:p)"), {"p": pw}).scalar()
        op.execute(f"ALTER ROLE {APP_ROLE} LOGIN PASSWORD {quoted}")
    db = conn.execute(sa.text("SELECT current_database()")).scalar()
    op.execute(f'GRANT CONNECT ON DATABASE "{db}" TO {APP_ROLE}')
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
    for t in APPEND_ONLY:
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {t} FROM {APP_ROLE}")
    op.execute(f"REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {APP_ROLE}")
    # Tables added by later migrations get the same row-level access automatically.
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}")


def upgrade():
    # --- identity ------------------------------------------------------------------------------------
    op.alter_column("users", "totp_secret", type_=sa.String(255), existing_nullable=True)
    op.create_table(
        "login_failures",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("ip", sa.String(64), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_login_failures_ip_at", "login_failures", ["ip", "at"])

    # --- metering in USD, per task and per article -------------------------------------------------------
    op.alter_column("model_usage", "cost_inr", new_column_name="cost_usd")
    # Six decimals: a short call to a cheap hosted model costs fractions of a cent (4 places rounded it to 0).
    op.alter_column("model_usage", "cost_usd", type_=sa.Numeric(14, 6), existing_nullable=False)
    op.alter_column("spend_caps", "monthly_cap_inr", new_column_name="monthly_cap_usd")
    op.add_column("model_usage", sa.Column("task", sa.String(48), nullable=True))
    op.add_column("model_usage", sa.Column("work_ref", sa.String(100), nullable=True))
    op.create_index("ix_usage_work_ref", "model_usage", ["work_ref"])
    op.alter_column("metric_rows", "grain", type_=sa.String(32), existing_nullable=False)

    # --- approval binds the publish time as well as the content ----------------------------------------
    op.add_column("approvals", sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True))

    # --- settings ---------------------------------------------------------------------------------------
    op.create_table(
        "platform_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("updated_by", sa.String(160), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # --- research --------------------------------------------------------------------------------------
    op.create_table(
        "collector_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(16), nullable=False),  # ok | partial | failed | not_configured
        sa.Column("rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("note", sa.Text()),
        sa.CheckConstraint("status IN ('running','ok','partial','failed','not_configured')", name="ck_runs_status"),
    )
    op.create_table(
        "research_signals",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("collector_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("term", sa.String(200), nullable=False),
        sa.Column("title", sa.Text()),
        sa.Column("url", sa.Text()),
        sa.Column("value", sa.Numeric(16, 4)),
        sa.Column("observed_on", sa.Date()),
        sa.Column("data", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_signals_source_kind", "research_signals", ["source", "kind", "fetched_at"])
    op.create_index("ix_signals_term", "research_signals", ["term"])

    # --- topics: Gate 1 ----------------------------------------------------------------------------------
    op.create_table(
        "topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("batch", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("keyword", sa.String(120), nullable=False),
        sa.Column("angle", sa.Text()),
        sa.Column("course_ids", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("score", sa.Numeric(6, 2), nullable=False),
        sa.Column("confidence", sa.String(8), nullable=False),
        sa.Column("timing", sa.String(16), nullable=False),  # evergreen | timely
        sa.Column("expires_on", sa.Date()),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("reason", sa.Text()),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("content_items.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('proposed','approved','rejected','drafting','drafted','failed','expired')",
                           name="ck_topics_status"),
        sa.CheckConstraint("confidence IN ('high','medium','low')", name="ck_topics_confidence"),
        sa.CheckConstraint("timing IN ('evergreen','timely')", name="ck_topics_timing"),
        sa.UniqueConstraint("batch", "keyword", name="uq_topics_batch_keyword"),
    )
    op.create_index("ix_topics_status", "topics", ["status"])

    _grant_app_role()


def downgrade():
    op.drop_index("ix_topics_status", table_name="topics")
    op.drop_table("topics")
    op.drop_index("ix_signals_term", table_name="research_signals")
    op.drop_index("ix_signals_source_kind", table_name="research_signals")
    op.drop_table("research_signals")
    op.drop_table("collector_runs")
    op.drop_table("platform_settings")
    op.drop_column("approvals", "scheduled_for")
    op.alter_column("metric_rows", "grain", type_=sa.String(24), existing_nullable=False)
    op.drop_index("ix_usage_work_ref", table_name="model_usage")
    op.drop_column("model_usage", "work_ref")
    op.drop_column("model_usage", "task")
    op.alter_column("spend_caps", "monthly_cap_usd", new_column_name="monthly_cap_inr")
    op.alter_column("model_usage", "cost_usd", type_=sa.Numeric(12, 4), existing_nullable=False)
    op.alter_column("model_usage", "cost_usd", new_column_name="cost_inr")
    op.drop_index("ix_login_failures_ip_at", table_name="login_failures")
    op.drop_table("login_failures")
    op.alter_column("users", "totp_secret", type_=sa.String(64), existing_nullable=True)
    # The ca_app role is left in place (roles are cluster-wide and may serve other databases' tests);
    # its grants on dropped tables go with them.
