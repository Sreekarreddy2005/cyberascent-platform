"""course review status, client source id, data-quality flags

Revision ID: 0002
Revises: 0001

Also adds the foreign key content_items.current_version_id -> content_versions.id, which 0001 declared
with use_alter=True inside create_table: Alembic skips such constraints, so it was never created.

The client's course master (5 Dec 2026) marks every course REVIEW (may be written about, approval
required), HOLD (never written about) or INACTIVE (excluded). `active` keeps its meaning of "listed in the
catalogue"; `review_status` decides what agents may use.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_foreign_key("fk_item_current_version", "content_items", "content_versions",
                          ["current_version_id"], ["id"])
    op.add_column("kb_courses", sa.Column("source_id", sa.Integer(), nullable=True))
    op.add_column("kb_courses", sa.Column("review_status", sa.String(length=16), nullable=False,
                                          server_default="REVIEW"))
    op.add_column("kb_courses", sa.Column("review_notes", sa.Text(), nullable=True))
    op.add_column("kb_courses", sa.Column("vendor_exam_note", sa.Text(), nullable=True))
    op.add_column("kb_courses", sa.Column("extraction_basis", sa.String(length=80), nullable=True))
    op.add_column("kb_courses", sa.Column("flags", postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                                          server_default=sa.text("'[]'::jsonb")))
    op.create_unique_constraint("uq_kb_courses_source_id", "kb_courses", ["source_id"])
    op.create_check_constraint("ck_courses_review_status", "kb_courses",
                               "review_status IN ('REVIEW','HOLD','INACTIVE')")


def downgrade():
    op.drop_constraint("ck_courses_review_status", "kb_courses", type_="check")
    op.drop_constraint("uq_kb_courses_source_id", "kb_courses", type_="unique")
    for col in ("flags", "extraction_basis", "vendor_exam_note", "review_notes", "review_status", "source_id"):
        op.drop_column("kb_courses", col)
    op.drop_constraint("fk_item_current_version", "content_items", type_="foreignkey")
