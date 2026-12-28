"""统一处理未被具体业务或 JWT 处理器捕获的错误。"""
from flask import current_app, request
from marshmallow import ValidationError
from werkzeug.exceptions import HTTPException

from . import db


def init_app(app):
    @app.errorhandler(ValidationError)
    def invalid_input(exc):
        # 字段、嵌套列表和跨字段错误统一返回首条提示，不回显字段名或请求内容。
        db.session.rollback()
        messages = exc.messages
        while isinstance(messages, dict) and messages:
            messages = next(iter(messages.values()))
        message = messages[0] if isinstance(messages, list) and messages else "请求参数无效"
        return {"code": 400, "message": message, "data": None}, 400

    @app.errorhandler(HTTPException)
    def http_error(exc):
        # 保留原状态和 Allow 等协议头，仅替换 API 的默认 HTML 错误页。
        response = exc.get_response()
        if request.path == "/api" or request.path.startswith("/api/"):
            messages = {
                400: "请求参数无效", 401: "请重新登录", 403: "无权访问",
                404: "接口不存在", 405: "请求方法不支持", 413: "请求内容过大",
                415: "请求格式不支持", 500: "服务器暂时无法处理请求",
            }
            response.set_data(current_app.json.dumps({
                "code": exc.code, "message": messages.get(exc.code, "请求未能完成"), "data": None,
            }))
            response.content_type = "application/json"
        return response

    @app.errorhandler(Exception)
    def unexpected_error(exc):
        db.session.rollback()
        # 不输出请求正文、令牌、数据库连接信息或可能夹带参数的异常文本。
        current_app.logger.error("请求处理失败 %s (%s)", request.endpoint, type(exc).__name__)
        return {"code": 500, "message": "服务器暂时无法处理请求，请稍后重试", "data": None}, 500
