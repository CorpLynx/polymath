"""model usage details: stage, critic round, attempt, reply size, batch flag and repair problem kinds

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-27
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("model_usage", sa.Column("stage", sa.String(40), nullable=False, server_default=""))
    op.add_column("model_usage", sa.Column("round", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("model_usage", sa.Column("attempt", sa.String(20), nullable=False, server_default="first"))
    op.add_column("model_usage", sa.Column("reply_chars", sa.Integer(), nullable=True))
    op.add_column("model_usage", sa.Column("batch", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("model_usage", sa.Column("problem_categories", JSON, nullable=True))
    op.create_index("ix_model_usage_job_id", "model_usage", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_model_usage_job_id", table_name="model_usage")
    for column in ("problem_categories", "batch", "reply_chars", "attempt", "round", "stage"):
        op.drop_column("model_usage", column)
