"""仅在本机提供临时验收环境。先构建 frontend，再从 backend 运行 python -m tests.preview_sources。"""
import argparse
import secrets
from pathlib import Path
from time import monotonic

from flask import send_from_directory
from sqlalchemy import text
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server

from tests.isolated_app import isolated_app
from app import db


def seed(app, password):
    with app.app_context():
        db.session.execute(text(
            "insert into users(username,password_hash) values ('demo',:password)"
        ), {"password": generate_password_hash(password)})
        db.session.commit()
    client = app.test_client()
    token = client.post("/api/auth/login", json=dict(username="demo", password=password)).json["data"]["access_token"]
    headers = {"Authorization": "Bearer " + token}

    def post(path, **body):
        response = client.post("/api/" + path, json=body, headers=headers)
        if response.status_code != 201:
            raise RuntimeError(response.json["message"])
        return response.json["data"]["id"]

    def document(title, *paragraphs):
        doc_id = post("documents", title=title, body="\n\n".join(paragraphs))
        doc = client.get(f"/api/documents/{doc_id}", headers=headers).json["data"]
        return doc_id, [chunk["id"] for chunk in doc["chunks"]]

    old, previous = document("提交须知（旧版）", "纸质版交至教学楼。")
    document("答辩安排", "演示时间为五分钟。", "准备系统操作演示和答辩问题。")
    document("引用规范", "参考文献按首次出现的顺序编号。", "引用图表时标明出处。")
    document("数据库设计要求", "提交 E-R 图和主要数据表说明。", "说明多对多关联的实现方式。")
    _, testing = document("系统测试清单", "报告须包含系统测试结果。", "列出测试条件、操作和预期结果。")
    _, report = document("课程设计报告要求", "摘要须包含 100～200 字，简述目标和实现方法。",
                         "正文采用宋体小四号。", "附录提供源代码目录及启动说明。")
    for title in ["收集参考文献", "整理数据字典", "准备答辩", "排版与校对", "执行回归测试"]:
        post("tasks", title=title)
    post("tasks", title="补充系统测试记录", source_chunk_ids=[testing[0]])
    post("tasks", title="撰写课程设计报告", source_chunk_ids=[report[0], previous[0]])
    result = client.put(f"/api/documents/{old}", headers=headers,
                        json=dict(title="提交须知", body="请在线提交报告和项目源代码。"))
    if result.status_code != 200:
        raise RuntimeError("生成示例资料失败")


def seed_qa(app, password):
    """与单轮问答回归共用样例和真实向量，只改临时账号。"""
    from app import ollama
    from app.models import Task, User
    from tests.semantic_eval import seed as seed_course

    with app.app_context():
        uid, _, _ = seed_course(ollama.model_digest(), False)
        user = db.session.get(User, uid)
        user.username = "demo"
        user.password_hash = generate_password_hash(password)
        # UC1 从一项未完成任务开始，也可用它演示向已有任务追加来源。
        db.session.add(Task(user_id=uid, title="整理课程设计报告"))
        db.session.commit()
    app.config["AUTO_EMBED"] = True


def seed_benchmark(app, password):
    """独立计时账号，复用语义评测的 100 份十段资料。"""
    from app import ollama
    from app.models import Task, User
    from tests.semantic_eval import plan, seed as seed_course

    with app.app_context():
        digest = ollama.model_digest()
        uid, _, labels = seed_course(digest, True)
        if len(labels) != 1000:
            raise RuntimeError("计时样本数量不符")
        user = db.session.get(User, uid)
        user.username = "bench"
        user.password_hash = generate_password_hash(password)
        db.session.add_all(Task(user_id=uid, title=f"计时任务{i:03}", completed=i % 4 == 0)
                           for i in range(1, 201))
        db.session.commit()
        vector, = ollama.embed(["概要的篇幅有限制吗？"], digest)
        print("bench EXPLAIN ANALYZE", plan(uid, digest, vector), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--qa", action="store_true", help="用真实本机模型准备问答样例")
    parser.add_argument("--acceptance", action="store_true", help="真实问答样例和独立计时账号")
    args = parser.parse_args()
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if not (dist / "index.html").is_file():
        raise RuntimeError("请先在 frontend 中执行 npm run build")
    password = secrets.token_hex(5)
    with isolated_app() as app:
        app.testing = False

        @app.get("/")
        def index():
            return send_from_directory(dist, "index.html")

        @app.get("/assets/<path:name>")
        def assets(name):
            return send_from_directory(dist / "assets", name)

        @app.get("/favicon.svg")
        def icon():
            return send_from_directory(dist, "favicon.svg")

        last_request = monotonic()

        @app.before_request
        def record_request():
            nonlocal last_request
            last_request = monotonic()

        if args.acceptance:
            bench_password = secrets.token_hex(6)
            seed_benchmark(app, bench_password)
        if args.qa or args.acceptance:
            seed_qa(app, password)
        else:
            seed(app, password)
        with make_server("127.0.0.1", 0, app, threaded=True) as server:
            print(f"http://127.0.0.1:{server.server_port}/  demo  {password}", flush=True)
            if args.acceptance:
                print(f"bench  {bench_password}", flush=True)
            print(f"Swagger UI  http://127.0.0.1:{server.server_port}/api/docs", flush=True)
            print("闲置两小时自动退出。停止时丢弃所有验收数据。", flush=True)
            # 在 Windows 上定期返回 Python，空闲时按 Ctrl+C 也能进入清理逻辑。
            server.timeout = 1
            last_request = monotonic()

            try:
                while monotonic() - last_request < 7200:
                    server.handle_request()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
