"""验证前端依赖的输入、输出和错误格式。全部数据仅写入临时实例。"""
import os
import unittest
from datetime import date, datetime
from secrets import token_hex
from unittest.mock import patch

from flask_jwt_extended import create_access_token
from werkzeug.security import generate_password_hash

from app import db, embedding_jobs, ollama
from app.models import User
from app.schemas.qa import AnswerSchema
from app.schemas.tasks import CreateTask, EditTask
from tests.isolated_app import isolated_app


class SchemaTests(unittest.TestCase):
    def test_load_date_omitted_and_null(self):
        task = CreateTask().load({"title": "  排版  ", "due_date": "2028-02-29"})
        self.assertEqual(task, {"title": "排版", "due_date": date(2028, 2, 29), "source_chunk_ids": []})
        self.assertEqual(EditTask().load({"completed": False}), {"completed": False})
        self.assertEqual(EditTask().load({"due_date": None}), {"due_date": None})

    def test_nested_answer_only_dumps_declared_fields(self):
        row = {"chunk_id": 7, "embedding": [1], "user_id": 8, "model_digest": "private"}
        result = AnswerSchema().dump({
            "prompt": "private", "citations": [row], "candidates": [row],
            "timing_ms": {"generate": 1, "debug": True},
            "applied_preferences": {"answer_order": "tasks_first", "user_id": 8},
        })
        self.assertEqual(result, {
            "citations": [{"chunk_id": 7}], "candidates": [{"chunk_id": 7}],
            "timing_ms": {"generate": 1}, "applied_preferences": {"answer_order": "tasks_first"},
        })


class SchemaApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app(development=True))
        cls.password = " " + token_hex(10) + " "
        cls.password_hash = generate_password_hash(cls.password)

    def setUp(self):
        self.client = self.app.test_client()
        self.name = token_hex(6)
        with self.app.app_context():
            user = User(username=self.name, password_hash=self.password_hash)
            db.session.add(user)
            db.session.commit()
            self.uid = user.id
            self.headers = {"Authorization": "Bearer " + create_access_token(identity=str(user.id))}

    def call(self, method, path, payload=None, status=200):
        response = self.client.open("/api/" + path, method=method, json=payload, headers=self.headers)
        self.assertEqual(response.status_code, status, response.json)
        self.assertEqual(set(response.json), {"code", "message", "data"})
        self.assertEqual(response.json["code"], 0 if status < 400 else status)
        if status >= 400:
            self.assertIsNone(response.json["data"])
            self.assertRegex(response.json["message"], r"[\u4e00-\u9fff]")
            self.assertNotIn("private", response.json["message"])
        return response.json["data"]

    def test_auth_password_spaces_and_user_fields(self):
        payload = {"username": "  " + self.name, "password": self.password}
        self.call("POST", "auth/login", payload | {"password": self.password.strip()}, 401)
        self.call("POST", "auth/login", payload | {"role": "private"}, 400)
        data = self.call("POST", "auth/login", payload)
        self.assertEqual(set(data), {"access_token", "user"})
        self.assertEqual(data["user"], {"id": self.uid, "username": self.name})
        self.headers = {"Authorization": "Bearer " + data["access_token"]}
        self.assertEqual(self.call("GET", "auth/me"), data["user"])

    def test_bad_json_and_jwt_priority(self):
        for path in ("auth/login", "tasks", "documents", "memories", "search/semantic", "qa"):
            with self.subTest(path=path):
                self.call("POST", path, ["private"], 400)
                response = self.client.post("/api/" + path, data="{", content_type="application/json",
                                            headers=self.headers | {"Origin": "http://localhost:5173"})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json, {"code": 400, "message": "请提交 JSON 对象", "data": None})
                self.assertEqual(response.headers["Access-Control-Allow-Origin"], "http://localhost:5173")
                if path != "auth/login":
                    self.assertEqual(self.client.post("/api/" + path, json=[]).status_code, 401)

    def test_task_invalid_input_never_writes(self):
        for extra in ({"title": " "}, {"title": "字" * 201}, {"title": "a\x00"},
                      {"due_date": "2025-02-29"}, {"due_date": 20270101}, {"due_date": []},
                      {"user_id": 3}, {"completed": True}, {"source_chunk_ids": None},
                      *({"source_chunk_ids": [i]} for i in (True, "1", 1.0, 0, 2147483648, None, {}))):
            with self.subTest(extra=extra):
                self.call("POST", "tasks", {"title": "private"} | extra, 400)
        self.assertEqual(self.call("GET", "tasks"), {"items": [], "total": 0})

    def test_task_partial_edit_filters_stats_and_delete(self):
        task = self.call("POST", "tasks", {"title": "  排版 ", "due_date": "2028-02-29"}, 201)
        path = f"tasks/{task['id']}"
        self.assertEqual(task, {"id": task["id"], "title": "排版", "completed": False, "due_date": "2028-02-29"})
        for invalid in [{}, {"user_id": 4}, *({"completed": b} for b in (0, 1, "false", None, []))]:
            self.call("PUT", path, invalid, 400)
        self.assertEqual(self.call("GET", "tasks?completed=false&q=排版"), {"total": 1, "items": [task]})
        done = self.call("PUT", path, {"completed": True})
        self.assertEqual(done, task | {"completed": True})
        self.assertEqual(self.call("GET", "tasks?completed=false")["total"], 0)
        self.assertEqual(self.call("GET", "stats/tasks"),
                         {"total": 1, "pending": 0, "completed": 1, "completion_rate": 100})
        self.assertEqual(self.call("PUT", path, {"due_date": None}), done | {"due_date": None})
        self.assertEqual(self.call("DELETE", path), {"id": task["id"]})

    def test_page_and_filter_rules(self):
        for path in ("tasks", "documents", "search?q=x", "memories"):
            for query in ("page_size=101", "page=0", "page=1&page=2", "page=1_0",
                          "page=2147483648", "page=１", "private=1"):
                with self.subTest(path=path, query=query):
                    self.call("GET", path + ("&" if "?" in path else "?") + query, status=400)
        for path in ("search", "search?q=+", "documents?q=%00", "tasks?q=%00",
                     "tasks?completed=1", "tasks?completed=true&completed=false"):
            self.call("GET", path, status=400)

    def test_document_body_and_source_contract(self):
        body = "  原文\r\n\r\n第二段  "
        payload = {"title": "  要求 ", "body": body}
        for extra in ({"body": "  "}, {"body": "private\ud800"}, {"title": "\x00"}, {"id": 1}):
            self.call("POST", "documents", payload | extra, 400)
        doc = self.call("POST", "documents", payload, 201)
        self.assertEqual(doc["chunk_count"], 2)
        path = f"documents/{doc['id']}"
        self.call("PUT", path, payload | {"user_id": 8}, 400)
        detail = self.call("GET", path)
        self.assertEqual(detail["body"], body)
        self.assertEqual(detail["title"], "要求")
        self.assertIsNotNone(datetime.fromisoformat(detail["updated_at"]).tzinfo)
        row = self.call("GET", "documents")["items"][0]
        self.assertEqual(set(row), {"id", "title", "match_position", "updated_at"})
        self.assertIsNone(row["match_position"])
        self.assertEqual(self.call("GET", "documents?q=第二段")["items"][0]["match_position"], 2)
        hit = self.call("GET", "search?q=第二段")["items"][0]
        self.assertEqual(set(hit), {"chunk_id", "document_id", "document_title", "position", "content"})
        task = self.call("POST", "tasks", {"title": "原任务"}, 201)
        task_path = f"tasks/{task['id']}"
        added = self.call("POST", task_path + "/sources",
                          {"title": "忽略", "source_chunk_ids": [hit["chunk_id"]]}, 201)
        self.assertEqual(added, {"task_id": task["id"], "added_count": 1})
        self.assertEqual(self.call("GET", task_path)["title"], "原任务")

    def test_invalid_queries_do_not_start_model(self):
        with patch("app.ollama.model_digest") as digest:
            self.call("POST", "qa", {"query": "private", "top_k": 1}, 400)
            self.call("POST", "qa", {"query": "\ud800"}, 400)
            self.call("POST", "search/semantic", {"query": "private", "top_k": 1.0}, 400)
            digest.assert_not_called()

    @unittest.skipUnless(os.getenv("TEST_OLLAMA") == "1", "设置 TEST_OLLAMA=1 启用本机模型")
    def test_real_qa_citation_to_task(self):
        body = "课程设计报告的摘要应控制在100～200字之间。"
        doc = self.call("POST", "documents", {"title": "报告要求", "body": body}, 201)
        with self.app.app_context():
            self.assertEqual(embedding_jobs.fill_missing(self.uid, ollama.model_digest()).saved, 1)
        self.call("POST", "memories", {"preference_key": "answer_detail", "value": "brief"}, 201)
        query = {"query": "  报告摘要应写多少字？  "}
        result = self.call("POST", "search/semantic", query)
        answer = self.call("POST", "qa", query)
        self.assertEqual(answer["status"], "answered")
        self.assertRegex(answer["answer"], r"100\s*[～~到至]\s*200\s*字")
        self.assertEqual(answer["applied_preferences"], {"answer_detail": "brief"})
        self.assertEqual(answer["candidates"], [])
        self.assertEqual(set(answer["timing_ms"]), {"prepare", "retrieve", "generate"})
        citation, = answer["citations"]
        self.assertEqual(citation["chunk_id"], result["items"][0]["chunk_id"])
        self.assertEqual((citation["document_id"], citation["content"]), (doc["id"], body))
        task = self.call("POST", "tasks", {"title": "写摘要", "source_chunk_ids": [citation["chunk_id"]]}, 201)
        source, = self.call("GET", f"tasks/{task['id']}")["sources"]
        self.assertEqual((source["chunk_id"], source["available"]), (citation["chunk_id"], True))
