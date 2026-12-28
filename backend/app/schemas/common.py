"""共享校验规则及分页、编号等公共字段。HTTP 参数读取见 openapi.RequestParser。"""
import re

from marshmallow import Schema, ValidationError, fields, validate, validates_schema

MAX_ID = 2_147_483_647
_INVALID_TEXT = re.compile(r"[\x00\ud800-\udfff]")


def errors(message):
    return dict.fromkeys(("required", "null", "invalid"), message)


class InputSchema(Schema):
    error_messages = {"unknown": "请求中含有不支持的字段", "type": "请提交 JSON 对象"}


class ChangesSchema(InputSchema):
    @validates_schema
    def check_changes(self, data, **kwargs):
        if not data:
            raise ValidationError("请至少提交一个要修改的字段")


class Text(fields.String):
    """默认清理首尾空白。正文与密码可单独指定保留。"""
    def __init__(self, *, strip=True, **kwargs):
        self.strip = strip
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        text = super()._deserialize(value, attr, data, **kwargs)
        if _INVALID_TEXT.search(text):
            raise ValidationError("文本含无效字符")
        return text.strip() if self.strip else text


class JsonBoolean(fields.Boolean):
    def _deserialize(self, value, attr, data, **kwargs):
        # 默认 Boolean 会接受 0、1 和字符串，可能误启用偏好。
        if type(value) is not bool:
            raise self.make_error("invalid")
        return value


class PageNumber(fields.Integer):
    def _deserialize(self, value, attr, data, **kwargs):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,10}", value):
            raise ValidationError("分页参数无效")
        return int(value)


class PageQuery(InputSchema):
    page = PageNumber(load_default=1, validate=validate.Range(1, MAX_ID, error="分页参数无效"))
    page_size = PageNumber(load_default=20, validate=validate.Range(1, 100, error="分页参数无效"))


class ListQuery(PageQuery):
    q = Text(load_default="")


class IdSchema(Schema):
    id = fields.Integer()


class PageSchema(Schema):
    total = fields.Integer()
