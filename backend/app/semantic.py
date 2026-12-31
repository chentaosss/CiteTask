"""按登录身份和当前编码版本检索候选原文。"""
import re
from time import perf_counter

from flask import current_app
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from . import cross_document, db, document_scope, embedding_jobs, embeddings, hybrid, ollama, option_list, tables
from .openapi import ApiBlueprint
from .models import Chunk, ChunkEmbedding, Document, User
from .schemas.qa import SemanticQuery, SemanticResult

semantic = ApiBlueprint("semantic", __name__, url_prefix="/api/search", description="语义检索")


def _table_rows(user_id, digest, query, document_id, items):
    """仅按本人同一文档的当前向量版本核对连续表格或选项清单。"""
    stmt = embeddings.user_embeddings(user_id, digest).with_only_columns(
        Document.id.label("document_id"), Document.title.label("document_title"),
        Chunk.id.label("chunk_id"), Chunk.position, Chunk.content,
    ).where(Document.id == document_id).order_by(Chunk.position).limit(tables.MAX_ROWS + 1)
    rows = [dict(r, similarity=0.0) for r in db.session.execute(stmt).mappings()]
    if option_list.requested(query):
        # 其它清单还未编码时也不能声称整个文档只有这一张表。
        count = db.session.scalar(db.select(func.count(Chunk.id)).join(Document)
                                  .where(Document.user_id == user_id, Document.id == document_id))
        proof = option_list.locate(rows) if len(rows) == count <= tables.MAX_ROWS else []
        return proof or [dict(r, _wrong_table=True) for r in items]
    proof = tables.locate(query, rows) if len(rows) <= tables.MAX_ROWS else []
    if not proof:
        return [dict(r, _wrong_table=True) for r in items]
    return [dict(r, _table_size=len(proof)) for r in proof]


def _ranked(user_id, digest, vector):
    distance = ChunkEmbedding.embedding.cosine_distance(vector)
    base = embeddings.user_embeddings(user_id, digest).with_only_columns(
        Document.id.label("document_id"), Document.title.label("document_title"),
        Chunk.id.label("chunk_id"), Chunk.position, Chunk.content,
        (1.0 - distance).label("similarity"),
    )
    return base, distance


def nearest_statement(user_id, digest, vector, top_k, *, exact=False):
    base, distance = _ranked(user_id, digest, vector)
    return embeddings.nearest(base, distance, top_k, exact=exact)


def retrieve(user_id, digest, vector, top_k, ready):
    stmt = nearest_statement(user_id, digest, vector, top_k)
    rows = db.session.execute(stmt).mappings().all()
    # HNSW 先取近邻再过滤时可能不足 K，不能用其他用户或旧版本填补。
    if len(rows) < min(ready, top_k):
        stmt = nearest_statement(user_id, digest, vector, top_k, exact=True)
        rows = db.session.execute(stmt).mappings().all()
    return [dict(row) for row in rows]


def scoped_retrieve(user_id, digest, vector, scope, limit):
    """在每份指定资料内精排。按用户、模型、版本和文档过滤后才参与排名。"""
    base, distance = _ranked(user_id, digest, vector)
    terms = document_scope.keywords(scope.topic)
    score = 1.0 - distance
    if terms:
        # strpos 是字面匹配，% 和 _ 等字符不能扩展匹配范围。
        matches = sum((func.strpos(func.lower(Chunk.content), term) > 0).cast(db.Integer)
                      for term in terms)
        score = score + 0.35 * matches / len(terms)
    if "提交" in scope.topic or "上传" in scope.topic:
        action = Chunk.content.contains("提交") | Chunk.content.contains("上传")
        score = score + 0.12 * action.cast(db.Integer)
    groups = []
    for key in scope.ids:
        stmt = base.where(Document.id == key).order_by(score.desc(), Chunk.id).limit(limit)
        groups.append([dict(r) for r in db.session.execute(stmt).mappings()])
    return document_scope.interleave(groups, limit)


