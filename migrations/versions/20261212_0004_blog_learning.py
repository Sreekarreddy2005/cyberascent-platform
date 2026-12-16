"""Blog learning loop: lessons from published results and approver feedback (12 Dec 2026).

A lesson changes topic scores, template choice or the writer's instructions only once the marketing owner accepts
it. Results, reviews and revisions reuse existing tables (metric_rows, content_items with kind blog_revision).

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "blog_lessons",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("cause", sa.String(32), nullable=False),
        sa.Column("scope", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("guidance", sa.Text(), nullable=True),
        sa.Column("effect", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("confidence", sa.String(8), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("dedupe_key", sa.String(160), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.CheckConstraint("status IN ('proposed','accepted','dismissed','retired')", name="ck_lessons_status"),
        sa.CheckConstraint("confidence IN ('high','medium','low')", name="ck_lessons_confidence"),
    )
    op.create_index("ix_lessons_status", "blog_lessons", ["status"])


def downgrade():
    op.drop_index("ix_lessons_status", table_name="blog_lessons")
    op.drop_table("blog_lessons")
