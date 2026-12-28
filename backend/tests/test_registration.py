"""注册、重复提交和个人工作区隔离。只运行在一次性 PostgreSQL 实例。"""
import unittest
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Barrier
from unittest.mock import patch

from werkzeug.security import check_password_hash

from app import db
from app.models import User
from tests.isolated_app import isolated_app


class RegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app(development=True, sql_install=True))

    def setUp(self):
        self.client = self.app.test_client()
        self.name = "同学" + token_hex(4)
        self.password = " " + token_hex(8) + " "
        self.payload = {"username": self.name, "password": self.password}

    def register(self, **values):
        return self.client.post("/api/auth/register", json=self.payload | values,
                                headers={"Origin": "http://127.0.0.1:5173"})

    def test_register_token_hash_and_relogin(self):
        result = self.register(username=" " + self.name + " ")
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.headers["Access-Control-Allow-Origin"], "http://127.0.0.1:5173")
        data = result.json["data"]
        self.assertEqual(set(data), {"access_token", "user"})
        self.assertEqual(set(data["user"]), {"id", "username"})
        self.assertEqual(data["user"]["username"], self.name)
        with self.app.app_context():
            user = db.session.get(User, data["user"]["id"])
            self.assertNotEqual(user.password_hash, self.password)
            self.assertTrue(check_password_hash(user.password_hash, self.password))
        headers = {"Authorization": "Bearer " + data["access_token"]}
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).json["data"], data["user"])
        self.assertEqual(self.client.post("/api/auth/login", json=self.payload).json["data"]["user"],
                         data["user"])
        wrong = self.payload | {"password": self.password.strip()}
        self.assertEqual(self.client.post("/api/auth/login", json=wrong).status_code, 401)

    def test_validation_and_boundaries(self):
        for invalid in ({"username": "  "}, {"username": 123}, {"username": "甲" * 65},
                        {"username": "甲\n乙"}, {"password": " " * 10}, {"password": "短" * 7},
                        {"password": "a" * 129}, {"password": "abcdefgh\n"}, {"password": None},
                        {"user_id": 1}, {"role": "admin"}, {"password_hash": "invalid"}):
            with self.subTest(field=next(iter(invalid))):
                response = self.register(**invalid)
                self.assertEqual((response.status_code, response.json["data"]), (400, None))
        for body in ({}, [], {"username": self.name}, {"password": self.password}):
            self.assertEqual(self.client.post("/api/auth/register", json=body).status_code, 400)
        self.assertEqual(self.register(username="甲", password="字" * 8).status_code, 201)
        self.assertEqual(self.register(username="乙" * 64, password="字" * 128).status_code, 201)

    def test_conflict_cannot_change_existing_password_or_expose_data(self):
        first = self.register().json["data"]
        headers = {"Authorization": "Bearer " + first["access_token"]}
        task = self.client.post("/api/tasks", headers=headers, json={"title": "个人任务"}).json["data"]
        duplicate = self.register(username=" " + self.name, password=token_hex(10))
        self.assertEqual((duplicate.status_code, duplicate.json["data"]), (409, None))
        self.assertEqual(self.client.post("/api/auth/login", json=self.payload).status_code, 200)
        second = self.register(username=self.name + "新").json["data"]
        other = {"Authorization": "Bearer " + second["access_token"]}
        for path in ("tasks", "documents", "memories", "stats/tasks"):
            self.assertEqual(self.client.get("/api/" + path, headers=other).json["data"]["total"], 0)
        self.assertEqual(self.client.get(f"/api/tasks/{task['id']}", headers=other).status_code, 404)

    def test_concurrent_registration(self):
        start = Barrier(2, timeout=10)

        def submit(password):
            client = self.app.test_client()
            start.wait()
            response = client.post("/api/auth/register", json=self.payload | {"password": password})
            return response.status_code, password

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, [token_hex(8), token_hex(8)]))
        self.assertCountEqual([status for status, _ in results], [201, 409])
        for status, password in results:
            login = self.client.post("/api/auth/login", json=self.payload | {"password": password})
            self.assertEqual(login.status_code, 200 if status == 201 else 401)

    def test_failed_commit_does_not_claim_username(self):
        with patch.object(db.session, "commit", side_effect=RuntimeError("模拟提交失败")):
            result = self.register()
        self.assertEqual((result.status_code, result.json["data"]), (500, None))
        self.assertEqual(self.register().status_code, 201)
