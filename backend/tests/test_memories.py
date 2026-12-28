"""第 78 步。仅使用一次性 PostgreSQL，测试跨会话偏好和迁移。"""
import unittest
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Barrier

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app import db
from app.memories import delete_memory, enabled_preferences, update_memory, user_memories
from app.models import Chunk, ChunkEmbedding, Document, Memory, Task, TaskSource, User
from tests.isolated_app import isolated_app


class MemoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.enterContext(self.app.app_context())
        a, b = [User(username=token_hex(6), password_hash="unused") for _ in range(2)]
        db.session.add_all([a, b])
        db.session.flush()
        self.a, self.b = a.id, b.id
        self.commit()

    def commit(self):
        db.session.commit()
        db.session.remove()  # 下一次查询用新会话，避免从 ORM 对象读回旧状态。

    def add_order(self, owner, value="tasks_first"):
        row = Memory(user_id=owner, preference_key="answer_order", value=value)
        db.session.add(row)
        db.session.flush()
        key = row.id
        self.commit()
        return key

    def test_lifecycle_across_sessions(self):
        self.assertEqual(enabled_preferences(self.a), {})
        key = self.add_order(self.a)
        row = db.session.scalars(user_memories(self.a)).one()
        created = row.created_at
        self.assertIsNotNone(created.tzinfo)
        self.assertEqual(created, row.updated_at)
        self.assertEqual(enabled_preferences(self.a), {"answer_order": "tasks_first"})

        self.assertTrue(update_memory(self.a, key, enabled=False))
        self.commit()
        self.assertEqual(enabled_preferences(self.a), {})
        self.assertTrue(update_memory(self.a, key, value="conclusion_first"))
        self.commit()
        row = db.session.scalars(user_memories(self.a)).one()
        self.assertEqual((row.id, row.value, row.enabled), (key, "conclusion_first", False))
        self.assertEqual(row.created_at, created)
        self.assertGreater(row.updated_at, created)
        self.assertEqual(enabled_preferences(self.a), {})

        self.assertTrue(update_memory(self.a, key, enabled=True))
        self.commit()
        self.assertEqual(enabled_preferences(self.a), {"answer_order": "conclusion_first"})
        self.assertTrue(delete_memory(self.a, key))
        self.commit()
        self.assertEqual(db.session.scalars(user_memories(self.a)).all(), [])
        self.assertEqual(enabled_preferences(self.a), {})
        self.assertNotEqual(self.add_order(self.a), key)

    def test_disabled_key_still_unique(self):
        key = self.add_order(self.a)
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                self.assertTrue(update_memory(self.a, key, enabled=enabled))
                self.commit()
                with self.assertRaises(IntegrityError) as error:
                    self.add_order(self.a, "conclusion_first")
                db.session.rollback()
                self.assertEqual(error.exception.orig.diag.constraint_name, "uq_memories_user_key")
                row = db.session.scalars(user_memories(self.a)).one()
                self.assertEqual((row.id, row.value, row.enabled), (key, "tasks_first", enabled))

    def test_concurrent_create_does_not_overwrite(self):
        start = Barrier(2, timeout=5)

        def submit(value):
            with self.app.app_context():
                # 两个会话都先读到空表，再各自提交，不能只靠提交前查重。
                self.assertEqual(enabled_preferences(self.a), {})
                start.wait()
                try:
                    self.add_order(self.a, value)
                except IntegrityError as error:
                    db.session.rollback()
                    self.assertEqual(error.orig.diag.constraint_name, "uq_memories_user_key")
                    return None
                return value

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, ["tasks_first", "conclusion_first"]))
        self.assertEqual(results.count(None), 1)
        winner = next(value for value in results if value)
        self.assertEqual(enabled_preferences(self.a), {"answer_order": winner})

    def test_owner_scope_and_multiple_keys(self):
        key = self.add_order(self.a)
        self.add_order(self.b, "conclusion_first")
        db.session.add(Memory(user_id=self.a, preference_key="answer_detail", value="brief"))
        self.commit()
        self.assertIsNone(db.session.scalar(user_memories(self.b).where(Memory.id == key)))
        for target in (key, -1):
            self.assertFalse(update_memory(self.b, target, value="conclusion_first"))
            self.assertFalse(update_memory(self.b, target, enabled=False))
            self.assertFalse(delete_memory(self.b, target))
        self.commit()
        self.assertEqual(enabled_preferences(self.b), {"answer_order": "conclusion_first"})
        self.assertEqual(enabled_preferences(self.a),
                         {"answer_order": "tasks_first", "answer_detail": "brief"})
        self.assertTrue(update_memory(self.a, key, enabled=False))
        self.commit()
        self.assertEqual(enabled_preferences(self.a), {"answer_detail": "brief"})

    def test_invalid_inputs_and_rollback(self):
        base = dict(user_id=self.a, preference_key="answer_detail", value="brief")
        for invalid, code in [
            ({"user_id": -1}, "23503"), ({"user_id": None}, "23502"),
            ({"preference_key": None}, "23502"), ({"value": None}, "23502"),
            ({"enabled": None}, "23502"), ({"preference_key": ""}, "23514"),
            ({"preference_key": "ANSWER_DETAIL"}, "23514"), ({"value": "  "}, "23514"),
            ({"value": "tasks_first"}, "23514"), ({"value": "摘要改成300字"}, "23514"),
        ]:
            with self.subTest(invalid=invalid):
                # 用 Core 显式传 NULL，避免 ORM 省略有服务器默认值的字段。
                with self.assertRaises(IntegrityError) as error:
                    db.session.execute(Memory.__table__.insert().values(base | invalid))
                db.session.rollback()
                self.assertEqual(error.exception.orig.sqlstate, code)
        key = self.add_order(self.a)
        with self.assertRaises(ValueError):
            update_memory(self.a, key)
        with self.assertRaises(IntegrityError):
            update_memory(self.a, key, value="brief", enabled=False)
        db.session.rollback()
        self.assertEqual(enabled_preferences(self.a), {"answer_order": "tasks_first"})

    def test_user_delete_cascades_only_to_own_memories(self):
        self.add_order(self.a)
        self.add_order(self.b)
        db.session.delete(db.session.get(User, self.a))
        self.commit()
        self.assertEqual(db.session.scalars(user_memories(self.a)).all(), [])
        self.assertEqual(enabled_preferences(self.b), {"answer_order": "tasks_first"})

    def test_migration_roundtrip_with_existing_data(self):
        self.add_order(self.a)
        downgrade(revision="5cd7b4f271aa")
        try:
            self.assertFalse(inspect(db.engine).has_table("memories"))
            doc = Document(user_id=self.a, title="报告要求", body="摘要100～200字")
            task = Task(user_id=self.a, title="撰写摘要")
            db.session.add_all([doc, task])
            db.session.flush()
            chunk = Chunk(document_id=doc.id, position=1, content=doc.body)
            db.session.add(chunk)
            db.session.flush()
            db.session.add_all([
                TaskSource(task_id=task.id, chunk_id=chunk.id, document_title=doc.title,
                           chunk_position=chunk.position),
                ChunkEmbedding(chunk_id=chunk.id, model_digest="a" * 64, input_version=1,
                               model_name="test", embedding=[1.0] + [0.0] * 1023),
            ])
            self.commit()
            tables = [User, Document, Chunk, Task, TaskSource, ChunkEmbedding]

            def snapshot():
                return [db.session.execute(text(
                    f"SELECT to_jsonb(t) FROM {model.__tablename__} t ORDER BY 1"
                )).scalars().all() for model in tables]

            before = snapshot()
        finally:
            db.session.remove()
            upgrade()
        self.assertEqual(snapshot(), before)
        self.assertIsNone(db.session.scalar(db.select(Memory)))
        self.assertIn(["user_id", "preference_key"], [
            idx["column_names"] for idx in inspect(db.engine).get_indexes("memories")
            if idx["unique"]
        ])
        context = MigrationContext.configure(db.session.connection())
        self.assertEqual(compare_metadata(context, db.metadata), [])
        db.session.add(Memory(user_id=self.a, preference_key="answer_detail", value="expanded"))
        self.commit()
        self.assertEqual(enabled_preferences(self.a), {"answer_detail": "expanded"})