def search(user_id: int, query: str, top_k: int, *, scope=None, listing=None):
    """在独立请求中调用，计算问题向量期间不占用数据库连接。"""
    start = perf_counter()
    digest = ollama.model_digest()
    ready, total = embedding_jobs.coverage(user_id, digest)
    db.session.remove()
    items = []
    # 大库和独立跨文档小问另取词法候选及连续片段。其他小库请求沿用低延迟路径。
    overflow = False
    if ready and listing and scope.ids and listing.signal:
        # 按文档和类别补齐分散条款。只查询当前账号、当前模型已就绪的向量行。
        vector, = ollama.embed([query], digest)
        encoded = perf_counter()
        base, _ = _ranked(user_id, digest, vector)
        for key in scope.ids:
            stmt = base.where(Document.id == key, Chunk.content.op("~")(listing.signal))
            found = db.session.execute(stmt.order_by(Chunk.position).limit(33)).mappings().all()
            if len(found) > 32:
                overflow = True
            items.extend(dict(r) for r in found[:32])
        # 同时保留语义近邻，避免某些同义表述因没有字面信号而丢失。
        dense = scoped_retrieve(user_id, digest, vector, scope, max(top_k, 3 * len(scope.ids)))
        seen = {r["chunk_id"] for r in items}
        items.extend(r for r in dense if r["chunk_id"] not in seen)
    elif scope is not None and ready and (ready > 48 or cross_document.subquestions(query, scope)):
        encoded = perf_counter()
        items = hybrid.retrieve(_ranked, user_id, digest, query, scope, ready=ready)
    elif ready:
        vector, = ollama.embed([query], digest)
        encoded = perf_counter()
        if scope and scope.ids:
            items = scoped_retrieve(user_id, digest, vector, scope, top_k)
        else:
            items = retrieve(user_id, digest, vector, top_k, ready)
    else:
        encoded = perf_counter()
    if (scope and len(scope.ids) == 1 and items and not listing
            and (tables.requested(document_scope.compact(scope.topic)) or option_list.requested(scope.topic))):
        items = _table_rows(user_id, digest, scope.topic, scope.ids[0], items)
    return {
        **({"overflow": True} if overflow else {}),
        "top_k": top_k, "ready": ready, "total": total, "items": items,
        "timing_ms": {
            "prepare": round((encoded - start) * 1000, 2),
            "retrieve": round((perf_counter() - encoded) * 1000, 2),
        },
    }


@semantic.post("/semantic")
@jwt_required()
@semantic.operation("按语义检索候选原文", SemanticResult, errors=(503,),
                    description="从当前账号已生成向量的资料中检索候选。相似度用于排序，候选仍需核对。")
@semantic.arguments(SemanticQuery, example={"query": "概要的篇幅有限制吗？", "top_k": 5})
def semantic_search(payload):
    user_id = int(get_jwt_identity())

    try:
        if db.session.get(User, user_id) is None:
            return {"code": 401, "message": "请重新登录", "data": None}, 401
        db.session.remove()
        data = search(user_id, **payload)
    except ollama.InputRejected:
        return {"code": 400, "message": "模型无法处理该问题，请尝试缩短问题", "data": None}, 400
    except ollama.EmbeddingError:
        return {"code": 503, "message": "本地嵌入服务不可用，可改用关键词搜索", "data": None}, 503
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error("语义检索失败 (%s)", type(error).__name__)
        return {"code": 500, "message": "语义检索失败，请稍后重试", "data": None}, 500

    if not data["total"]:
        message = "还没有资料片段，请先添加资料"
    elif not data["ready"]:
        message = "当前版本尚无可检索向量，可先用关键词搜索"
    elif data["ready"] < data["total"]:
        message = "部分片段尚无向量，仅返回已生成向量的候选原文"
    else:
        message = "已检索候选原文，请核对是否包含所需信息"
    return {"code": 0, "message": message, "data": SemanticResult().dump(data)}, 200
