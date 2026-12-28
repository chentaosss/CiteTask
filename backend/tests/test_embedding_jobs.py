"""第 72 步。仅使用临时库及模拟资料，默认不依赖模型服务。"""
import math
import os
import unittest
from secrets import token_hex
from threading import Event
from unittest.mock import patch

from flask_jwt_extended import create_access_token

from app import db, embedding_jobs, ollama
from app.embeddings import chunk_sources, user_embeddings
from app.models import User
from tests.isolated_app import isolated_app

DIGEST = "a" * 64
V = [1.0] + [0.0] * 1023


class OllamaTests(unittest.TestCase):
    def test_validate_response(self):
        for bad in ([], [V, V], [[1.0]], [[0] * 1024], [[True] + V[1:]],
                    [[float("nan")] + V[1:]], [[float("inf")] + V[1:]]):
            with self.subTest(size=len(bad)), patch("app.ollama.model_digest", return_value=DIGEST), \
                    patch("app.ollama._api", return_value={"model": ollama.MODEL, "embeddings": bad}):
                with self.assertRaises(ollama.EmbeddingError):
                    ollama.embed(["模拟片段"], DIGEST)

    def test_version_changed_while_loading(self):
        with patch("app.ollama._api", side_effect=[
            {"model": ollama.MODEL, "embeddings": [V]},
            {"models": [{"name": ollama.MODEL, "digest": "b" * 64}]},
        ]) as api:
            with self.assertRaises(ollama.EmbeddingError):
                ollama.embed(["模拟片段"], DIGEST)
            self.assertIs(api.call_args_list[0].args[1]["truncate"], False)


class JobTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())
        cls.app.config["AUTO_EMBED"] = True

    def setUp(self):
        self.client = self.app.test_client()
        self.uid, self.headers = self.account()

    def account(self):
        with self.app.app_context():
            user = User(username=token_hex(6), password_hash="unused")
            db.session.add(user)
            db.session.commit()
            return user.id, {"Authorization": "Bearer " + create_access_token(identity=str(user.id))}

    def wait(self):
        # 单线程池中排在此前任务之后，不依赖 sleep 猜测完成时间。
        self.app.extensions["embedding_pool"].submit(lambda: None).result(timeout=150)

    def doc(self, title, body, key=None, headers=None):
        path = "/api/documents"
        response = self.client.open(path if key is None else f"{path}/{key}",
                                    method="POST" if key is None else "PUT",
                                    json={"title": title, "body": body}, headers=headers or self.headers)
        self.assertEqual(response.status_code, 201 if key is None else 200, response.json)
        return response.json["data"]["id"]

    def coverage(self, digest=DIGEST):
        with self.app.app_context():
            return embedding_jobs.coverage(self.uid, digest)

    def cli(self, *args):
        return self.app.test_cli_runner().invoke(
            args=["embed-chunks", "--user-id", str(self.uid), *args])

    @patch("app.ollama.model_digest", return_value=DIGEST)
    def test_background_rename_late_result_and_delete(self, _):
        started, resume = Event(), Event()
        seen = []

        def generate(texts, digest):
            self.assertFalse(db.session().in_transaction())
            seen.append(texts)
            if len(seen) == 1:
                started.set()
                if not resume.wait(10):
                    raise TimeoutError()
            return [V] * len(texts)

        with patch("app.ollama.embed", side_effect=generate):
            key = self.doc("旧标题", "正文")
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.coverage(), (0, 1))
                self.doc("新标题", "正文", key)
            finally:
                resume.set()
                self.wait()
            self.assertEqual(seen, [["旧标题\n正文"], ["新标题\n正文"]])
            self.assertEqual(self.coverage(), (1, 1))
            self.doc("新标题", "正文", key)
            self.doc("新标题", "甲\n\n乙", key)
            self.wait()
            self.assertEqual(seen[2:], [["新标题\n甲", "新标题\n乙"]])
            self.assertEqual(self.coverage(), (2, 2))
            self.assertEqual(self.client.delete(f"/api/documents/{key}",
                                                headers=self.headers).status_code, 200)
            self.assertEqual(self.coverage(), (0, 0))

    def test_outage_keyword_search_and_cli_recovery(self):
        with self.assertLogs(self.app.logger, "WARNING") as logs, \
                patch("app.ollama.model_digest", side_effect=ollama.EmbeddingError("模型离线")):
            self.doc("测试", "摘要要求")
            self.wait()
            self.assertNotIn("摘要要求", str(logs.output))
            self.assertEqual(self.coverage(), (0, 1))
            self.assertNotEqual(self.cli().exit_code, 0)
            result = self.client.get("/api/search", query_string={"q": "摘要"}, headers=self.headers)
            self.assertEqual(result.json["data"]["total"], 1)
        with patch("app.ollama.model_digest", return_value=DIGEST), \
                patch("app.ollama.embed", return_value=[V]) as embed:
            self.assertIn("0/1", self.cli("--status").output)
            embed.assert_not_called()
            self.assertIn("1/1", self.cli().output)
            self.assertIn("写入 0", self.cli().output)
            embed.assert_called_once_with(["测试\n摘要要求"], DIGEST)

    @patch("app.ollama.model_digest", return_value=DIGEST)
    def test_rejected_input_isolated_and_retried(self, _):
        def reject(texts, digest):
            if "标题\n长段" in texts:
                raise ollama.InputRejected("过长")
            return [V] * len(texts)

        with patch("app.ollama.embed", side_effect=reject), self.assertLogs(self.app.logger):
            self.doc("标题", "甲\n\n长段\n\n乙")
            self.wait()
            self.assertEqual(self.coverage(), (2, 3))
            self.assertNotEqual(self.cli().exit_code, 0)
        with patch("app.ollama.embed", return_value=[V]) as embed:
            self.assertIn("3/3", self.cli().output)
            embed.assert_called_once_with(["标题\n长段"], DIGEST)

    def test_batch_resume_and_user_scope(self):
        with patch.dict(self.app.config, AUTO_EMBED=False):
            self.doc("本账号", "\n\n".join(f"第{i}段" for i in range(10)))
            other_id, other_headers = self.account()
            self.doc("另一账号", "私有段落", headers=other_headers)
        with patch("app.ollama.model_digest", return_value=DIGEST), \
                patch("app.ollama.embed", side_effect=[[V] * 8, ollama.EmbeddingError("中断")]):
            self.assertNotEqual(self.cli().exit_code, 0)
            self.assertEqual(self.coverage(), (8, 10))
        with patch("app.ollama.model_digest", return_value=DIGEST), \
                patch("app.ollama.embed", return_value=[V, V]) as embed:
            self.assertIn("10/10", self.cli().output)
            embed.assert_called_once_with(["本账号\n第8段", "本账号\n第9段"], DIGEST)
            with self.app.app_context():
                self.assertEqual(embedding_jobs.coverage(other_id, DIGEST), (0, 1))

    @unittest.skipUnless(os.getenv("TEST_OLLAMA") == "1", "设置 TEST_OLLAMA=1 启用本机模型")
    def test_real_model_automatic_generation(self):
        self.doc("报告要求", "正文前须有100～200字摘要。\n\n正文不少于3000字。")
        self.wait()
        digest = ollama.model_digest()
        self.assertEqual(self.coverage(digest), (2, 2))
        self.assertIn("写入 0", self.cli().output)
        with self.app.app_context():
            rows = db.session.execute(user_embeddings(self.uid, digest)).all()
            self.assertEqual([len(row.embedding) for row in rows], [1024, 1024])
            self.assertNotEqual(rows[0].embedding, rows[1].embedding)
            inputs = dict(db.session.execute(chunk_sources(self.uid)).all())
        # 逐段独立编码，对照批量生成后的关联关系。
        for row in rows:
            expected = ollama.embed([inputs[row.chunk_id]], digest)[0]
            self.assertLess(math.dist(row.embedding, expected), 0.01)
