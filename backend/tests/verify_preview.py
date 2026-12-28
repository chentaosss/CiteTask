"""在临时 SQL 预览中验证真实 HTTP 请求，不保存账号密码或令牌。"""
import json
from threading import Thread
from time import monotonic, sleep
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def verify(server, process, port, demo, guest, no_model):
    ui = f"http://127.0.0.1:{port}"
    origin = f"http://127.0.0.1:{server.server_port}"
    api = origin + "/api/"
    http = build_opener(ProxyHandler({}))
    deadline = monotonic() + 35
    while True:
        require(process.poll() is None, "Vite 已退出，请检查端口及依赖")
        try:
            with http.open(ui, timeout=2) as r:
                require(b"/src/main.ts" in r.read(), "未加载项目入口")
            with http.open(ui + "/src/main.ts", timeout=8) as r:
                require(origin.encode() in r.read(), "前端未指向本次临时 API")
            break
        except (URLError, TimeoutError):
            if monotonic() > deadline:
                raise RuntimeError("等待 Vite 超时")
            sleep(0.25)

    def call(path, body=None, token=None):
        headers = {"Origin": ui}
        payload = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body).encode()
        if token:
            headers["Authorization"] = "Bearer " + token
        with http.open(Request(api + path, payload, headers), timeout=180) as response:
            require(response.headers.get("Access-Control-Allow-Origin") == ui, "跨域响应不匹配")
            return json.load(response)["data"]

    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        with http.open(api + "docs", timeout=10) as response:
            require(b"swagger" in response.read().lower(), "接口文档未加载")
        with http.open(api + "openapi.json", timeout=10) as response:
            require("/api/qa" in json.load(response)["paths"], "缺少问答接口")
        for user, password, n, tasks in (("demo", demo, 6, 4), ("guest", guest, 0, 0)):
            token = call("auth/login", dict(username=user, password=password))["access_token"]
            require(call("documents", token=token)["total"] == n, "资料数不符")
            require(call("stats/tasks", token=token)["total"] == tasks, "任务数不符")
            hits = call("search?" + urlencode({"q": "摘要"}), token=token)
            require(bool(hits["total"]) == bool(n), "关键词检索范围异常")
            if not no_model:
                data = call("qa", {"query": "概要的篇幅有限制吗？"}, token)
                if n:
                    require(data["status"] == "answered" and data["ready"] == 30
                            and all(t in data["answer"] for t in ("100", "200"))
                            and any(c["document_title"] == "报告要求" and c["position"] == 2
                                    for c in data["citations"]), "摘要问答或证据有误")
                else:
                    require(data["status"] == "empty" and not data["citations"], "空账号隔离失败")
        print("PASS: SQL / Vite / Flask / Swagger / demo / guest / search"
              + ("" if no_model else " / local QA / citations"), flush=True)
    finally:
        server.shutdown()
        worker.join()
