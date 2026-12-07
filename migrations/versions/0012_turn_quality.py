"""turn_quality: offline multi-turn quality signals per turn and detector (T3-111)

One row per turn and source (rule | llm): the earlier turn repeated or re-asked, a negative reaction, leaving after a
refusal, and the conversation's label. Codes and turn ids only, no text (plans/T3-111.md).

Revision ID: 0012_turn_quality
Revises: 0011_request_logs_answer
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from alembic import op

revision = "0012_turn_quality"
down_revision = "0011_request_logs_answer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "turn_quality",
        sa.Column("request_id", sa.String(32), sa.ForeignKey("request_logs.request_id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("source", sa.String(8), primary_key=True),
        sa.Column("repeat_of", sa.String(32), nullable=True),
        sa.Column("rephrase_of", sa.String(32), nullable=True),
        sa.Column("negative_reaction", sa.Boolean, nullable=True),
        sa.Column("abandon_after_refusal", sa.Boolean, nullable=True),
        sa.Column("session_label", sa.String(8), nullable=False),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("source IN ('rule', 'llm')", name="ck_turn_quality_source"),
        sa.CheckConstraint("session_label IN ('ok', 'suspect', 'bad')", name="ck_turn_quality_session_label"),
    )


def downgrade() -> None:
    op.drop_table("turn_quality")
