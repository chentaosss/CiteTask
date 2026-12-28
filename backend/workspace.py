"""打开当前 Windows 用户已迁移的本地工作区。没有初始化或清库路径。"""
import errno
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager

from sqlalchemy import URL, text
from werkzeug.serving import make_server

from app import create_app, db

ROOT = Path(os.environ["LOCALAPPDATA"]) / "WebSystemDesign" / "Workspace5173"
HOST = "127.0.0.1"
DB_PORT = 55173
API_PORT = 60855
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def available_port():
    """优先沿用 55173。Windows 可能在重启后将它划入系统保留范围。"""
    with socket.socket() as probe:
        try:
            probe.bind((HOST, DB_PORT))
            return DB_PORT
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EADDRINUSE) and getattr(exc, "winerror", None) not in (10013, 10048):
                raise
    # 端口探测与 pg_ctl 启动之间若被占用，由 pg_ctl 报错，不连接占用者。
    for _ in range(5):
        with socket.socket() as probe:
            probe.bind((HOST, 0))
            port = probe.getsockname()[1]
            if port not in (DB_PORT, 5173, API_PORT, 11434):
                return port
    raise RuntimeError("未取得可用的本地数据库端口")


def running_instance(data):
    """仅从已通过 pg_ctl 检查的工作区目录读取本次实例的 PID 和端口。"""
    lines = (data / "postmaster.pid").read_bytes().splitlines()
    if len(lines) < 4 or not lines[0].isdigit() or not lines[3].isdigit():
        raise RuntimeError("无法核实工作区数据库进程")
    pid, port = int(lines[0]), int(lines[3])
    if pid <= 0 or not 1 <= port <= 65535 or Path(os.fsdecode(lines[1])).resolve() != data.resolve():
        raise RuntimeError("工作区数据库目录或端口不匹配")
    return pid, port


@contextmanager
def database(pg_bin):
    data = ROOT / "pg"
    if (data / "PG_VERSION").read_text().strip() != "18":
        raise RuntimeError("请检查本机工作区的 PostgreSQL 版本")

    def control(*args):
        return subprocess.run(
            [Path(pg_bin) / "pg_ctl.exe", "-D", data, "-w", "-t", "45", *args],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    status = control("status")
    started = status.returncode == 3
    if started:
        selected = available_port()
        control("-l", ROOT / "postgres.log", "-o", f"-h {HOST} -p {selected}", "start").check_returncode()
    else:
        status.check_returncode()
    pid, port = running_instance(data)
    if started and port != selected:
        raise RuntimeError("PostgreSQL 实际端口与启动参数不符")
    try:
        print(f"工作区 PostgreSQL {HOST}:{port}", flush=True)
        yield port
    finally:
        # 仅关闭本次启动且仍属于原工作区的实例。
        if started and (data / "postmaster.pid").is_file() and running_instance(data) == (pid, port):
            control("-m", "fast", "stop").check_returncode()


def workspace_app(port):
    private = json.loads((ROOT / "workspace.json").read_text(encoding="utf-8"))
    app = create_app({
        "APP_MODE": "development",
        "SQLALCHEMY_DATABASE_URI": URL.create(
            "postgresql+psycopg", username="course_demo_app", password=private["db_password"],
            host=HOST, port=port, database="course_demo",
        ),
        "JWT_SECRET_KEY": private["jwt_secret"],
    })
    with app.app_context():
        db.session.execute(text("SELECT id FROM users LIMIT 1"))
        db.session.execute(text("SELECT id FROM documents LIMIT 1"))
    return app


def main():
    node = shutil.which("node")
    vite = FRONTEND / "node_modules/vite/bin/vite.js"
    if not node or not vite.is_file():
        raise RuntimeError("请先安装 Node.js 并在 frontend 执行 npm ci")
    with database(sys.argv[1]) as port:
        app = workspace_app(port)
        with make_server(HOST, API_PORT, app, threaded=True) as server:
            server.timeout = 1
            origin = f"http://{HOST}:{API_PORT}"
            process = subprocess.Popen(
                [node, vite, "--host", HOST, "--port", "5173", "--strictPort"],
                cwd=FRONTEND, env={**os.environ, "VITE_API_ORIGIN": origin},
                stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            try:
                print(f"本地工作区 http://{HOST}:5173/  API {origin}  Ctrl+C 停止并保留数据")
                while process.poll() is None:
                    server.handle_request()
                if process.returncode:
                    raise RuntimeError("Vite 启动或运行失败，请检查 5173 端口")
            except KeyboardInterrupt:
                pass
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
                app.extensions["embedding_pool"].shutdown()
                with app.app_context():
                    db.engine.dispose()


if __name__ == "__main__":
    main()
