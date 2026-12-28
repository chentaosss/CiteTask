from flask import Flask
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_jwt_extended import JWTManager

from .config import DEV_ORIGINS, local_config

db = SQLAlchemy()
migrate = Migrate()

def create_app(config=None):
    app = Flask(__name__)
    # 一次性实例直接注入独立配置，不读取项目库的 .env。
    app.config.from_mapping(local_config() if config is None else config)
    if app.config.get("APP_MODE") == "development":
        CORS(
            app, resources=r"^/api/.*$", origins=app.config.get("DEV_ORIGINS", DEV_ORIGINS),
            methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
            supports_credentials=False, always_send=False,
        )
    db.init_app(app)

    from . import errors, models
    from .openapi import init_api
    api = init_api(app)
    # 后注册项目错误处理，保留中文 JSON 和 HTTP 协议头。
    errors.init_app(app)
    migrate.init_app(app,db)

    from . import embedding_jobs
    embedding_jobs.init_app(app)

    from .commands import create_user, embed_chunks
    from .demo import seed_command
    app.cli.add_command(seed_command)
    app.cli.add_command(create_user)
    app.cli.add_command(embed_chunks)
    jwt = JWTManager(app)

    @jwt.unauthorized_loader
    @jwt.invalid_token_loader
    def invalid_credentials(_reason):
        return {"code": 401,"message": "请重新登录", "data": None},401

    @jwt.expired_token_loader
    def expired_credentials(_header,_payload):
        return {"code": 401,"message":"登录已过期，请重新登录","data": None},401

    from .auth import auth
    api.register_blueprint(auth)

    from .tasks import tasks
    api.register_blueprint(tasks)

    from .documents import documents
    api.register_blueprint(documents)

    from .semantic import semantic
    api.register_blueprint(semantic)

    from .rag import rag
    api.register_blueprint(rag)

    from .memory_api import memories
    api.register_blueprint(memories)

    return app
