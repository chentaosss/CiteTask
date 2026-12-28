"""资料提交后后台补算。数据库中的缺失记录也是进程重启后补算的依据。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from flask import current_app
from sqlalchemy import func

from . import db, embeddings, ollama
from .models import Chunk, ChunkEmbedding

BATCH_SIZE = 8


@dataclass
class Progress:
    saved: int = 0
    stale: int = 0
    rejected: int = 0


def _missing(user_id, digest, document_id):
    present = db.select(ChunkEmbedding.chunk_id).where(
        ChunkEmbedding.chunk_id == Chunk.id,
        ChunkEmbedding.model_digest == digest,
        ChunkEmbedding.input_version == embeddings.INPUT_VERSION,
    ).exists()
    stmt = embeddings.chunk_sources(user_id).where(~present)
    if document_id is not None:
        stmt = stmt.where(Chunk.document_id == document_id)
    return stmt


def coverage(user_id, digest):
    """返回当前版本已生成数和本人片段总数。"""
    total = db.select(func.count()).select_from(embeddings.chunk_sources(user_id).subquery())
    missing = db.select(func.count()).select_from(_missing(user_id, digest, None).subquery())
    n, pending = db.session.execute(db.select(total.scalar_subquery(),
                                             missing.scalar_subquery())).one()
    return n - pending, n


def _generate(rows, digest):
    try:
        return ollama.embed([row.source for row in rows], digest)
    except ollama.InputRejected:
        # 不截断原文，定位超长片段，保留同批其余结果。
        if len(rows) == 1:
            return [None]
        return [_generate([row], digest)[0] for row in rows]


def fill_missing(user_id: int, digest: str, document_id: int | None = None):
    """仅在独立的后台或命令行应用上下文中运行，每批独立提交。"""
    stmt = _missing(user_id, digest, document_id).order_by(Chunk.id).limit(BATCH_SIZE)
    progress = Progress()
    cursor = 0
    while True:
        rows = db.session.execute(stmt.where(Chunk.id > cursor)).all()
        db.session.remove()  # 释放读事务和连接，模型计算期间不持有锁。
        if not rows:
            return progress
        cursor = rows[-1].id
        vectors = _generate(rows, digest)
        with db.session.begin():
            for row, vector in zip(rows, vectors, strict=True):
                if vector is None:
                    progress.rejected += 1
                elif embeddings.save_embedding(
                    user_id, row.id, source=row.source, model_name=ollama.MODEL,
                    model_digest=digest, embedding=vector,
                ):
                    progress.saved += 1
                else:
                    progress.stale += 1


def _run(app, user_id, document_id):
    with app.app_context():
        try:
            result = fill_missing(user_id, ollama.model_digest(), document_id)
            if result.rejected:
                app.logger.warning("模型拒绝 %d 段，请检查输入长度后补算", result.rejected)
        except Exception as error:
            # 线程边界不向日志输出可能含有原文或向量的异常详情。
            reason = str(error) if isinstance(error, ollama.EmbeddingError) else type(error).__name__
            app.logger.warning("资料已保存，向量待补算（%s）", reason)


def schedule(user_id, document_id):
    app = current_app._get_current_object()
    if not app.config["AUTO_EMBED"]:
        return
    try:
        app.extensions["embedding_pool"].submit(_run, app, user_id, document_id)
    except RuntimeError:
        app.logger.warning("后台任务未启动，资料已保存，向量待补算")


def init_app(app):
    # 每个 Flask 进程按顺序处理资料。线程首次提交才创建，只传编号。
    app.config.setdefault("AUTO_EMBED", True)
    app.extensions["embedding_pool"] = ThreadPoolExecutor(max_workers=1, thread_name_prefix="embed")
