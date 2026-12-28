import re

from flask import current_app
from flask_jwt_extended import get_jwt_identity,jwt_required
from sqlalchemy import delete,func,or_
from sqlalchemy.exc import SQLAlchemyError

from . import db, embedding_jobs
from .openapi import ApiBlueprint
from .models import Chunk,ChunkEmbedding,Document,User
from .schemas.common import IdSchema, ListQuery
from .schemas.documents import (
    CreatedDocument, DocumentDetail, DocumentPage, SearchPage, SearchQuery,
    UpdatedDocument, WriteDocument,
)

documents = ApiBlueprint("documents", __name__, url_prefix="/api", description="资料管理与关键词检索")

def split_paragraphs(body:str) -> list[str]:
    normalized = body.replace("\r\n","\n").replace("\r","\n")
    blank_lines = r"\n(?:[^\S\n]*\n)+"
    item_marker = (
        r"(?:[一二三四五六七八九十百]+、"
        r"|[（(][一二三四五六七八九十百\d]+[）)]"
        r"|\d+(?:、|[.．](?!\d)))"
    )
    new_item = rf"(?=^[ \t\u3000]*{item_marker})"

    blocks = re.split(
        rf"{blank_lines}|{new_item}",
        normalized,
        flags=re.MULTILINE
    )
    return [block.strip() for block in blocks if block.strip() ]


def add_chunks(document_id,paragraphs):
    db.session.add_all([
        Chunk(
            document_id=document_id,
            position=i,
            content=text,
        )
        for i,text in enumerate(paragraphs,start=1)
    ])


#构建原文片段检索语句
def build_chunk_search(user_id,q):
    return (
        db.select(
            Document.id.label("document_id"),
            Document.title.label("document_title"),
            Chunk.id.label("chunk_id"),
            Chunk.position,
            Chunk.content,
        )
        .select_from(Chunk)
        .join(
            Document,
            Chunk.document_id == Document.id    
        )
        .where(
            Document.user_id == user_id,
            Chunk.content.icontains(q,autoescape=True),
        )
    )


#新增资料
@documents.post("/documents")
@jwt_required()
@documents.operation("新增并分段保存资料", CreatedDocument, status=201,
                     description="保留正文排版，提交后按服务配置在后台生成向量。")
@documents.arguments(WriteDocument, example={"title": "报告要求", "body": "摘要应控制在100～200字之间。\n\n正文不少于3000字。"})
def create_document(payload):
    user_id = int(get_jwt_identity())
    if db.session.get(User,user_id) is None:
        return {"code": 401,"message": "请重新登录","data": None},401

    title, body = payload["title"], payload["body"]

    paragraphs = split_paragraphs(body)
    document = Document(user_id=user_id,title=title,body=body)

    try:
        db.session.add(document)
        db.session.flush()

        document_id = document.id

        add_chunks(document_id,paragraphs)

        db.session.commit()

    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error("创建资料事务失败 (%s)",type(error).__name__)
        return {"code": 500,"message":"资料保存失败，请重试","data": None},500

    embedding_jobs.schedule(user_id, document_id)
    return {
        "code":0,
        "message":"资料创建成功",
        "data": CreatedDocument().dump({"id": document_id, "chunk_count": len(paragraphs)}),
    },201

#查询资料详情
@documents.get("/documents/<int:document_id>")
@jwt_required()
@documents.operation("查看资料正文与片段", DocumentDetail, errors=(404,))
def get_document(document_id):
    user_id = int(get_jwt_identity())

    if db.session.get(User,user_id) is None:
        return {"code": 401,"message":"请重新登录","data": None},401

    #查询当前用户拥有的资料
    statement = db.select(Document).where(
        Document.id == document_id,
        Document.user_id == user_id,
    )

    document = db.session.scalar(statement)

    if document is None:
        return  {"code": 404,"message":"资料不存在或不可访问","data": None},404

    #按段落序号查询资料片段
    chunk_query = (
        db.select(Chunk)
        .where(Chunk.document_id==document_id,)
        .order_by(Chunk.position)
    )

    chunks =db.session.scalars(chunk_query).all()

    return {
        "code":0,
        "message":"获取资料成功",
        "data": DocumentDetail().dump({
            "id": document_id, "title": document.title, "body": document.body,
            "updated_at": document.updated_at, "chunk_count": len(chunks), "chunks": chunks,
        }),
    },200

#查询资料列表
@documents.get("/documents")
@jwt_required()
@documents.operation("分页查询资料", DocumentPage, description="按标题或正文筛选，match_position 表示首个匹配段落的位置。")
@documents.arguments(ListQuery, location="query")
def list_documents(args):
    user_id = int(get_jwt_identity())

    if db.session.get(User,user_id) is None:
        return {"code": 401,"message":"请重新登录","data": None},401

    page, page_size, q = args["page"], args["page_size"], args["q"]

    #查询资料列表需要的字段
    fields = (
        Document.id,
        Document.title,
        Document.updated_at,
    )

    #限制只能查询当前用户的资料
    stmt = db.select(*fields).where(Document.user_id==user_id)

    #按标题或片段内容搜索
    if q:
        stmt = (
            stmt.outerjoin(
                Chunk,
                (Chunk.document_id == Document.id)
                & Chunk.content.icontains(q,autoescape=True)
            )
            .where(
                or_(
                    Document.title.icontains(q,autoescape=True),
                    Chunk.id.is_not(None)
                )
            )
            .group_by(*fields)
            .add_columns(
                func.min(Chunk.position).label("match_position")
            )
        )

    #统计符合条件的资料总数
    total = db.session.scalar(
        db.select(func.count()).select_from(stmt.subquery())
    )

    #按更新时间倒序排列并分页
    stmt = (
        stmt.order_by(
            Document.updated_at.desc(),
            Document.id.desc()
        )
        .offset((page - 1)* page_size)
        .limit(page_size)
    )

    items = db.session.execute(stmt).mappings().all()
    return {
        "code": 0,
        "message": "获取资料列表成功",
        "data": DocumentPage().dump({"items": items, "total": total}),
    },200


