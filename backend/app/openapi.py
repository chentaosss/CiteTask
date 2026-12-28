"""通过 Flask-Smorest 从实际路由和 Marshmallow Schema 生成接口文档。"""
from http import HTTPStatus

from flask import abort, send_from_directory
from flask_smorest import Api, Blueprint
from marshmallow import RAISE, Schema, ValidationError, fields
from swagger_ui_bundle import swagger_ui_path
from webargs.flaskparser import FlaskParser


class RequestParser(FlaskParser):
    """保持既有 JSON、查询参数及中文 400 错误的约定。"""
    DEFAULT_VALIDATION_STATUS = 400

    def load_json(self, req, schema):
        return req.get_json(silent=True)

    def load_querystring(self, req, schema):
        if any(len(values) != 1 for _, values in req.args.lists()):
            raise ValidationError("查询参数不能重复")
        return req.args.to_dict()

    def handle_error(self, error, req, schema, **kwargs):
        # 交由 errors.init_app 注册的处理器回滚并提取首条中文提示。
        raise error


class ErrorResponse(Schema):
    code = fields.Integer(required=True, metadata={"description": "与 HTTP 状态码相同"})
    message = fields.String(required=True, metadata={"description": "错误原因或操作建议"})
    data = fields.Raw(required=True, allow_none=True, metadata={"type": "object", "enum": [None]})


class CourseApi(Api):
    ERROR_SCHEMA = ErrorResponse
    DEFAULT_ERROR_RESPONSE_NAME = None


ERROR_EXAMPLES = {
    400: "请求参数无效",
    401: "请重新登录",
    404: "资源不存在或不可访问",
    409: "记录已存在，请检查后再提交",
    500: "服务器暂时无法处理请求，请稍后重试",
    503: "本地嵌入服务不可用，可改用关键词搜索",
}


class ApiBlueprint(Blueprint):
    ARGUMENTS_PARSER = RequestParser(unknown=RAISE)

    def operation(self, summary, output, *, status=200, errors=(), public=False, description=""):
        """业务已在事务内完成 dump。这里只描述响应，避免二次转换日期等字段。"""
        properties = {
            "code": {"type": "integer", "enum": [0]},
            "message": {"type": "string", "description": "中文操作提示"},
            "data": output,
        }
        if output is HealthSchema:
            properties["status"] = {"type": "string", "enum": ["ok"]}
        envelope = {
            "type": "object", "required": list(properties),
            "additionalProperties": False, "properties": properties,
        }
        responses = {
            status: {"description": summary + "成功",
                     "content": {"application/json": {"schema": envelope}}},
        }
        codes = {500, *errors}
        if not public:
            codes.add(401)
        for code in sorted(codes):
            responses[code] = HTTPStatus(code).name

        def decorator(view):
            return self.doc(
                summary=summary, description=description, operationId=view.__name__,
                security=[] if public else [{"bearerAuth": []}], responses=responses,
            )(view)
        return decorator


class HealthSchema(Schema):
    status = fields.String(required=True, metadata={"enum": ["ok"]})


system = ApiBlueprint("system", __name__, url_prefix="/api", description="系统状态")


@system.get("/health")
@system.operation("检查服务状态", HealthSchema, public=True,
                  description="仅检查 Flask 服务能否响应。顶层 status 兼容原有健康检查。")
def health():
    return {"code": 0, "message": "服务运行中", "data": {"status": "ok"}, "status": "ok"}


def init_api(app):
    # 每个 Flask 实例独立创建 Api，避免多次初始化时混入其他实例的路径。
    app.config.update(
        API_TITLE="个人资料问答与任务管理系统",
        API_VERSION="1.0.0",
        OPENAPI_VERSION="3.0.3",
        OPENAPI_URL_PREFIX="/api" if app.config.get("API_DOCS_ENABLED", True) else None,
        OPENAPI_SWAGGER_UI_PATH="/docs",
        OPENAPI_SWAGGER_UI_URL="./docs/assets/",
        OPENAPI_SWAGGER_UI_CONFIG={
            "validatorUrl": None, "persistAuthorization": False, "queryConfigEnabled": False,
            "deepLinking": True, "defaultModelsExpandDepth": -1, "displayRequestDuration": True,
            "filter": True, "docExpansion": "list",
        },
    )
    api = CourseApi(app)
    # 在注册路由前为公共错误组件提供示例。UI 自动推断整数时会把错误码显示成 0。
    for code, message in ERROR_EXAMPLES.items():
        api.spec.components.response(HTTPStatus(code).name, {
            "description": message,
            "content": {"application/json": {
                "schema": ErrorResponse,
                "example": {"code": code, "message": message, "data": None},
            }},
        }, lazy=True)
    api.spec.components.security_scheme("bearerAuth", {
        "type": "http", "scheme": "bearer", "bearerFormat": "JWT",
        "description": "仅粘贴登录返回的 data.access_token，页面会自动添加 Bearer 前缀。",
    })
    if app.config["OPENAPI_URL_PREFIX"]:
        @app.get("/api/docs/assets/<filename>")
        def swagger_asset(filename):
            if filename not in {"swagger-ui.css", "swagger-ui-bundle.js", "favicon-32x32.png"}:
                abort(404)
            return send_from_directory(swagger_ui_path, filename)

    api.register_blueprint(system)
    return api
