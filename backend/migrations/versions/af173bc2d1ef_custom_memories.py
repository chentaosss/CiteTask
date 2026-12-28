"""Allow multiple user-written memories while preserving existing shortcuts."""
from alembic import op
import sqlalchemy as sa

revision = "af173bc2d1ef"
down_revision = "9f4b2c73a8de"
branch_labels = None
depends_on = None

SHORTCUTS = (
    "(preference_key = 'answer_order' AND value IN ('tasks_first', 'conclusion_first')) OR "
    "(preference_key = 'answer_detail' AND value IN ('brief', 'expanded'))"
)


def upgrade():
    op.alter_column("memories", "value", type_=sa.String(200), existing_type=sa.String(32))
    op.drop_constraint("ck_memories_key_value", "memories", type_="check")
    op.create_check_constraint("ck_memories_key_value", "memories", SHORTCUTS +
                               " OR (preference_key = 'custom' AND value ~ '[^[:space:]]')")
    op.drop_constraint("uq_memories_user_key", "memories", type_="unique")
    op.create_index("uq_memories_user_key", "memories", ["user_id", "preference_key"],
                    unique=True, postgresql_where=sa.text("preference_key <> 'custom'"))
    op.create_index("uq_memories_user_custom", "memories", ["user_id", "value"],
                    unique=True, postgresql_where=sa.text("preference_key = 'custom'"))


def downgrade():
    # 旧版无法容纳自定义内容，拒绝静默丢弃。
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM memories WHERE preference_key='custom') THEN
            RAISE EXCEPTION 'Custom memories still exist. Downgrade cancelled.';
        END IF;
    END $$""")
    op.drop_index("uq_memories_user_custom", table_name="memories")
    op.drop_index("uq_memories_user_key", table_name="memories")
    op.create_unique_constraint("uq_memories_user_key", "memories", ["user_id", "preference_key"])
    op.drop_constraint("ck_memories_key_value", "memories", type_="check")
    op.create_check_constraint("ck_memories_key_value", "memories", SHORTCUTS)
    op.alter_column("memories", "value", type_=sa.String(32), existing_type=sa.String(200))
