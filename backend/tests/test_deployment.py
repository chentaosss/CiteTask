"""从空集群执行提交的 SQL，核对真实角色、样例、权限和迁移的一致性。"""
import json
import re
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import upgrade
from sqlalchemy import text

from app import db
from app.demo import seed_demo
from app.documents import split_paragraphs
from app.models import User
from export_schema import OUTPUT, render_schema
from tests.isolated_app import isolated_app, isolated_cluster, psql_file
from tests.preview_split import prepare_accounts


class DeploymentTests(unittest.TestCase):
    def test_schema_export_tracks_migrations(self):
        self.assertEqual(OUTPUT.read_text(encoding="utf-8"), render_schema())

    def test_admin_script_refuses_existing_target(self):
        with isolated_cluster() as admin:
            psql_file(admin, "00_create.sql")
            with self.assertRaises(subprocess.CalledProcessError) as error:
                psql_file(admin, "00_create.sql", capture_errors=True)
            self.assertIn(b"already exists; nothing changed", error.exception.stderr)

    def test_seed_refuses_wrong_revision(self):
        with isolated_app() as app:
            with app.app_context(), db.engine.begin() as conn:
                conn.execute(text("UPDATE alembic_version SET version_num = '5cd7b4f271aa'"))
            result = app.test_cli_runner().invoke(args=["seed-demo", "--database", "postgres"])
            self.assertNotEqual(result.exit_code, 0)
            self.assertIn("未达到当前迁移版本", result.output)
            with app.app_context():
                self.assertEqual(db.session.scalar(text("SELECT count(*) FROM users")), 0)

    def test_sql_install_as_normal_owner_and_repeat(self):
        with isolated_app(sql_install=True) as app:
            runner = app.test_cli_runner()
            args = ["seed-demo", "--database", "course_demo"]
            wrong = runner.invoke(args=["seed-demo", "--database", "another_db"])
            self.assertNotEqual(wrong.exit_code, 0)
            self.assertIn("不一致", wrong.output)
            result = runner.invoke(args=args)
            self.assertEqual(result.exit_code, 0, result.exception)
            passwords = dict(re.findall(r"^(demo|guest)  (\S+)$", result.output, flags=re.M))
            self.assertNotEqual(passwords["demo"], passwords["guest"])
            with app.app_context():
                url = db.engine.url
                with db.engine.connect() as conn:
                    role = conn.execute(text(
                        "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles "
                        "WHERE rolname = current_user"
                    )).one()
                    self.assertEqual(tuple(role), ("course_demo_app", False, False, False))
                    self.assertEqual(compare_metadata(MigrationContext.configure(conn), db.metadata), [])
                    index = conn.scalar(text("SELECT pg_get_indexdef('ix_chunk_embeddings_cosine'::regclass)"))
                    self.assertIn("USING hnsw (embedding vector_cosine_ops)", index)
                upgrade()  # SQL 已记录迁移版本，这一步不得重新建表。
                summary = psql_file(url, "03_check.sql")
                self.assertIn("ix_chunk_embeddings_cosine", summary)
                self.assertRegex(summary, r"demo\s+\|\s+6\s+\|\s+30\s+\|\s+4\s+\|\s+1\s+\|\s+3\s+\|\s+2")
                self.assertNotIn("scrypt:", summary)
                # 新库脚本重复执行必须报错，不能覆盖已有用户。
                with self.assertRaises(subprocess.CalledProcessError) as error:
                    psql_file(url, "01_schema.sql", capture_errors=True)
                self.assertIn(b"Expected an empty public schema", error.exception.stderr)

            client = app.test_client()
            def login(name):
                response = client.post("/api/auth/login", json={"username": name, "password": passwords[name]})
                self.assertEqual(response.status_code, 200)
                return {"Authorization": "Bearer " + response.json["data"]["access_token"]}

            def get(path, headers):
                response = client.get("/api/" + path, headers=headers)
                self.assertEqual(response.status_code, 200, response.json)
                return response.json["data"]

            demo, guest = login("demo"), login("guest")
            self.assertEqual(get("stats/tasks", demo),
                             dict(total=4, completed=1, pending=3, completion_rate=25))
            for path in ["tasks", "documents", "memories", "search?q=报告"]:
                self.assertEqual(get(path, guest), {"items": [], "total": 0})
            samples = json.loads(Path("tests/retrieval_cases.json").read_text(encoding="utf-8"))
            expected = dict(samples["documents"].values())
            docs = get("documents", demo)
            self.assertEqual(docs["total"], len(expected))
            for row in docs["items"]:
                doc = get(f"documents/{row['id']}", demo)
                parts = [c["content"] for c in doc["chunks"]]
                self.assertEqual(parts, expected[doc["title"]])
                self.assertEqual(parts, split_paragraphs(doc["body"]))
            prefs = get("memories", demo)["items"]
            self.assertEqual([(p["preference_key"], p["enabled"]) for p in prefs],
                             [("answer_detail", True), ("answer_order", False)])
            task = next(t for t in get("tasks", demo)["items"] if t["title"] == "撰写课程设计报告")
            path = "tasks/" + str(task["id"])
            sources = get(path, demo)["sources"]
            self.assertEqual([s["chunk_position"] for s in sources], [2, 3])
            self.assertTrue(all(s["available"] for s in sources))
            self.assertEqual(client.get("/api/" + path, headers=guest).status_code, 404)
            response = client.put("/api/" + path, headers=demo, json={"title": "手动修改"})
            self.assertEqual(response.status_code, 200)
            repeat = runner.invoke(args=args)
            self.assertEqual(repeat.exit_code, 0)
            self.assertIn("跳过导入", repeat.output)
            self.assertNotIn(passwords["demo"], repeat.output)
            self.assertEqual(get(path, login("demo"))["title"], "手动修改")
            self.assertEqual(get("tasks", login("demo"))["total"], 4)

    def test_existing_account_not_claimed(self):
        with isolated_app() as app, app.app_context():
            db.session.add(User(username="demo", password_hash="existing"))
            db.session.commit()
            self.assertIsNone(seed_demo("postgres"))
            self.assertEqual(db.session.scalars(db.select(User.password_hash)).all(), ["existing"])
            self.assertEqual(db.session.scalar(text("SELECT count(*) FROM documents")), 0)

    def test_failed_last_insert_rolls_back_entire_sample(self):
        with isolated_app() as app:
            with app.app_context(), db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE memories ADD CONSTRAINT test_reject CHECK (false)"))
            result = app.test_cli_runner().invoke(args=["seed-demo", "--database", "postgres"])
            self.assertNotEqual(result.exit_code, 0)
            self.assertIn("已回滚", result.output)
            self.assertNotIn("scrypt:", result.output)
            with app.app_context():
                for table in db.metadata.sorted_tables:
                    self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(table)), 0)

    def test_concurrent_seed_only_returns_one_login(self):
        with isolated_app() as app:
            def seed(_):
                with app.app_context():
                    return seed_demo("postgres")
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(seed, range(2)))
            self.assertEqual(results.count(None), 1)
            with app.app_context():
                self.assertEqual(db.session.scalar(text("SELECT count(*) FROM users")), 2)
                self.assertEqual(db.session.scalar(text("SELECT count(*) FROM chunks")), 30)

    def test_basic_preview_skips_model(self):
        with isolated_app(sql_install=True) as app, patch("app.ollama.model_digest") as digest:
            demo, guest = prepare_accounts(app, sql_demo=True, no_model=True)
            digest.assert_not_called()
            self.assertNotEqual(demo, guest)
            self.assertFalse(app.config["AUTO_EMBED"])
