"""按登录身份和当前编码版本检索候选原文。"""
from time import perf_counter

from flask import current_app
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from . import db, document_scope, embedding_jobs, embeddings, hybrid, ollama
from .openapi import ApiBlueprint
from .models import Chunk, ChunkEmbedding, Document, User
from .schemas.qa import SemanticQuery, SemanticResult

semantic = ApiBlueprint("semantic", __name__, url_prefix="/api/search", description="语义检索")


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
    if exact:
        # 按计算后的相似度排序，遍历本人当前版本的全部候选，绕开近似索引。
        return base.order_by((1.0 - distance).desc(), Chunk.id).limit(top_k)

    # 内层直接按 <=> 升序，允许 PostgreSQL 选用 HNSW。外层对边界同分项按 ID 取舍。
    nearest = base.order_by(distance).fetch(top_k, with_ties=True).subquery()
    return db.select(nearest).order_by(nearest.c.similarity.desc(), nearest.c.chunk_id).limit(top_k)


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
    # 小库沿用低延迟路径。大库另取词法候选及连续片段，公开的纯向量接口不变。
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
    elif scope is not None and ready > 48:
        encoded = perf_counter()
        items = hybrid.retrieve(_ranked, user_id, digest, query, scope)
    elif ready:
        vector, = ollama.embed([query], digest)
        encoded = perf_counter()
        if scope and scope.ids:
            items = scoped_retrieve(user_id, digest, vector, scope, top_k)
        else:
            items = retrieve(user_id, digest, vector, top_k, ready)
    else:
        encoded = perf_counter()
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
