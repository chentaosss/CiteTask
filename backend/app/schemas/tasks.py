from marshmallow import Schema, ValidationError, fields, validate

from .common import (
    MAX_ID, ChangesSchema, IdSchema, InputSchema, JsonBoolean, ListQuery, PageSchema, Text, errors,
)

_TITLE = "任务标题为 1 到 200 个字符"
_DATE = "请输入有效日期，例如 2026-12-20"
_ID = "来源片段 ID 必须是有效的正整数"
_REQUIRED = "请至少选择一个来源片段"


def title_field(**kwargs):
    return Text(validate=validate.Length(min=1, max=200, error=_TITLE),
                error_messages=errors(_TITLE), **kwargs)


def unique_ids(ids):
    if len(ids) != len(set(ids)):
        raise ValidationError("不能重复选择同一个来源片段")


def source_ids(*, required=False):
    options = {"required": True} if required else {"load_default": list}
    return fields.List(
        fields.Integer(strict=True, validate=validate.Range(1, MAX_ID, error=_ID),
                       error_messages=errors(_ID)),
        validate=[validate.Length(min=int(required), error=_REQUIRED), unique_ids],
        metadata={"uniqueItems": True, "description": "本人原文的片段编号，按选择顺序提交"},
        error_messages={"required": _REQUIRED, "invalid": "来源片段必须是数组", "null": "来源片段必须是数组"},
        **options,
    )


class CreateTask(InputSchema):
    title = title_field(required=True)
    due_date = fields.Date(allow_none=True, load_default=None, error_messages=errors(_DATE))
    source_chunk_ids = source_ids()


class EditTask(ChangesSchema):
    title = title_field()
    due_date = fields.Date(allow_none=True, error_messages=errors(_DATE))
    completed = JsonBoolean(error_messages=errors("任务完成状态必须为布尔值"))


class AddSources(InputSchema):
    source_chunk_ids = source_ids(required=True)
    # 兼容旧调用复用的创建任务参数，追加接口只读取 ID，不更新标题。
    title = title_field(load_only=True)


class TaskQuery(ListQuery):
    completed = fields.Boolean(truthy={"true"}, falsy={"false"},
                               error_messages=errors("completed 只能是 true 或 false"))


class TaskSchema(IdSchema):
    title = fields.String()
    completed = fields.Boolean()
    due_date = fields.Date(allow_none=True)


class TaskPage(PageSchema):
    items = fields.List(fields.Nested(TaskSchema))


class TaskSourceSchema(IdSchema):
    chunk_id = fields.Integer(allow_none=True)
    document_id = fields.Integer(allow_none=True)
    content_preview = fields.String(allow_none=True)
    document_title = fields.String()
    chunk_position = fields.Integer()
    available = fields.Boolean()


class TaskDetail(TaskSchema):
    sources = fields.List(fields.Nested(TaskSourceSchema))


class AddedSources(Schema):
    task_id = fields.Integer()
    added_count = fields.Integer()


class RemovedSource(Schema):
    task_id = fields.Integer()
    source_id = fields.Integer()


class TaskStats(Schema):
    total = fields.Integer()
    completed = fields.Integer()
    pending = fields.Integer()
    completion_rate = fields.Float()
