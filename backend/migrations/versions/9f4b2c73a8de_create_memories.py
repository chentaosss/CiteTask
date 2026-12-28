"""Store user-confirmed answer preferences.

Revision ID: 9f4b2c73a8de
Revises: 5cd7b4f271aa
"""
from alembic import op
import sqlalchemy as sa

revision = "9f4b2c73a8de"
down_revision = "5cd7b4f271aa"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "memories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("preference_key", sa.String(32), nullable=False),
        sa.Column("value", sa.String(32), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("statement_timestamp()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("statement_timestamp()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "preference_key", name="uq_memories_user_key"),
        sa.CheckConstraint(
            "(preference_key = 'answer_order' AND value IN ('tasks_first', 'conclusion_first')) OR "
            "(preference_key = 'answer_detail' AND value IN ('brief', 'expanded'))",
            name="ck_memories_key_value",
        ),
    )


def downgrade():
    op.drop_table("memories")
