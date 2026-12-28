from marshmallow import Schema, ValidationError, fields, validate

from .common import IdSchema, InputSchema, PageQuery, PageSchema, Text, errors

_TITLE = "资料标题为 1 到 200 个字符"
_BODY = "资料正文不能为空"
_QUERY = "请输入搜索关键词"


def nonblank(body):
    if not body.strip():
        raise ValidationError(_BODY)


class WriteDocument(InputSchema):
    title = Text(required=True, validate=validate.Length(min=1, max=200, error=_TITLE),
                 error_messages=errors(_TITLE))
    body = Text(required=True, strip=False, validate=nonblank, error_messages=errors(_BODY))


class SearchQuery(PageQuery):
    q = Text(required=True, validate=validate.Length(min=1, error=_QUERY),
             error_messages=errors(_QUERY))


class CreatedDocument(IdSchema):
    chunk_count = fields.Integer()


class UpdatedDocument(CreatedDocument):
    chunks_replaced = fields.Boolean()


class ChunkSchema(IdSchema):
    position = fields.Integer()
    content = fields.String()


class DocumentSchema(IdSchema):
    title = fields.String()
    updated_at = fields.DateTime()


class DocumentDetail(DocumentSchema):
    body = fields.String()
    chunk_count = fields.Integer()
    chunks = fields.List(fields.Nested(ChunkSchema))


class DocumentRow(DocumentSchema):
    match_position = fields.Integer(allow_none=True, dump_default=None)


class DocumentPage(PageSchema):
    items = fields.List(fields.Nested(DocumentRow))


class SearchHit(Schema):
    document_id = fields.Integer()
    document_title = fields.String()
    chunk_id = fields.Integer()
    position = fields.Integer()
    content = fields.String()


class SearchPage(PageSchema):
    items = fields.List(fields.Nested(SearchHit))
