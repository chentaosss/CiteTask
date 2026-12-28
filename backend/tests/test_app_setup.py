"""第 82 步。检查本地配置、浏览器跨域和 Flask 的通用错误响应。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app, db
from app.config import local_config
from app.models import User
from tests.isolated_app import isolated_app


class ConfigurationTests(unittest.TestCase):
    def test_dotenv_defaults_and_environment_priority(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / ".env"
            path.write_text("DB_PASSWORD='p@ss:/#word'\nJWT_SECRET_KEY=from_file\n", encoding="utf-8")
            config = local_config(path)
            url = config["SQLALCHEMY_DATABASE_URI"]
            self.assertEqual((url.host, url.port, url.username, url.database),
                             ("localhost", 5432, "course_app", "course_design"))
            self.assertEqual(url.password, "p@ss:/#word")
            self.assertEqual(config["APP_MODE"], "same-origin")
            os.environ.update(DB_PORT="5532", DB_NAME="demo_db", DB_USER="local_user",
                              JWT_SECRET_KEY="from_process", APP_MODE="development")
            config = local_config(path)
            url = config["SQLALCHEMY_DATABASE_URI"]
            self.assertEqual((url.port, url.username, url.database), (5532, "local_user", "demo_db"))
            self.assertEqual(config["JWT_SECRET_KEY"], "from_process")
            self.assertEqual(config["APP_MODE"], "development")

    def test_invalid_config_fails_before_connecting(self):
        with patch.dict(os.environ, {"DB_PASSWORD": "unused", "JWT_SECRET_KEY": "unused"}, clear=True):
            for name, value in [("DB_PASSWORD", ""), ("JWT_SECRET_KEY", " "),
                                ("DB_PORT", "abc"), ("DB_PORT", "0"), ("DB_PORT", "65536"),
                                ("APP_MODE", "other")]:
                with self.subTest(name=name, value=value), patch.dict(os.environ, {name: value}):
                    with self.assertRaisesRegex(ValueError, name):
                        local_config(Path("missing-test-config.env"))

    def test_explicit_config_skips_dotenv_and_disables_cors_by_default(self):
        with patch("app.local_config", side_effect=AssertionError("不得读取项目配置")):
            app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "TESTING": True})
        self.addCleanup(app.extensions["embedding_pool"].shutdown)
        response = app.test_client().get("/api/health", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(response.json["data"]["status"], "ok")
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)


class ApplicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app(development=True))

        @cls.app.get("/api/test-rollback")
        def fail_after_flush():
            db.session.add(User(username="pending-test", password_hash="unused"))
            db.session.flush()
            raise RuntimeError("sensitive-test-detail")

    def setUp(self):
        self.client = self.app.test_client()
        self.origin = "http://127.0.0.1:5173"

    def preflight(self, origin):
        return self.client.options("/api/memories/1", headers={
            "Origin": origin, "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "Authorization, Content-Type, X-Unlisted",
        })

    def test_allowed_preflight_and_jwt_still_required(self):
        for origin in (self.origin, "http://localhost:5173"):
            response = self.preflight(origin)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
            self.assertIn("PUT", response.headers["Access-Control-Allow-Methods"])
            self.assertEqual(set(response.headers["Access-Control-Allow-Headers"].lower().split(", ")),
                             {"authorization", "content-type"})
            self.assertNotIn("Access-Control-Allow-Credentials", response.headers)
            result = self.client.get("/api/memories", headers={"Origin": origin})
            self.assertEqual((result.status_code, result.json["code"]), (401, 401))
            self.assertEqual(result.headers["Access-Control-Allow-Origin"], origin)

    def test_other_origins_and_non_api_paths_receive_no_permission(self):
        for origin in ("http://localhost:51730", "https://localhost:5173",
                       "http://127a0a0a1:5173", "null", "https://example.org"):
            self.assertNotIn("Access-Control-Allow-Origin", self.preflight(origin).headers)
            result = self.client.get("/api/health", headers={"Origin": origin})
            self.assertNotIn("Access-Control-Allow-Origin", result.headers)
        for path in ("/assets/missing", "/api-other"):
            result = self.client.get(path, headers={"Origin": self.origin})
            self.assertNotIn("Access-Control-Allow-Origin", result.headers)
        self.assertNotIn("Access-Control-Allow-Origin", self.client.get("/api/health").headers)

    def test_http_errors_keep_protocol_headers_and_json(self):
        for path, status in [("/api/unknown", 404), ("/api/auth/login", 405)]:
            response = self.client.get(path, headers={"Origin": self.origin})
            self.assertEqual(response.status_code, status)
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], self.origin)
            self.assertEqual(set(response.json), {"code", "message", "data"})
            self.assertEqual(response.json["code"], status)
            self.assertIsNone(response.json["data"])
            if status == 405:
                self.assertIn("POST", response.headers["Allow"])

    def test_unexpected_failure_rolls_back_without_disclosing_details(self):
        # 保持同一个应用上下文，排除请求结束清理会话对回滚断言的影响。
        with self.app.app_context(), self.assertLogs(self.app.logger, "ERROR") as log:
            response = self.client.get("/api/test-rollback", headers={"Origin": self.origin})
            self.assertEqual((response.status_code, response.json["code"]), (500, 500))
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], self.origin)
            self.assertIsNone(response.json["data"])
            self.assertNotIn("sensitive-test-detail", response.get_data(as_text=True))
            self.assertIn("RuntimeError", log.output[0])
            self.assertNotIn("sensitive-test-detail", str(log.output))
            self.assertFalse(db.session().in_transaction())
            self.assertIsNone(db.session.scalar(db.select(User).where(User.username == "pending-test")))
