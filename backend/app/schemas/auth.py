from marshmallow import Schema, ValidationError, fields, validate

from .common import IdSchema, InputSchema, Text, errors

_REQUIRED = "请输入用户名和密码"
_USERNAME = "用户名长度应为 1 到 64 个字符"
_PASSWORD = "密码长度应为 8 到 128 个字符"


def validate_password(value):
    if not value.strip():
        raise ValidationError("密码不能全为空白字符")
    if "\n" in value or "\r" in value:
        raise ValidationError("密码不能包含换行符")


class RegisterInput(InputSchema):
    username = Text(required=True, validate=[
        validate.Length(min=1, max=64, error=_USERNAME),
        validate.Regexp(r"^[^\r\n]+$", error="用户名不能包含换行符"),
    ], error_messages=errors(_USERNAME))
    password = Text(required=True, strip=False, load_only=True, metadata={"format": "password"},
                    validate=[validate.Length(min=8, max=128, error=_PASSWORD), validate_password],
                    error_messages=errors(_PASSWORD))


class LoginInput(InputSchema):
    username = Text(required=True, validate=validate.Length(min=1, error=_REQUIRED),
                    error_messages=errors(_REQUIRED))
    password = Text(required=True, strip=False, validate=validate.Length(min=1, error=_REQUIRED),
                    load_only=True, metadata={"format": "password"},
                    error_messages=errors(_REQUIRED))


class UserSchema(IdSchema):
    username = fields.String()


class LoginSchema(Schema):
    access_token = fields.String()
    user = fields.Nested(UserSchema)
