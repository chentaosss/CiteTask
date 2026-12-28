from marshmallow import Schema, ValidationError, fields, missing, validate, validates_schema

from .common import ChangesSchema, IdSchema, InputSchema, JsonBoolean, PageQuery, PageSchema, Text, errors

PREFERENCE_VALUES = {
    "answer_order": ("tasks_first", "conclusion_first"),
    "answer_detail": ("brief", "expanded"),
}
CUSTOM_LIMIT = 10
VALUE_LENGTH = validate.Length(min=1, max=200, error="请填写 1～200 个字符的偏好")


class MemoryQuery(PageQuery):
    enabled = fields.Boolean(truthy={"true"}, falsy={"false"},
                             error_messages=errors("enabled 只能是 true 或 false"))


class CreateMemory(InputSchema):
    preference_key = fields.String(
        required=True, validate=validate.OneOf([*PREFERENCE_VALUES, "custom"], error="偏好类别无效"),
        error_messages=errors("偏好类别无效"),
    )
    value = Text(required=True, validate=VALUE_LENGTH, error_messages=errors("请提交偏好值"))

    @validates_schema
    def check_value(self, data, **kwargs):
        if data["preference_key"] != "custom" and data["value"] not in PREFERENCE_VALUES[data["preference_key"]]:
            raise ValidationError("偏好值与类别不匹配")


class EditMemory(ChangesSchema):
    # 修改时以锁定的本人记录为准，接口不接受前端重新指定类别。
    value = Text(validate=VALUE_LENGTH, error_messages=errors("偏好值无效"))
    enabled = JsonBoolean(error_messages=errors("enabled 必须是布尔值"))


class MemorySchema(IdSchema):
    effect = fields.Method("effect_label", dump_only=True)

    def effect_label(self, row):
        return "本地模型会根据问题判断是否适用" if row.preference_key == "custom" else missing

    preference_key = fields.String()
    value = fields.String()
    enabled = fields.Boolean()
    created_at = fields.DateTime()
    updated_at = fields.DateTime()


class MemoryPage(PageSchema):
    items = fields.List(fields.Nested(MemorySchema))


class MemorySuggestion(Schema):
    suggestion = fields.String(required=True, allow_none=True, validate=VALUE_LENGTH,
                               metadata={"description": "尚未保存的用户原话。无可靠建议时为 null。"})
