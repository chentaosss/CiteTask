from datetime import date,datetime

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint,
    false, func, text, true,
)
from sqlalchemy.orm import Mapped, mapped_column

from . import db

class User(db.Model):
    __tablename__ = "users"

    id:Mapped[int] = mapped_column(primary_key=True)
    username:Mapped[str] = mapped_column(String(64),unique=True)
    password_hash:Mapped[str] = mapped_column(Text)
    created_at:Mapped[datetime] = mapped_column(
        DateTime(timezone=True),server_default=func.now()
    )


class Memory(db.Model):
    """用户确认的一项回答偏好，停用时仍保留该键。"""
    __tablename__ = "memories"
    __table_args__ = (
        Index("uq_memories_user_key", "user_id", "preference_key", unique=True,
              postgresql_where=text("preference_key <> 'custom'")),
        Index("uq_memories_user_custom", "user_id", "value", unique=True,
              postgresql_where=text("preference_key = 'custom'")),
        CheckConstraint(
            "(preference_key = 'answer_order' AND value IN ('tasks_first', 'conclusion_first')) OR "
            "(preference_key = 'answer_detail' AND value IN ('brief', 'expanded')) OR "
            "(preference_key = 'custom' AND value ~ '[^[:space:]]')",
            name="ck_memories_key_value",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    preference_key: Mapped[str] = mapped_column(String(32))
    value: Mapped[str] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.statement_timestamp(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.statement_timestamp(),
        onupdate=func.statement_timestamp(),
    )


class Task(db.Model):
    __tablename__ = "tasks"

    id:Mapped[int] = mapped_column(primary_key=True)
    user_id:Mapped[int] = mapped_column(ForeignKey("users.id"),index=True)
    title:Mapped[str] = mapped_column(String(200))
    completed:Mapped[bool] = mapped_column(server_default=false())
    due_date:Mapped[date | None] = mapped_column(Date)

class Document(db.Model):
    __tablename__ = "documents"

    id:Mapped[int] = mapped_column(primary_key=True)
    user_id:Mapped[int] =mapped_column(ForeignKey("users.id"),index=True)
    title:Mapped[str] = mapped_column(String(200))
    body:Mapped[str] = mapped_column(Text)
    updated_at:Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

class Chunk(db.Model):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_id","position",name="uq_chunks_document_position"),
        CheckConstraint("position >= 1",name="ck_chunks_position_positive"),
    )

    id:Mapped[int] = mapped_column(primary_key=True)
    document_id:Mapped[int] = mapped_column(
        ForeignKey("documents.id",ondelete="CASCADE"),
    )
    position:Mapped[int] = mapped_column()
    content:Mapped[str] = mapped_column(Text)


class ChunkEmbedding(db.Model):
    """同一片段可保留不同模型或输入格式的向量，每个版本只保存一份。"""
    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        CheckConstraint("length(trim(model_name)) > 0", name="ck_embedding_model_name"),
        CheckConstraint("model_digest ~ '^[0-9a-f]{64}$'", name="ck_embedding_digest"),
        CheckConstraint("input_version > 0", name="ck_embedding_version"),
        CheckConstraint("abs(vector_norm(embedding) - 1) <= 0.0001", name="ck_embedding_unit"),
        Index("ix_chunk_embeddings_cosine", "embedding",
              postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"}),
    )

    chunk_id: Mapped[int] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True,
    )
    model_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    input_version: Mapped[int] = mapped_column(primary_key=True)
    model_name: Mapped[str] = mapped_column(String(200))
    embedding: Mapped[list[float]] = mapped_column(VECTOR(1024))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.statement_timestamp(),
    )


#任务与原文片段的关联模型
class TaskSource(db.Model):
    __tablename__ = "task_sources"

    #数据库约束
    __table_args__ = (
        #同一任务不能重复关联同一个有效片段
        UniqueConstraint(
            "task_id","chunk_id",name="uq_task_sources_task_chunk"
        ),

        #原文段落序号必须从1开始
        CheckConstraint(
            "chunk_position >= 1",name="ck_task_sources_position_positive",
        ),

        #资料标题快照不能为空
        CheckConstraint(
            "length(trim(document_title)) > 0",name="ck_task_sources_title_not_blank",
        ),
    )

    #来源关联记录ID
    id:Mapped[int] = mapped_column(primary_key=True)

    #所属任务ID
    #删除任务时，同时删除该任务的全部来源记录
    task_id:Mapped[int] = mapped_column(
        ForeignKey("tasks.id",ondelete="CASCADE"),
        nullable=False,
    )
    
    #原文片段ID
    #原文片段删除后，保留来源记录及快照
    chunk_id:Mapped[int | None] = mapped_column(
        ForeignKey("chunks.id",ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    #关联时的资料标题快照
    document_title:Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    #关联时的段落序号快照
    chunk_position:Mapped[int] = mapped_column(
        nullable=False,
    )
