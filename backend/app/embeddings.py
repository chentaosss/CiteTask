"""片段向量的存取边界。调用方从登录身份取 user_id，负责提交或回滚事务。"""
from sqlalchemy.dialects.postgresql import insert

from . import db
from .models import Chunk, ChunkEmbedding, Document

# 变更拼接规则时递增，避免混用相同模型的不同输入格式。
INPUT_VERSION = 1


def chunk_sources(user_id: int):
    """批量读取和落库前复核共用同一套输入拼接规则。"""
    return (
        db.select(Chunk.id, (Document.title + "\n" + Chunk.content).label("source"))
        .select_from(Chunk)
        .join(Document, Document.id == Chunk.document_id)
        .where(Document.user_id == user_id)
    )


def chunk_input(user_id: int, chunk_id: int) -> str | None:
    """读取生成向量的原句。不存在与无权访问均返回 None。"""
    row = db.session.execute(chunk_sources(user_id).where(Chunk.id == chunk_id)).one_or_none()
    return row.source if row else None


def save_embedding(user_id: int, chunk_id: int, *, source: str, model_name: str,
                   model_digest: str, embedding: list[float]) -> bool:
    """模型计算完成后再调用。若片段已消失、改名或归属不符，丢弃迟到结果。"""
    # 与资料编辑采用相同的锁顺序。等到取得资料锁之后再读取最新输入。
    doc_id = db.session.scalar(
        db.select(Document.id)
        .join(Chunk, Chunk.document_id == Document.id)
        .where(Chunk.id == chunk_id, Document.user_id == user_id)
        .with_for_update(of=Document)
    )
    if doc_id is None or chunk_input(user_id, chunk_id) != source:
        return False

    stmt = insert(ChunkEmbedding).values(
        chunk_id=chunk_id, model_digest=model_digest, input_version=INPUT_VERSION,
        model_name=model_name, embedding=embedding,
    )
    db.session.execute(stmt.on_conflict_do_update(
        index_elements=[ChunkEmbedding.chunk_id, ChunkEmbedding.model_digest,
                        ChunkEmbedding.input_version],
        set_={"embedding": stmt.excluded.embedding, "model_name": stmt.excluded.model_name,
              "generated_at": stmt.excluded.generated_at},
    ))
    return True


def user_embeddings(user_id: int, model_digest: str):
    """返回限定用户和编码版本的查询，调用方可继续按片段筛选。"""
    return (
        db.select(ChunkEmbedding.chunk_id, ChunkEmbedding.embedding)
        .select_from(ChunkEmbedding)
        .join(Chunk, Chunk.id == ChunkEmbedding.chunk_id)
        .join(Document, Document.id == Chunk.document_id)
        .where(Document.user_id == user_id,
               ChunkEmbedding.model_digest == model_digest,
               ChunkEmbedding.input_version == INPUT_VERSION)
    )


def nearest(base, distance, limit, *, exact=False):
    """在已经限定归属和版本的查询内取近邻，保持两种路径的同分顺序一致。"""
    if exact:
        return base.order_by((1.0 - distance).desc(), Chunk.id).limit(limit)
    # 内层必须直接按距离升序才能利用 HNSW，外层再按 ID 截断边界同分项。
    candidates = base.order_by(distance).fetch(limit, with_ties=True).subquery()
    return db.select(candidates).order_by(
        candidates.c.similarity.desc(), candidates.c.chunk_id
    ).limit(limit)
