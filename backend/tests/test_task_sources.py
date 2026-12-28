"""在 backend 下运行 python -m unittest tests.test_task_sources -v。"""
import unittest
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex

from flask_jwt_extended import create_access_token
from sqlalchemy import text

from app import db
from tests.isolated_app import isolated_app


class TaskSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cluster = isolated_app()
        cls.app = cluster.__enter__()
        cls.addClassCleanup(cluster.__exit__, None, None, None)

    def account(self):
        with self.app.app_context():
            user_id = db.session.execute(text(
                "insert into users(username, password_hash) values (:name, 'unused') returning id"
            ), {"name": token_hex(6)}).scalar_one()
            db.session.commit()
            return {"Authorization": "Bearer " + create_access_token(identity=str(user_id))}

    def call(self, method, path, body=None, status=200, headers=None):
        result = self.app.test_client().open(
            "/api/" + path, method=method, headers=self.a if headers is None else headers, json=body
        )
        self.assertEqual(result.status_code, status, result.json)
        return result.json["data"]

    def doc(self, title, body, headers=None):
        result = self.call("POST", "documents", dict(title=title, body=body), 201, headers)
        path = "documents/" + str(result["id"])
        return path, [c["id"] for c in self.call("GET", path, headers=headers)["chunks"]]

    def task(self, *ids):
        data = self.call("POST", "tasks", dict(title="报告", source_chunk_ids=ids), 201)
        return "tasks/" + str(data["id"])

    def setUp(self):
        self.a, self.b = self.account(), self.account()
        self.body = "甲" * 120 + "\n\n提交规范"
        self.path, (self.x, self.y) = self.doc("要求", self.body)
        _, (self.z,) = self.doc("附件", "格式")

    def test_plain_and_multiple_sources(self):
        task = self.task()
        self.assertEqual(self.call("GET", task)["sources"], [])
        self.call("POST", task + "/sources", dict(source_chunk_ids=[self.z, self.x]), 201)
        sources = self.call("GET", task)["sources"]
        self.assertEqual([s["chunk_id"] for s in sources], [self.z, self.x])
        self.assertEqual(sources[1]["content_preview"], "甲" * 100)

    def test_ownership_and_atomicity(self):
        _, (other,) = self.doc("私有资料", "仅另一用户可见", self.b)
        task = self.task(self.x)
        sources = self.call("GET", task)["sources"]
        self.call("GET", task, status=401, headers={})
        self.call("GET", task, status=404, headers=self.b)
        self.call("POST", task + "/sources", dict(source_chunk_ids=[other]), 404, self.b)
        self.call("DELETE", task + "/sources/" + str(sources[0]["id"]), status=404, headers=self.b)
        for invalid in (other, 2147483647):
            payload = dict(title="不得部分写入", source_chunk_ids=[self.y, invalid])
            self.call("POST", "tasks", payload, 404)
            self.call("POST", task + "/sources", payload, 404)
        self.assertEqual(self.call("GET", "tasks")["total"], 1)
        self.assertEqual(self.call("GET", task)["sources"], sources)

    def test_invalid_or_duplicate_batch(self):
        task = self.task(self.x)
        for ids, code in [([], 400), ([True], 400), ([self.y, self.y], 400),
                          ([self.x, self.y], 409), ("1", 400)]:
            self.call("POST", task + "/sources", dict(source_chunk_ids=ids), code)
        self.assertEqual(len(self.call("GET", task)["sources"]), 1)

    def test_snapshot_rewrite_and_delete(self):
        task = self.task(self.x, self.y, self.z)
        rename = self.call("PUT", self.path, dict(title="新标题", body=self.body))
        self.assertFalse(rename["chunks_replaced"])
        self.assertEqual(self.call("GET", task)["sources"][0]["document_title"], "新标题")
        update = self.call("PUT", self.path, dict(title="新标题", body="新第一段"))
        self.assertTrue(update["chunks_replaced"])
        first, second, valid = self.call("GET", task)["sources"]
        for index, old in enumerate([first, second], 1):
            self.assertFalse(old["available"])
            self.assertEqual((old["chunk_id"], old["document_id"], old["content_preview"]), (None,) * 3)
            self.assertEqual((old["document_title"], old["chunk_position"]), ("要求", index))
        self.assertEqual(valid["chunk_id"], self.z)
        new = self.call("GET", self.path)["chunks"][0]["id"]
        self.assertNotEqual(new, self.x)
        self.call("POST", task + "/sources", dict(source_chunk_ids=[new]), 201)
        self.call("DELETE", self.path)
        self.assertFalse(self.call("GET", task)["sources"][-1]["available"])
        self.call("DELETE", task + "/sources/" + str(first["id"]))
        self.assertEqual(len(self.call("GET", task)["sources"]), 3)

    def test_unlink_and_cascade(self):
        one, two = self.task(self.x), self.task(self.x)
        source_id = self.call("GET", one)["sources"][0]["id"]
        self.call("DELETE", f"{two}/sources/{source_id}", status=404)
        self.call("DELETE", f"{one}/sources/{source_id}")
        self.assertEqual(self.call("GET", one)["sources"], [])
        self.assertEqual(self.call("GET", two)["sources"][0]["chunk_id"], self.x)
        self.call("DELETE", two)
        with self.app.app_context():
            count = db.session.execute(text("select count(*) from task_sources where chunk_id=:x"),
                                       {"x": self.x}).scalar_one()
            self.assertEqual(count, 0)
        self.assertEqual(self.call("GET", self.path)["chunks"][0]["id"], self.x)

    def test_concurrent_append(self):
        task = self.task()
        def append(_):
            response = self.app.test_client().post("/api/" + task + "/sources", headers=self.a,
                                                   json={"source_chunk_ids": [self.x, self.z]})
            return response.status_code
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(append, range(2))), [201, 409])
        self.assertEqual(len(self.call("GET", task)["sources"]), 2)
