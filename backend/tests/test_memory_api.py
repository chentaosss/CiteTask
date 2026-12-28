"""第 79 步。用 Flask 测试客户端访问真实路由和临时 PostgreSQL。"""
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from secrets import token_hex
from threading import Barrier
from unittest.mock import patch

from flask_jwt_extended import create_access_token
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash

from app import db
from app.memories import enabled_preferences
from app.models import User
from tests.isolated_app import isolated_app

BASE = "/api/memories"
ORDER = {"preference_key": "answer_order", "value": "tasks_first"}
DETAIL = {"preference_key": "answer_detail", "value": "brief"}


class MemoryApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())
        cls.password = token_hex(12)
        cls.password_hash = generate_password_hash(cls.password)

    def setUp(self):
        self.username = token_hex(6)
        with self.app.app_context():
            user = User(username=self.username, password_hash=self.password_hash)
            db.session.add(user)
            db.session.flush()
            self.uid = user.id
            self.headers = self.token(str(user.id))
            db.session.commit()

    def token(self, identity, **kwargs):
        return {"Authorization": "Bearer " + create_access_token(identity=identity, **kwargs)}

    def login(self):
        response = self.app.test_client().post(
            "/api/auth/login", json={"username": self.username, "password": self.password},
        )
        self.assertEqual(response.status_code, 200)
        return {"Authorization": "Bearer " + response.json["data"]["access_token"]}

    def call(self, method, path="", body=None, status=200, headers=None):
        response = self.app.test_client().open(
            BASE + path, method=method, json=body,
            headers=self.headers if headers is None else headers,
        )
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        obj = response.json
        self.assertEqual(set(obj), {"code", "message", "data"})
        self.assertTrue(obj["message"])
        self.assertEqual(obj["code"], status if status >= 400 else 0)
        if status >= 400:
            self.assertIsNone(obj["data"])
            return obj["message"]
        return obj["data"]

    def create(self, body=ORDER):
        return self.call("POST", body=body, status=201)

    def assert_enabled(self, expected):
        with self.app.app_context():
            self.assertEqual(enabled_preferences(self.uid), expected)

    def test_login_manage_relogin_delete_and_recreate(self):
        self.headers = self.login()
        self.assertEqual(self.call("GET"), {"items": [], "total": 0})
        row = self.create()
        self.assertEqual(set(row), {"id", "preference_key", "value", "enabled",
                                    "created_at", "updated_at"})
        self.assertIs(row["enabled"], True)
        self.assertEqual(row["created_at"], row["updated_at"])
        self.assertIsNotNone(datetime.fromisoformat(row["created_at"]).tzinfo)
        path = f"/{row['id']}"
        new_headers = self.login()
        self.assertNotEqual(new_headers, self.headers)
        self.headers = new_headers
        self.assertEqual(self.call("GET", path), row)
        self.assert_enabled({"answer_order": "tasks_first"})

        off = self.call("PUT", path, {"enabled": False})
        self.assertIs(off["enabled"], False)
        self.assertEqual(self.call("PUT", path, {"enabled": False}), off)
        edited = self.call("PUT", path, {"value": "conclusion_first"})
        self.assertIs(edited["enabled"], False)
        self.assertEqual(edited["created_at"], row["created_at"])
        self.assertGreater(datetime.fromisoformat(edited["updated_at"]),
                           datetime.fromisoformat(row["created_at"]))
        self.assert_enabled({})
        self.call("PUT", path, {"enabled": True})
        self.assert_enabled({"answer_order": "conclusion_first"})
        self.assertEqual(self.call("DELETE", path), {"id": row["id"]})
        self.assert_enabled({})
        self.call("GET", path, status=404)
        self.call("DELETE", path, status=404)
        self.assertNotEqual(self.create()["id"], row["id"])

    def test_pagination_and_enabled_filter(self):
        order = self.create()
        detail = self.create(DETAIL)
        off = self.call("PUT", f"/{detail['id']}", {"value": "expanded", "enabled": False})
        self.assertEqual(off["value"], "expanded")
        self.assertEqual(self.call("GET"), {"items": [off, order], "total": 2})
        for page, items in enumerate(([off], [order], []), start=1):
            self.assertEqual(self.call("GET", f"?page={page}&page_size=1"),
                             {"items": items, "total": 2})
        self.assertEqual(self.call("GET", "?enabled=false"), {"items": [off], "total": 1})
        self.assertEqual(self.call("GET", "?enabled=true"), {"items": [order], "total": 1})
        self.assert_enabled({"answer_order": "tasks_first"})

    def test_bad_query_and_id(self):
        for query in ("page=0", "page=x", "page=2147483648", "page_size=101", "page_size=-1",
                      "enabled=0", "enabled=", "enabled=true&enabled=false", "user_id=1"):
            with self.subTest(query=query):
                self.call("GET", "?" + query, status=400)
        for raw in ("0", "-1", "abc", "2147483648", "9" * 200):
            self.call("GET", "/" + raw, status=404)

    def test_reject_invalid_create_and_edits_atomically(self):
        for body in (None, [], {}, {"value": "brief"}, ORDER | {"user_id": self.uid},
                     ORDER | {"enabled": False}, ORDER | {"preference_key": []},
                     ORDER | {"preference_key": "ANSWER_ORDER"}, ORDER | {"value": "brief"},
                     ORDER | {"value": "摘要改成300字"}, ORDER | {"value": {}}):
            with self.subTest(create=body):
                self.call("POST", body=body, status=400)
        response = self.app.test_client().post(BASE, headers=self.headers, data="{",
                                               content_type="application/json")
        self.assertEqual((response.status_code, response.json["code"]), (400, 400))
        self.assertEqual(self.call("GET")["total"], 0)
        row = self.create()
        path = f"/{row['id']}"
        for body in (None, [], {}, {"id": 1}, {"preference_key": "answer_detail"},
                     {"user_id": 2}, {"value": None}, {"value": []}, {"enabled": "false"},
                     {"enabled": 0}, {"enabled": None}, {"enabled": False, "value": "brief"},
                     {"value": "conclusion_first", "enabled": 1}):
            with self.subTest(edit=body):
                self.call("PUT", path, body, 400)
        self.assertEqual(self.call("GET", path), row)

    def test_duplicate_create_preserves_enabled_and_disabled_records(self):
        row = self.create()
        path = f"/{row['id']}"
        for enabled in (True, False):
            saved = self.call("PUT", path, {"enabled": enabled})
            self.call("POST", body=ORDER | {"value": "conclusion_first"}, status=409)
            self.assertEqual(self.call("GET"), {"items": [saved], "total": 1})

    def test_concurrent_create_returns_one_conflict(self):
        start = Barrier(2, timeout=5)

        def submit(value):
            start.wait()
            return self.app.test_client().post(BASE, headers=self.headers, json=ORDER | {"value": value})

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(submit, ["tasks_first", "conclusion_first"]))
        created, conflict = sorted(replies, key=lambda r: r.status_code)
        self.assertEqual((created.status_code, conflict.status_code), (201, 409))
        self.assertEqual(conflict.json["code"], 409)
        self.assertEqual(self.call("GET"), {"items": [created.json["data"]], "total": 1})

    def test_concurrent_edits_keep_both_fields(self):
        row = self.create()
        path = f"/{row['id']}"
        start = Barrier(2, timeout=5)

        def submit(body):
            start.wait()
            self.call("PUT", path, body)

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(submit, [{"value": "conclusion_first"}, {"enabled": False}]))
        saved = self.call("GET", path)
        self.assertEqual((saved["value"], saved["enabled"]), ("conclusion_first", False))
        self.assert_enabled({})

    def test_owner_isolation_and_indistinguishable_missing_id(self):
        row = self.create()
        with self.app.app_context():
            b = User(username=token_hex(6), password_hash=self.password_hash)
            db.session.add(b)
            db.session.flush()
            headers = self.token(str(b.id))
            db.session.commit()
        self.assertEqual(self.call("GET", headers=headers)["total"], 0)
        other = self.call("POST", "", ORDER | {"value": "conclusion_first"}, 201, headers)
        for method, body in [("GET", None), ("PUT", {"enabled": False}),
                             ("PUT", {"value": "conclusion_first"}), ("DELETE", None)]:
            missing = self.call(method, "/2147483647", body, 404, headers)
            denied = self.call(method, f"/{row['id']}", body, 404, headers)
            self.assertEqual(denied, missing)
        self.assertEqual(self.call("GET"), {"items": [row], "total": 1})
        self.assertEqual(self.call("GET", headers=headers), {"items": [other], "total": 1})

    def test_missing_expired_invalid_and_deleted_user(self):
        with self.app.app_context():
            expired = self.token(str(self.uid), expires_delta=timedelta(seconds=-60))
            invalid = self.token("bad-id")
        for method, path in [("GET", ""), ("POST", ""), ("GET", "/1"),
                             ("PUT", "/1"), ("DELETE", "/1")]:
            self.call(method, path, status=401, headers={})
        for headers in (expired, invalid, {"Authorization": "Bearer bad"}):
            self.call("GET", status=401, headers=headers)
        with self.app.app_context():
            db.session.delete(db.session.get(User, self.uid))
            db.session.commit()
        self.call("GET", status=401)
        self.call("POST", body=ORDER, status=401)

    def test_commit_failure_rolls_back_all_writes(self):
        row = self.create()
        path = f"/{row['id']}"
        for method, url, body in [("POST", "", DETAIL), ("PUT", path, {"enabled": False}),
                                  ("DELETE", path, None)]:
            # 迁移会重配日志处理器，直接检查记录错误时传递的参数。
            with patch.object(self.app.logger, "error") as log_error, patch.object(
                db.session, "commit", side_effect=SQLAlchemyError("private-detail"),
            ):
                message = self.call(method, url, body, 500)
            self.assertNotIn("private-detail", message)
            log_error.assert_called_once()
            self.assertNotIn("private-detail", str(log_error.call_args))
            self.assertEqual(self.call("GET"), {"items": [row], "total": 1})
