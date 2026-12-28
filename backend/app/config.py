"""本地运行配置。只读取项目需要的字段，不把其他环境变量导入 Flask。"""
import os
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import URL


ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
DEV_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")


def local_config(path=ENV_FILE):
    values = dotenv_values(path, interpolate=False) | os.environ

    def setting(name, default=""):
        value = values.get(name, default)
        if not value or not value.strip():
            raise ValueError(f"请在环境变量或 backend/.env 中配置 {name}")
        return value

    port = setting("DB_PORT", "5432")
    if not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535:
        raise ValueError("DB_PORT 必须是 1 到 65535 的整数")
    mode = setting("APP_MODE", "same-origin")
    if mode not in ("development", "same-origin"):
        raise ValueError("APP_MODE 只能是 development 或 same-origin")
    docs = setting("API_DOCS_ENABLED", "true").lower()
    if docs not in ("true", "false"):
        raise ValueError("API_DOCS_ENABLED 只能是 true 或 false")
    return {
        "SQLALCHEMY_DATABASE_URI": URL.create(
            "postgresql+psycopg", username=setting("DB_USER", "course_app"),
            password=setting("DB_PASSWORD"), host=setting("DB_HOST", "localhost"),
            port=int(port), database=setting("DB_NAME", "course_design"),
        ),
        "JWT_SECRET_KEY": setting("JWT_SECRET_KEY"),
        "APP_MODE": mode,
        "API_DOCS_ENABLED": docs == "true",
    }
