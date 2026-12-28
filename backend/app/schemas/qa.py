from marshmallow import Schema, fields, validate

from .common import InputSchema, Text, errors
from .documents import SearchHit

_QUESTION = "请输入 1 到 1000 个有效字符的问题"
_TOP_K = "top_k 应为 1 到 20 的整数"


class Question(InputSchema):
    query = Text(required=True, validate=validate.Length(min=1, max=1000, error=_QUESTION),
                 error_messages=errors(_QUESTION))


class SemanticQuery(Question):
    top_k = fields.Integer(strict=True, load_default=5, validate=validate.Range(1, 20, error=_TOP_K),
                           error_messages=errors(_TOP_K))


class ConversationQuestion(Question):
    context = Text(validate=validate.Length(max=16384), metadata={
        "description": "首轮传空字符串开启对话，追问传最近一次返回的上下文。省略时独立提问。"
    })


class SemanticHit(SearchHit):
    similarity = fields.Float()


class SearchTiming(Schema):
    prepare = fields.Float()
    retrieve = fields.Float()


class AnswerTiming(SearchTiming):
    generate = fields.Float()


class SemanticResult(Schema):
    ready = fields.Integer()
    total = fields.Integer()
    top_k = fields.Integer()
    items = fields.List(fields.Nested(SemanticHit))
    timing_ms = fields.Nested(SearchTiming)


class AppliedPreferences(Schema):
    answer_detail = fields.String()
    answer_order = fields.String()
    custom = fields.List(fields.String(), metadata={"description": "本轮应用的自定义表达方式，不返回记忆正文"})
    reminders = fields.List(fields.String(), metadata={"description": "本人明确设置的个人提醒，与引用分开呈现"})
    study_note = fields.String(metadata={"description": "本地模型生成的个性化学习提示，不属于资料或引用"})
    memory_status = fields.String(metadata={"enum": ["applied", "no_match", "unavailable"]})


class AnswerSchema(Schema):
    context = fields.String(metadata={"description": "当前账号的短期对话凭据，成功回答、待确认资料或需要澄清费用时返回"})
    resolved_query = fields.String(metadata={"description": "追问补全后的实际检索问题"})
    status = fields.String(metadata={"enum": [
        "answered", "empty", "not_ready", "needs_review", "generation_failed",
        "insufficient", "sources_changed",
    ]})
    answer = fields.String(allow_none=True)
    answer_mode = fields.String(allow_none=True, metadata={"enum": ["generated", "excerpt", "derived", None]})
    citations = fields.List(fields.Nested(SemanticHit), metadata={"description": "可核对并关联任务的引用"})
    candidates = fields.List(fields.Nested(SemanticHit), metadata={"description": "待核对原文，不能作为回答引用"})
    applied_preferences = fields.Nested(AppliedPreferences)
    ready = fields.Integer()
    total = fields.Integer()
    context_count = fields.Integer()
    timing_ms = fields.Nested(AnswerTiming)
