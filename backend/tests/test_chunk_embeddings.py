"""第 71 步。只在临时 PostgreSQL 实例上测试，可选接入本机 Ollama。"""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Barrier
from unittest.mock import patch

from flask_jwt_extended import create_access_token
from flask_migrate import downgrade, upgrade
from sqlalchemy import func, text
from sqlalchemy.exc import DataError, IntegrityError

from app import db
from app.embeddings import chunk_input, save_embedding, user_embeddings
from app.models import Chunk, ChunkEmbedding, Document, User
from tests.isolated_app import isolated_app

V1 = [1.0] + [0.0] * 1023
V2 = [0.0, 1.0] + [0.0] * 1022
DIGEST = "a" * 64


class EmbeddingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.enterContext(self.app.app_context())
        a, b = [User(username=token_hex(6), password_hash="unused") for _ in range(2)]
        db.session.add_all([a, b])
        db.session.flush()
        self.a, self.b = a.id, b.id
        self.headers = {"Authorization": "Bearer " + create_access_token(identity=str(a.id))}
        self.title, self.body = "报告要求", "正文前须有100～200字摘要。"
        doc = Document(user_id=a.id, title=self.title, body=self.body)
        db.session.add(doc)
        db.session.flush()
        self.path = f"/api/documents/{doc.id}"
        chunk = Chunk(document_id=doc.id, position=1, content=self.body)
        db.session.add(chunk)
        db.session.flush()
        self.key = chunk.id
        db.session.commit()
        self.source = chunk_input(self.a, self.key)
        self.assertEqual(self.source, self.title + "\n" + self.body)
        db.session.remove()

    def save(self, user=None, vector=V1, digest=DIGEST):
        stored = save_embedding(user or self.a, self.key, source=self.source,
                                model_name="test", model_digest=digest, embedding=vector)
        db.session.commit()
        return stored

    def count(self):
        return db.session.scalar(db.select(func.count()).select_from(ChunkEmbedding)
                                 .where(ChunkEmbedding.chunk_id == self.key))

    def request(self, method, **data):
        db.session.remove()
        response = self.app.test_client().open(self.path, method=method, headers=self.headers,
                                               json=data or None)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["data"]

    def test_owner_version_and_repeat_write(self):
        self.assertIsNone(chunk_input(self.b, self.key))
        self.assertFalse(self.save(self.b))
        self.assertTrue(self.save())
        self.assertFalse(self.save(self.b, V2))
        self.assertEqual(db.session.execute(user_embeddings(self.b, DIGEST)).all(), [])
        self.assertEqual(db.session.execute(user_embeddings(self.a, DIGEST)).one().embedding, V1)
        self.assertTrue(self.save(vector=V2))
        self.assertEqual(self.count(), 1)
        self.save(digest="b" * 64)
        with patch("app.embeddings.INPUT_VERSION", 2):
            self.assertEqual(db.session.execute(user_embeddings(self.a, DIGEST)).all(), [])
            self.save()
        self.assertEqual(self.count(), 3)
        self.assertEqual(db.session.execute(user_embeddings(self.a, DIGEST)).one().embedding, V2)

    def test_noop_rename_and_late_write(self):
        self.save()
        self.save(digest="b" * 64)
        self.request("PUT", title=self.title, body=self.body)
        self.assertEqual(self.count(), 2)
        changed = self.request("PUT", title="改名", body=self.body)
        self.assertFalse(changed["chunks_replaced"])
        self.assertEqual(self.count(), 0)
        self.assertFalse(self.save())
        self.source = chunk_input(self.a, self.key)
        self.assertEqual(self.source, "改名\n" + self.body)
        self.assertTrue(self.save())

    def test_concurrent_rename_and_write(self):
        # 两种提交顺序都合法，最终必须没有旧标题向量。
        start = Barrier(2, timeout=5)

        def compute_finished():
            with self.app.app_context():
                start.wait()
                return self.save()

        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(compute_finished)
            start.wait()
            self.request("PUT", title="并发改名", body=self.body)
            result.result(timeout=10)
        self.assertEqual(self.count(), 0)
        self.assertEqual(chunk_input(self.a, self.key), "并发改名\n" + self.body)

    def test_invalid_update_rolls_back(self):
        self.save()
        with self.assertRaises(IntegrityError):
            self.save(vector=[0.0] * 1024)
        db.session.rollback()
        self.assertEqual(db.session.execute(user_embeddings(self.a, DIGEST)).one().embedding, V1)

    def test_body_replacement_and_delete(self):
        self.save()
        self.request("PUT", title=self.title, body="新正文")
        self.assertEqual(self.count(), 0)
        self.assertFalse(self.save())
        self.key = self.request("GET")["chunks"][0]["id"]
        self.source = chunk_input(self.a, self.key)
        self.assertTrue(self.save())
        self.request("DELETE")
        self.assertEqual(self.count(), 0)
        self.assertFalse(self.save())

    def test_database_constraints(self):
        row = dict(chunk_id=self.key, model_digest=DIGEST, input_version=1,
                   model_name="test", embedding=V1)
        self.save()
        for override in [{}, {"embedding": [1.0]}, {"embedding": [0.0] * 1024},
                         {"embedding": [2.0] + V1[1:]}, {"embedding": [float("nan")] + V1[1:]},
                         {"model_digest": "bad"}, {"input_version": 0},
                         {"chunk_id": -1}, {"model_name": " "}]:
            with self.subTest(fields=list(override)):
                # 除故意制造重复键外，用不同摘要隔离各约束。
                values = row | ({"model_digest": "c" * 64} if override else {}) | override
                db.session.add(ChunkEmbedding(**values))
                with self.assertRaises((DataError, IntegrityError)):
                    db.session.commit()
                db.session.rollback()
        self.assertEqual(self.count(), 1)

    def test_migration_roundtrip(self):
        self.save()
        db.session.remove()
        downgrade(revision="316d1e9766b5")
        try:
            self.assertIsNone(db.session.scalar(text("SELECT to_regclass('chunk_embeddings')")))
            self.assertEqual(chunk_input(self.a, self.key), self.source)
        finally:
            db.session.remove()
            upgrade()
        self.assertTrue(self.save())
        index = db.session.scalar(text("SELECT pg_get_indexdef('ix_chunk_embeddings_cosine'::regclass)"))
        self.assertIn("USING hnsw (embedding vector_cosine_ops)", index)

    @unittest.skipUnless(os.getenv("TEST_OLLAMA") == "1", "设置 TEST_OLLAMA=1 启用真实模型")
    def test_local_model_roundtrip(self):
        from tests.embedding_smoke import MODEL, embed, loaded_model

        vectors, *_ = embed([self.source])
        digest = loaded_model()["digest"]
        self.assertTrue(save_embedding(self.a, self.key, source=self.source,
                                       model_name=MODEL, model_digest=digest, embedding=vectors[0]))
        db.session.commit()
        db.session.remove()
        stmt = user_embeddings(self.a, digest).add_columns(
            ChunkEmbedding.embedding.cosine_distance(vectors[0]).label("distance"))
        row = db.session.execute(stmt).one()
        self.assertEqual(row.chunk_id, self.key)
        self.assertEqual(len(row.embedding), 1024)
        self.assertAlmostEqual(row.distance, 0, delta=1e-5)
        print(f"\n{MODEL} {digest[:12]}，读回 {len(row.embedding)} 维，"
              f"与写入向量的余弦相似度 {1 - row.distance:.7f}")
