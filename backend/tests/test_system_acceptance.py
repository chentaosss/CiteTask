"""按用户操作顺序跨模块验收，仅在隔离的临时 PostgreSQL 运行。"""
import os
import secrets
import unittest
from datetime import timedelta
from unittest.mock import patch

from flask_jwt_extended import create_access_token
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import check_password_hash

from app import create_app, db, ollama
from app.models import User
from tests.isolated_app import isolated_app
from tests.preview_sources import seed_qa


class SystemAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        self.password = secrets.token_hex(10)
        self.username, self.owner = self.new_user()

    def call(self, method, path, body=None, status=200, headers=None):
        res = self.client.open("/api/" + path, method=method, json=body,
                               headers=self.owner if headers is None else headers)
        self.assertEqual(res.status_code, status, (path, res.json.get("message")))
        return res.json["data"]

    def login(self, name):
        data = self.call("POST", "auth/login", dict(username=name, password=self.password), headers={})
        return {"Authorization": "Bearer " + data["access_token"]}

    def new_user(self):
        name = secrets.token_hex(6)
        result = self.app.test_cli_runner().invoke(
            args=["create-user", name], input=(self.password + "\n") * 2)
        self.assertEqual(result.exit_code, 0, result.exception)
        return name, self.login(name)

    def test_auth_and_two_accounts(self):
        other_name, other = self.new_user()
        self.call("POST", "auth/login", dict(username=self.username, password="wrong"), 401)
        with self.app.app_context():
            hashes = db.session.scalars(db.select(User.password_hash).where(
                User.username.in_([self.username, other_name]))).all()
            self.assertEqual(len(set(hashes)), 2)
            self.assertTrue(all(check_password_hash(h, self.password) for h in hashes))
            expired = create_access_token(identity=str(self.call("GET", "auth/me")["id"]),
                                          expires_delta=timedelta(minutes=-1))
        for path in ("documents", "tasks", "stats/tasks", "memories", "search?q=摘要"):
            for headers in ({}, {"Authorization": "Bearer " + expired}):
                self.call("GET", path, status=401, headers=headers)
        doc = self.call("POST", "documents", dict(title="私有", body="摘要要求"), 201)
        key = self.call("GET", f"documents/{doc['id']}")["chunks"][0]["id"]
        task = self.call("POST", "tasks", dict(title="撰写摘要", source_chunk_ids=[key]), 201)
        pref = self.call("POST", "memories", dict(preference_key="answer_order", value="tasks_first"), 201)
        for path, row in (("documents", doc), ("tasks", task), ("memories", pref)):
            self.call("GET", f"{path}/{row['id']}", status=404, headers=other)
            self.call("DELETE", f"{path}/{row['id']}", status=404, headers=other)
            self.assertEqual(self.call("GET", path, headers=other)["total"], 0)
            self.assertEqual(self.call("GET", path)["total"], 1)
        self.call("POST", "tasks", dict(title="误绑", source_chunk_ids=[key]), 404, other)
        self.assertEqual(self.call("GET", "search?q=摘要", headers=other)["total"], 0)
        self.assertEqual(self.call("GET", "stats/tasks", headers=other),
                         dict(total=0, completed=0, pending=0, completion_rate=0))

    def test_model_outage_to_keyword_task_and_progress(self):
        doc = self.call("POST", "documents", dict(title="规范", body="封面\n\n摘要100～200字"), 201)
        with patch("app.ollama.model_digest", side_effect=ollama.EmbeddingError("模拟离线")):
            self.call("POST", "qa", dict(query="摘要写多少字？"), 503)
            hit, = self.call("GET", "search?q=摘要")["items"]
            self.assertEqual((hit["document_id"], hit["position"]), (doc["id"], 2))
            task = self.call("POST", "tasks", dict(title="撰写摘要", source_chunk_ids=[hit["chunk_id"]]), 201)
            path = f"tasks/{task['id']}"
            self.call("PUT", path, dict(title="校对摘要", due_date="2027-01-01"))
            for _ in range(2):
                self.call("PUT", path, dict(completed=True))
                self.assertEqual(self.call("GET", "stats/tasks"),
                                 dict(total=1, completed=1, pending=0, completion_rate=100))
            row, = self.call("GET", "tasks?q=校对&completed=true")["items"]
            self.assertEqual((row["id"], row["due_date"]), (task["id"], "2027-01-01"))
            self.call("DELETE", path)
            self.assertEqual(self.call("GET", "stats/tasks")["completion_rate"], 0)

    def test_failed_replacement_preserves_sources_then_true_replacement_invalidates(self):
        doc = self.call("POST", "documents", dict(title="旧版", body="封面\n\n旧摘要"), 201)
        path = f"documents/{doc['id']}"
        before = self.call("GET", path)
        ids = [c["id"] for c in before["chunks"]]
        tasks = [self.call("POST", "tasks", dict(title=name, source_chunk_ids=ids), 201)
                 for name in ("撰写", "校对")]
        replacement = dict(title="新版", body="封面\n\n新摘要")
        # 已执行旧片段 DELETE，在写入新片段前强制失败，检验级联变更也回滚。
        with patch("app.documents.add_chunks", side_effect=SQLAlchemyError("模拟分段写入失败")):
            self.call("PUT", path, replacement, 500)
        self.assertEqual(self.call("GET", path), before)
        for task in tasks:
            sources = self.call("GET", f"tasks/{task['id']}")["sources"]
            self.assertEqual([s["chunk_id"] for s in sources], ids)
        self.call("PUT", path, replacement)
        self.assertEqual(self.call("GET", "search?q=旧摘要")["total"], 0)
        new_id = self.call("GET", path)["chunks"][1]["id"]
        self.assertNotIn(new_id, ids)
        self.call("POST", "tasks", dict(title="过期引用", source_chunk_ids=[new_id, ids[1]]), 404)
        for task in tasks:
            task_path = f"tasks/{task['id']}"
            sources = self.call("GET", task_path)["sources"]
            self.assertEqual([(s["available"], s["chunk_id"], s["chunk_position"]) for s in sources],
                             [(False, None, 1), (False, None, 2)])
            self.call("PUT", task_path, dict(completed=True))
        self.assertEqual(self.call("GET", "stats/tasks"),
                         dict(total=2, completed=2, pending=0, completion_rate=100))

    @unittest.skipUnless(os.getenv("TEST_OLLAMA") == "1", "需要本机嵌入和生成模型")
    def test_relogin_in_new_app_real_retrieval_and_citation(self):
        with patch.dict(self.app.config, AUTO_EMBED=False):
            seed_qa(self.app, self.password)
        empty = self.owner
        self.owner = self.login("demo")
        self.call("POST", "memories", dict(preference_key="answer_order", value="tasks_first"), 201)
        query = dict(query="概要的篇幅有限制吗？")
        self.assertEqual(self.call("POST", "search/semantic", query, headers=empty)["items"], [])
        self.assertEqual(self.call("POST", "qa", query, headers=empty)["status"], "empty")
        # 不复用原客户端、令牌、连接池或应用内对象，重新连接同一临时库。
        restarted = create_app({key: self.app.config[key] for key in (
            "SQLALCHEMY_DATABASE_URI", "JWT_SECRET_KEY", "TESTING", "AUTO_EMBED", "APP_MODE")})
        with restarted.app_context():
            self.addCleanup(db.engine.dispose)
        self.addCleanup(restarted.extensions["embedding_pool"].shutdown)
        self.client = restarted.test_client()
        self.owner = self.login("demo")
        top = self.call("POST", "search/semantic", dict(**query, top_k=5))
        self.assertEqual((top["ready"], top["total"], len(top["items"])), (30, 30, 5))
        ranking = [(hit["document_title"], hit["position"]) for hit in top["items"]]
        self.assertIn(("报告要求", 2), ranking)
        answer = self.call("POST", "qa", query)
        self.assertEqual(answer["applied_preferences"], {"answer_order": "tasks_first"})
        self.assertTrue(answer["answer"].startswith("待办"))
        self.assertIn("100～200字", answer["answer"])
        citation, = answer["citations"]
        self.assertEqual(citation["chunk_id"], top["items"][ranking.index(("报告要求", 2))]["chunk_id"])
        print("UC4 Top5", ranking, "QA ms", answer["timing_ms"], flush=True)
        task = self.call("POST", "tasks", dict(title="撰写摘要", source_chunk_ids=[citation["chunk_id"]]), 201)
        self.call("PUT", f"tasks/{task['id']}", dict(completed=True))
        self.assertEqual(self.call("GET", "stats/tasks"),
                         dict(total=2, completed=1, pending=1, completion_rate=50))
        with patch("app.ollama.chat", side_effect=ollama.GenerationError("模拟生成服务离线")):
            failure = self.call("POST", "qa", query)
        self.assertEqual(failure["status"], "generation_failed")
        self.assertEqual((failure["answer"], failure["citations"]), (None, []))
        self.assertIn(citation["chunk_id"], [hit["chunk_id"] for hit in failure["candidates"]])
