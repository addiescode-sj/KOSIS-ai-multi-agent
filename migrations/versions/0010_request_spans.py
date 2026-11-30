"""request_spans: the spans of each turn (T3-72)

One row per span of a turn: the step tree with timing, status and the allowed keys of each tool's arguments and result,
plus the masked reasoning text, so a failed question can be traced to its step with SQL (plans/T3-72.md option B).

Revision ID: 0010_request_spans
Revises: 0009_request_logs_retry_of
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010_request_spans"
down_revision = "0009_request_logs_retry_of"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "request_spans",
        sa.Column("request_id", sa.String(32), sa.ForeignKey("request_logs.request_id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("seq", sa.SmallInteger, primary_key=True),
        sa.Column("parent_seq", sa.SmallInteger, nullable=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("start_ms", sa.Integer, nullable=True),
        sa.Column("duration_ms", sa.Integer, nullable=True),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("error_type", sa.String(64), nullable=True),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column("input_tokens", sa.Integer, nullable=True),
        sa.Column("output_tokens", sa.Integer, nullable=True),
        sa.Column("detail", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True),
        sa.Column("text", sa.Text, nullable=True),
        sa.Column("text_len", sa.Integer, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('turn', 'node', 'tool', 'llm')", name="ck_request_spans_kind"),
        sa.CheckConstraint("status IN ('ok', 'refused', 'error')", name="ck_request_spans_status"),
        sa.CheckConstraint("seq >= 0", name="ck_request_spans_seq"),
    )
    op.create_index("ix_request_spans_created_at", "request_spans", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_request_spans_created_at", table_name="request_spans")
    op.drop_table("request_spans")
