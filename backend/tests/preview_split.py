"""开发联调。Vite 与 Flask 分进程运行，浏览器直连临时 API。"""
import argparse
import os
import secrets
import shutil
import subprocess
from pathlib import Path
from time import monotonic

from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server

from app import db, embedding_jobs, ollama
from app.demo import seed_demo
from app.models import User
from tests.isolated_app import isolated_app
from tests.preview_sources import seed_qa


def prepare_accounts(app, sql_demo, no_model):
    if not sql_demo:
        demo, guest = secrets.token_hex(6), secrets.token_hex(6)
        seed_qa(app, demo)
        with app.app_context():
            db.session.add(User(username="guest", password_hash=generate_password_hash(guest)))
            db.session.commit()
        return demo, guest

    with app.app_context():
        uid, passwords = seed_demo("course_demo")
        if not no_model:
            digest = ollama.model_digest()
            embedding_jobs.fill_missing(uid, digest)
            ready, total = embedding_jobs.coverage(uid, digest)
            if not ready or ready != total:
                raise RuntimeError(f"示例资料向量未全部就绪 {ready}/{total}")
            print(f"demo 资料向量已就绪 {ready}/{total}", flush=True)
            app.config["AUTO_EMBED"] = True
        else:
            print("基础预览未生成向量。可以使用关键词检索和任务管理。", flush=True)
    return passwords["demo"], passwords["guest"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sql-demo", action="store_true", help="从空库安装提交的 SQL 和演示数据")
    parser.add_argument("--no-model", action="store_true", help="SQL 预览跳过向量生成")
    parser.add_argument("--port", type=int, default=5173, help="本机 Vite 端口，默认 5173")
    parser.add_argument("--verify", action="store_true", help="自动核对 SQL 预览并清理临时实例")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535 or args.port in (11434, 60855):
        parser.error("请指定可用的预览端口")
    if args.verify and not args.sql_demo:
        parser.error("--verify 需搭配 --sql-demo")
    if args.no_model and not args.sql_demo:
        parser.error("--no-model 需搭配 --sql-demo")
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    vite = frontend / "node_modules/vite/bin/vite.js"
    node = shutil.which("node")
    if not node or not vite.is_file():
        raise RuntimeError("请先安装 Node.js 并在 frontend 执行 npm ci")
    with isolated_app(development=True, sql_install=args.sql_demo,
                      preview_port=args.port if args.port != 5173 else None) as app:
        app.testing = False
        demo, guest = prepare_accounts(app, args.sql_demo, args.no_model)

        last_request = monotonic()

        @app.before_request
        def record_request():
            nonlocal last_request
            last_request = monotonic()

        with make_server("127.0.0.1", 0, app, threaded=True) as server:
            origin = f"http://127.0.0.1:{server.server_port}"
            # 前端端口仅用于本次临时实例。若已被占用，Vite 退出，不接管旧进程。
            process = subprocess.Popen(
                [node, str(vite), "--host", "127.0.0.1", "--port", str(args.port), "--strictPort"],
                cwd=frontend, env={**os.environ, "VITE_API_ORIGIN": origin, "COURSE_PREVIEW_PORT": str(args.port)},
                stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                if args.verify:
                    from tests.verify_preview import verify
                    verify(server, process, args.port, demo, guest, args.no_model)
                    return
                server.timeout = 1
                print(f"Flask API {origin}\ndemo  {demo}\nguest  {guest}", flush=True)
                print(f"Swagger UI  {origin}/api/docs", flush=True)
                print("等待 Vite 显示 Local 地址后登录。Ctrl+C 或 API 闲置两小时后清理。", flush=True)
                while monotonic() - last_request < 7200:
                    if process.poll() is not None:
                        raise RuntimeError("Vite 已退出，请检查依赖和指定端口")
                    server.handle_request()
            except KeyboardInterrupt:
                pass
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)


if __name__ == "__main__":
    main()
