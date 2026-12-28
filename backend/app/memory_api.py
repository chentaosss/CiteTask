"""用户主动管理回答偏好。问答接口不参与这里的读写。"""
from flask import current_app, g, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import db, memory_suggestions
from .memories import delete_memory, update_memory, user_memories
from .openapi import ApiBlueprint
from .models import Memory, User
from .schemas.common import MAX_ID, IdSchema
from .schemas.qa import Question
from .schemas.memories import (
    CUSTOM_LIMIT, PREFERENCE_VALUES, CreateMemory, EditMemory, MemoryPage, MemoryQuery, MemorySchema,
    MemorySuggestion,
)

memories = ApiBlueprint("memories", __name__, url_prefix="/api/memories", description="可控记忆与回答偏好")
MEMORY_PATH = [{
    "in": "path", "name": "memory_id", "description": "本人偏好列表返回的正整数编号",
    "schema": {"type": "integer", "minimum": 1, "maximum": MAX_ID},
}]


def error(message, status):
    return {"code": status, "message": message, "data": None}, status


def is_positive_int(raw, maximum):
    return (isinstance(raw, str) and 1 <= len(raw) <= 10 and raw.isascii()
            and raw.isdecimal() and 1 <= int(raw) <= maximum)


@memories.before_request
@jwt_required()
def identify_owner():
    if request.method == "OPTIONS":
        return
    identity = get_jwt_identity()
    if not is_positive_int(identity, MAX_ID) or db.session.get(User, int(identity)) is None:
        return error("请重新登录", 401)
    g.user_id = int(identity)
    if "memory_id" in request.view_args:
        raw = request.view_args["memory_id"]
        if not is_positive_int(raw, MAX_ID):
            return error("偏好不可用", 404)
        request.view_args["memory_id"] = int(raw)


@memories.errorhandler(SQLAlchemyError)
def database_error(exc):
    db.session.rollback()
    if isinstance(exc, IntegrityError):
        # 只把指定唯一约束的冲突解释为重复新增，包括并发提交。
        diag = getattr(exc.orig, "diag", None)
        if getattr(diag, "constraint_name", None) == "uq_memories_user_key":
            return error("该项偏好已存在，请修改原记录", 409)
        if getattr(diag, "constraint_name", None) == "uq_memories_user_custom":
            return error("这条记忆已经保存过了", 409)
    current_app.logger.error("偏好数据库操作失败 (%s)", type(exc).__name__)
    return error("偏好操作失败，请稍后重试", 500)


@memories.get("")
@memories.operation("分页查询回答偏好", MemoryPage, description="默认列出全部偏好，可按启用状态过滤。")
@memories.arguments(MemoryQuery, location="query")
def list_memories(args):
    stmt = user_memories(g.user_id)
    if "enabled" in args:
        stmt = stmt.where(Memory.enabled.is_(args["enabled"]))
    result = db.paginate(stmt, page=args["page"], per_page=args["page_size"], error_out=False)
    data = MemoryPage().dump(result)
    return {"code": 0, "message": "获取偏好列表成功", "data": data}, 200


@memories.post("/suggest")
@memories.operation("从提问中建议一条长期记忆", MemorySuggestion,
                    description="只分析本轮用户原话，不写入记忆。用户确认后，另行提交新增记忆请求。")
@memories.arguments(Question, example={"query": "我习惯先看结论再看解释，实验报告怎么提交？"})
def suggest_memory(payload):
    stmt = user_memories(g.user_id).where(Memory.preference_key == "custom")
    saved = [(row.value, row.enabled) for row in db.session.scalars(stmt)]
    db.session.remove()
    candidate = None
    if len(saved) < CUSTOM_LIMIT:
        candidate = memory_suggestions.suggest(payload["query"], [v for v, on in saved if on],
                                               [v for v, _ in saved])
    return {"code": 0, "message": "记忆建议未保存", "data": {"suggestion": candidate}}, 200


@memories.post("")
@memories.operation("保存一项回答偏好", MemorySchema, status=201, errors=(409,),
                    description="custom 为自定义记忆，每条 1～200 字，每人最多 10 条。"
                                "快捷设置每类一条。answer_detail 可选 brief 或 expanded，"
                                "answer_order 可选 tasks_first 或 conclusion_first。")
@memories.arguments(CreateMemory, example={"preference_key": "answer_detail", "value": "brief"})
def create_preference(payload):
    if payload["preference_key"] == "custom":
        # 同一用户的并发新增按顺序核对容量，数据库唯一索引另行拦截重复内容。
        db.session.execute(db.select(User.id).where(User.id == g.user_id).with_for_update())
        count = db.session.scalar(db.select(db.func.count(Memory.id)).where(
            Memory.user_id == g.user_id, Memory.preference_key == "custom"))
        if count >= CUSTOM_LIMIT:
            return error(f"最多保存 {CUSTOM_LIMIT} 条自定义记忆，请先整理已有内容", 409)
    row = Memory(user_id=g.user_id, **payload)
    db.session.add(row)
    db.session.flush()
    data = MemorySchema().dump(row)
    db.session.commit()
    return {"code": 0, "message": "偏好已保存", "data": data}, 201


@memories.get("/<memory_id>", parameters=MEMORY_PATH)
@memories.operation("查看单项偏好", MemorySchema, errors=(404,))
def get_preference(memory_id):
    row = db.session.scalar(user_memories(g.user_id).where(Memory.id == memory_id))
    if row is None:
        return error("偏好不可用", 404)
    return {"code": 0, "message": "获取偏好成功", "data": MemorySchema().dump(row)}, 200


@memories.put("/<memory_id>", parameters=MEMORY_PATH)
@memories.operation("修改、停用或启用偏好", MemorySchema, errors=(404,),
                    description="至少提交 value 或 enabled 之一。修改值不改变启停状态，从下一次问答生效。")
@memories.arguments(EditMemory, example={"enabled": False})
def edit_preference(payload, memory_id):
    # 锁定本人记录后再比较，避免并发修改时用旧值判断无需更新。
    stmt = user_memories(g.user_id).where(Memory.id == memory_id).with_for_update()
    row = db.session.scalar(stmt)
    if row is None:
        return error("偏好不可用", 404)
    if (row.preference_key != "custom" and "value" in payload
            and payload["value"] not in PREFERENCE_VALUES[row.preference_key]):
        return error("偏好值与类别不匹配", 400)
    if any(getattr(row, name) != value for name, value in payload.items()):
        update_memory(g.user_id, memory_id, **payload)
        db.session.refresh(row)
    data = MemorySchema().dump(row)
    db.session.commit()
    return {"code": 0, "message": "偏好已更新", "data": data}, 200


@memories.delete("/<memory_id>", parameters=MEMORY_PATH)
@memories.operation("删除回答偏好", IdSchema, errors=(404,), description="删除后可重新保存同类偏好。")
def remove_preference(memory_id):
    if not delete_memory(g.user_id, memory_id):
        return error("偏好不可用", 404)
    db.session.commit()
    return {"code": 0, "message": "偏好已删除", "data": IdSchema().dump({"id": memory_id})}, 200
