"""语义检索接口边界。临时 PostgreSQL、可手算向量、模拟本地模型。"""
import unittest
from secrets import token_hex
from unittest.mock import patch

from flask_jwt_extended import create_access_token

from app import db, ollama, semantic
from app.models import Chunk, ChunkEmbedding, Document, User
from tests.isolated_app import isolated_app

PATH = "/api/search/semantic"
DIGEST = "a" * 64


def vector(x, y):
    return [x, y] + [0.0] * 1022


def account():
    user = User(username=token_hex(6), password_hash="unused")
    db.session.add(user)
    db.session.flush()
    return user.id, {"Authorization": "Bearer " + create_access_token(identity=str(user.id))}


def document(uid, title, paragraphs):
    doc = Document(user_id=uid, title=title, body="\n\n".join(paragraphs))
    db.session.add(doc)
    db.session.flush()
    chunks = [Chunk(document_id=doc.id, position=i, content=p)
              for i, p in enumerate(paragraphs, 1)]
    db.session.add_all(chunks)
    db.session.flush()
    return [chunk.id for chunk in chunks]


def put(key, value, digest=DIGEST, version=1):
    db.session.add(ChunkEmbedding(chunk_id=key, model_digest=digest, input_version=version,
                                  model_name="test", embedding=value))


class SemanticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        with self.app.app_context():
            self.uid, self.a = account()
            other, self.b = account()
            _, self.empty = account()
            self.keys = document(self.uid, "报告要求", ["正文", "摘要", "插图", "附录", "待生成"])
            for key, v in zip(self.keys[:4], [(0, 1), (0.6, 0.8), (0, 1), (-1, 0)]):
                put(key, vector(*v))
            # 三个得分最高的干扰项分别来自旧模型、其他输入版本和另一用户。
            put(self.keys[0], vector(1, 0), "b" * 64)
            put(self.keys[-1], vector(1, 0), version=2)
            put(document(other, "禁止返回", ["私有片段"])[0], vector(1, 0))
            db.session.commit()
        self.digest = self.enterContext(patch("app.ollama.model_digest", return_value=DIGEST))
        self.embed = self.enterContext(patch("app.ollama.embed", return_value=[vector(1, 0)]))

    def call(self, query="  概要  ", **options):
        result = self.client.post(PATH, headers=self.a, json={"query": query, **options})
        self.assertEqual(result.status_code, 200, result.json)
        return result.json["data"]

    def test_hybrid_scope_and_neighbors(self):
        from app import document_scope, hybrid, semantic
        with self.app.app_context():
            sources = db.session.execute(db.select(Document.id, Document.title).where(
                Document.user_id == self.uid)).all()
            scope = document_scope.resolve("《报告要求》私有片段和待生成？", sources)
            items = hybrid.retrieve(semantic._ranked,self.uid,DIGEST,"私有片段和待生成",scope)
            self.assertEqual({r["chunk_id"] for r in items},set(self.keys[:-1]))
            self.assertTrue(all(r["document_id"] == sources[0][0] for r in items))

    def test_version_owner_order_ties_and_coverage(self):
        data = self.call()
        self.embed.assert_called_once_with(["概要"], DIGEST)
        self.assertEqual((data["top_k"], data["ready"], data["total"]), (5, 4, 5))
        items = data["items"]
        self.assertEqual([i["chunk_id"] for i in items], [self.keys[i] for i in (1, 0, 2, 3)])
        self.assertEqual([round(i["similarity"], 5) for i in items], [0.6, 0, 0, -1])
        self.assertEqual(set(items[0]), {"chunk_id", "document_id", "document_title",
                                         "position", "content", "similarity"})
        self.assertEqual((items[0]["document_title"], items[0]["position"], items[0]["content"]),
                         ("报告要求", 2, "摘要"))
        self.assertEqual(self.call(top_k=2)["items"], items[:2])
        result = self.client.post(PATH, headers=self.b, json={"query": "摘要", "top_k": 20})
        self.assertEqual([r["content"] for r in result.json["data"]["items"]], ["私有片段"])

    def test_empty_and_pending(self):
        result = self.client.post(PATH, headers=self.empty, json={"query": "空库"})
        self.assertEqual(result.json["data"]["total"], 0)
        self.digest.return_value = "c" * 64
        pending = self.call()
        self.assertEqual((pending["total"], pending["ready"], pending["items"]), (5, 0, []))
        self.embed.assert_not_called()

    def test_auth_and_bad_inputs(self):
        self.assertEqual(self.client.post(PATH, json={"query": "问题"}).status_code, 401)
        for payload in [[], {}, {"query": 0}, {"query": " \t"}, {"query": "a\x00b"},
                        {"query": "字" * 1001}, {"query": "x", "user_id": self.uid + 1},
                        *({"query": "x", "top_k": k} for k in [0, -1, 21, 2.5, "2", True, None])]:
            with self.subTest(payload=payload):
                result = self.client.post(PATH, headers=self.a, json=payload)
                self.assertEqual(result.status_code, 400)
        self.digest.assert_not_called()
        self.embed.assert_not_called()

    def test_outage_and_keyword_search(self):
        for error, status in [(ollama.InputRejected, 400), (ollama.EmbeddingError, 503)]:
            self.embed.side_effect = error("内部信息")
            response = self.client.post(PATH, headers=self.a, json={"query": "概要"})
            self.assertEqual(response.status_code, status)
            self.assertNotIn("内部信息", response.json["message"])
        result = self.client.get("/api/search", headers=self.a, query_string={"q": "摘要"})
        self.assertEqual(result.json["data"]["total"], 1)

    def test_filtered_underfill_falls_back_to_exact(self):
        original = semantic.nearest_statement

        def shortened(*args, **kwargs):
            if kwargs.get("exact"):
                return original(*args, **kwargs)
            return original(*args).limit(1)

        with patch.object(semantic, "nearest_statement", side_effect=shortened) as build:
            self.assertEqual(len(self.call(top_k=3)["items"]), 3)
            self.assertEqual(build.call_count, 2)

    def test_no_stale_results_after_document_changes(self):
        path = "/api/documents/" + str(self.call()["items"][0]["document_id"])
        for data in [{"title": "新标题", "body": "正文\n\n摘要\n\n插图\n\n附录\n\n待生成"},
                     {"title": "新标题", "body": "新段落"}]:
            self.assertEqual(self.client.put(path, headers=self.a, json=data).status_code, 200)
            self.assertEqual(self.call()["items"], [])
        self.assertEqual(self.client.delete(path, headers=self.a).status_code, 200)
        self.assertEqual(self.call()["total"], 0)