@documents.put("/documents/<int:document_id>")
@jwt_required()
@documents.operation("修改资料标题和正文", UpdatedDocument, errors=(404,),
                     description="请同时提交标题和正文。正文变化将替换片段，原任务引用仅保留快照。")
@documents.arguments(WriteDocument, example={"title": "报告要求（修订）", "body": "摘要应控制在100～200字之间。"})
def update_document(payload, document_id):
    user_id = int(get_jwt_identity())

    if db.session.get(User,user_id) is None:
        return {"code":401,"message":"请重新登录","data":None},401

    title, body = payload["title"], payload["body"]

    try:
        stmt = (
            db.select(Document)
            .where(
                Document.id == document_id,
                Document.user_id == user_id
            )
            .with_for_update()
        )

        document = db.session.scalar(stmt)
        if document is None:
            return {"code":404,"message":"资料不存在或不可访问","data":None},404

        title_changed = document.title != title
        document.title = title

        #判断正文是否发生变化
        chunks_replaced = document.body != body
        if chunks_replaced:

            #对新正文重新分段
            paragraphs = split_paragraphs(body)

            #更新正文
            document.body = body

            #删除该资料原有的全部片段
            db.session.execute(
                delete(Chunk).where(Chunk.document_id==document_id)
            )

            #写入新的片段
            add_chunks(document_id,paragraphs)

            chunk_count = len(paragraphs)

        else:
            # 改名保留片段和任务来源，但包含旧标题的所有版本向量都要失效。
            if title_changed:
                db.session.execute(
                    delete(ChunkEmbedding).where(ChunkEmbedding.chunk_id.in_(
                        db.select(Chunk.id).where(Chunk.document_id == document_id)
                    ))
                )
            chunk_count =db.session.scalar(
                db.select(func.count())
                .select_from(Chunk)
                .where(Chunk.document_id==document_id)
            )

        db.session.commit()

    except SQLAlchemyError as error:
        db.session.rollback()

        current_app.logger.error("更新资料失败 (%s)",type(error).__name__)

        return {"code":500,"message":"资料更新失败，请重试","data":None},500

    if title_changed or chunks_replaced:
        embedding_jobs.schedule(user_id, document_id)
    return {
        "code":0,
        "message":"资料更新成功",
        "data": UpdatedDocument().dump({
            "id": document_id, "chunks_replaced": chunks_replaced, "chunk_count": chunk_count,
        }),
    },200


#删除资料
@documents.delete("/documents/<int:document_id>")
@jwt_required()
@documents.operation("删除资料", IdSchema, errors=(404,), description="删除原文、片段和向量，保留任务来源快照。")
def delete_document(document_id):
    user_id = int(get_jwt_identity())

    try:
        if db.session.get(User,user_id) is None:
            return {"code":401,"message":"请重新登录","data":None},401

        #仅删除当前用户拥有的资料
        stmt = (
            delete(Document)
            .where(
                Document.id == document_id,
                Document.user_id == user_id
            )
            .returning(Document.id)
        )

        deleted_id = db.session.scalar(stmt)

        if deleted_id is None:
            return {"code":404,"message":"资料不存在或不可访问","data":None},404

        db.session.commit()

    except SQLAlchemyError as error:
        db.session.rollback()

        current_app.logger.error("删除资料失败 (%s)",type(error).__name__)

        return {"code":500,"message":"资料删除失败，请重试","data":None},500

    return {
        "code":0,
        "message":"资料删除成功",
        "data": IdSchema().dump({"id": deleted_id}),
    },200


#原文片段检索
@documents.get("/search")
@jwt_required()
@documents.operation("按关键词查找原文片段", SearchPage, description="只在本人原文中匹配关键词，无需模型服务。")
@documents.arguments(SearchQuery, location="query")
def search_chunks(args):
    user_id = int(get_jwt_identity())

    if db.session.get(User,user_id) is None:
        return {"code":401,"message":"请重新登录","data":None},401

    page, page_size, q = args["page"], args["page_size"], args["q"]

    #构建原文检索语句
    stmt = build_chunk_search(user_id,q)

    #统计命中的片段总数
    total = db.session.scalar(
        db.select(func.count()).select_from(stmt.subquery())
    )

    #排序及分页
    stmt = (
        stmt.order_by(
            Document.updated_at.desc(),
            Document.id.desc(),
            Chunk.position.asc(), 
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    #执行查询
    rows = db.session.execute(stmt).mappings()

    return {
        "code": 0,
        "message": "原文检索成功",
        "data": SearchPage().dump({"items": rows, "total": total}),
    },200
