"""Store versioned 1024-dimensional chunk embeddings.

Revision ID: 5cd7b4f271aa
Revises: 316d1e9766b5
"""
from alembic import op
from pgvector.sqlalchemy import VECTOR
import sqlalchemy as sa

revision = "5cd7b4f271aa"
down_revision = "316d1e9766b5"
branch_labels = None
depends_on = None


def upgrade():
    # 由管理员事先启用 vector，普通应用账号无需安装扩展的权限。
    op.create_table(
        "chunk_embeddings",
        sa.Column("chunk_id", sa.Integer(), nullable=False),
        sa.Column("model_digest", sa.String(64), nullable=False),
        sa.Column("input_version", sa.Integer(), nullable=False),
        sa.Column("model_name", sa.String(200), nullable=False),
        sa.Column("embedding", VECTOR(1024), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("statement_timestamp()")),
        sa.PrimaryKeyConstraint("chunk_id", "model_digest", "input_version"),
        sa.ForeignKeyConstraint(["chunk_id"], ["chunks.id"], ondelete="CASCADE"),
        sa.CheckConstraint("length(trim(model_name)) > 0", name="ck_embedding_model_name"),
        sa.CheckConstraint("model_digest ~ '^[0-9a-f]{64}$'", name="ck_embedding_digest"),
        sa.CheckConstraint("input_version > 0", name="ck_embedding_version"),
        sa.CheckConstraint("abs(vector_norm(embedding) - 1) <= 0.0001", name="ck_embedding_unit"),
    )
    op.create_index(
        "ix_chunk_embeddings_cosine", "chunk_embeddings", ["embedding"],
        postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade():
    op.drop_table("chunk_embeddings")
