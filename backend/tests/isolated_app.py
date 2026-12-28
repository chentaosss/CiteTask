"""为联调创建一次性 PostgreSQL 实例，绝不连接项目配置的数据库。"""
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

import psycopg
from flask_migrate import upgrade
from psycopg import sql
from sqlalchemy import URL

from app import create_app, db
from app.demo import SQL_DIR


def psql_file(url, filename, *, capture_errors=False):
    """只向调用方显式传入的临时地址运行脚本，不继承本机 PG 服务配置。"""
    psql = shutil.which("psql", path=os.getenv("PG_BIN"))
    if not psql:
        raise RuntimeError("PG_BIN 目录下需要 psql")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    env.update(PGPASSWORD=url.password, PGCLIENTENCODING="UTF8")
    return subprocess.run(
        [psql, "-X", "-w", "-v", "ON_ERROR_STOP=1", "-h", url.host, "-p", str(url.port),
         "-d", url.database, "-U", url.username, "-f", SQL_DIR / filename],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True, timeout=60,
        stderr=subprocess.PIPE if capture_errors else None,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout.decode("utf-8")


def install_sql(admin):
    psql_file(admin, "00_create.sql")
    password = secrets.token_hex(24)
    with psycopg.connect(**admin.translate_connect_args(username="user", database="dbname")) as conn:
        conn.execute(sql.SQL("ALTER ROLE course_demo_app PASSWORD {}").format(sql.Literal(password)))
    url = admin.set(username="course_demo_app", database="course_demo", password=password)
    psql_file(url, "01_schema.sql")
    return url


@contextmanager
def isolated_cluster():
    executable = shutil.which("initdb", path=os.getenv("PG_BIN"))
    if not executable:
        raise RuntimeError("请将 PG_BIN 指向 PostgreSQL 的 bin 目录")
    bin_dir = Path(executable).parent
    with tempfile.TemporaryDirectory(prefix="task-sources-") as folder:
        root = Path(folder).resolve()
        data = root / "pg"
        secret = secrets.token_hex(24)
        password_file = root / "password"
        password_file.write_text(secret + "\n", encoding="ascii")

        def run(command, *args):
            exe = bin_dir / (command + (".exe" if os.name == "nt" else ""))
            subprocess.run(
                [exe, *args], check=True, timeout=60, cwd=root,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

        run("initdb", "-D", data, "-A", "scram-sha-256", "-U", "source_test",
            "--pwfile", password_file, "--no-sync", "-E", "UTF8", "--locale=C")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        def control(*args):
            run("pg_ctl", "-D", data, "-w", "-t", "30", *args)

        try:
            control("-l", root / "postgres.log", "-o",
                    f"-h 127.0.0.1 -p {port} -c statement_timeout=10000", "start")
            url = URL.create("postgresql+psycopg", username="source_test", password=secret,
                             host="127.0.0.1", port=port, database="postgres")
            with psycopg.connect(**url.translate_connect_args(username="user", database="dbname")) as conn:
                path = conn.execute("SHOW data_directory").fetchone()[0]
                if Path(path).resolve() != data:
                    raise RuntimeError("数据库目录与临时目录不符")
            yield url
        finally:
            if (data / "postmaster.pid").exists():
                control("-m", "fast", "stop")


@contextmanager
def isolated_app(*, development=False, sql_install=False, preview_port=None):
    if preview_port is not None and (not development or type(preview_port) is not int
                                     or not 1024 <= preview_port <= 65535):
        raise ValueError("临时预览端口无效")
    with isolated_cluster() as admin:
        url = install_sql(admin) if sql_install else admin
        application = create_app({
            "SQLALCHEMY_DATABASE_URI": url,
            "JWT_SECRET_KEY": secrets.token_hex(32),
            "TESTING": True,
            "AUTO_EMBED": False,
            **({"DEV_ORIGINS": (f"http://127.0.0.1:{preview_port}",)} if preview_port else {}),
            "APP_MODE": "development" if development else "same-origin",
        })
        with application.app_context():
            engine = db.engine
        try:
            if engine.url != url:
                raise RuntimeError("未连接临时数据库")
            if not sql_install:
                with application.app_context():
                    with engine.begin() as connection:
                        connection.exec_driver_sql("CREATE EXTENSION vector WITH SCHEMA public")
                    upgrade()
            yield application
        finally:
            application.extensions["embedding_pool"].shutdown(wait=True)
            engine.dispose()
