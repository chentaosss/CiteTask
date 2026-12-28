"""从迁移离线生成空库 SQL，不读取项目 .env，不打开数据库连接。"""
from pathlib import Path

from app import create_app

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parent / "database" / "01_schema.sql"


def render_schema():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://localhost/offline"})
    try:
        result = app.test_cli_runner().invoke(args=[
            "db", "upgrade", "--directory", str(ROOT / "migrations"), "--sql",
        ])
        if result.exit_code:
            raise RuntimeError(result.stderr) from result.exception
        ddl = result.stdout.strip().splitlines()
        if ddl[0] != "BEGIN;" or ddl[-1] != "COMMIT;":
            raise RuntimeError("请核对 Alembic 事务边界")
        lines = [
            "-- 由 backend/export_schema.py 离线生成，勿手改。仅用于已启用 vector 的空库。",
            "-- 已有库请使用 flask db upgrade。遇错请回滚，不要手动标记版本。",
            ddl[0], "SET LOCAL search_path TO public;", "",
            "DO $guard$",
            "BEGIN",
            "    IF EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public') THEN",
            "        RAISE EXCEPTION 'Expected an empty public schema; use migrations for existing databases';",
            "    END IF;",
            "    IF NOT EXISTS (SELECT FROM pg_extension WHERE extname = 'vector'",
            "                   AND extnamespace = 'public'::regnamespace) THEN",
            "        RAISE EXCEPTION 'Enable vector in public before installing tables';",
            "    END IF;",
            "END",
            "$guard$;",
            *(line.rstrip() for line in ddl[1:]),
        ]
        return "\n".join(lines) + "\n"
    finally:
        app.extensions["embedding_pool"].shutdown()


if __name__ == "__main__":
    OUTPUT.write_text(render_schema(), encoding="utf-8", newline="\n")
    print(f"已导出 {OUTPUT}")
