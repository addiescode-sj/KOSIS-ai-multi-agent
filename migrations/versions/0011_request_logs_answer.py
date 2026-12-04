"""request_logs: what the turn answered (T3-99)

Two columns on request_logs: answer_text, the masked answer the user saw (NULL after the 90-day retention), and
answer_detail, the allowed keys of the answer (table, facts, chart shape, review checks). Harness and team traffic keep
both NULL, as the question (plans/T3-99.md option B).

Revision ID: 0011_request_logs_answer
Revises: 0010_request_spans
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011_request_logs_answer"
down_revision = "0010_request_spans"
branch_labels = None
depends_on = None

OLD_CHECK = "NOT is_internal OR question IS NULL"
NEW_CHECK = "NOT is_internal OR (question IS NULL AND answer_text IS NULL AND answer_detail IS NULL)"


def upgrade() -> None:
    op.add_column("request_logs", sa.Column("answer_text", sa.Text, nullable=True))
    op.add_column("request_logs", sa.Column("answer_detail", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
                                            nullable=True))
    op.drop_constraint("ck_request_logs_internal_no_text", "request_logs", type_="check")
    op.create_check_constraint("ck_request_logs_internal_no_text", "request_logs", NEW_CHECK)


def downgrade() -> None:
    op.drop_constraint("ck_request_logs_internal_no_text", "request_logs", type_="check")
    op.create_check_constraint("ck_request_logs_internal_no_text", "request_logs", OLD_CHECK)
    op.drop_column("request_logs", "answer_detail")
    op.drop_column("request_logs", "answer_text")
