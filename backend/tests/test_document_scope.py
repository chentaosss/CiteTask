"""独立于课程样本的范围解析、真实数据库检索与引用复核。"""
import json
import unittest
from unittest.mock import patch

from app import db, document_scope
from app.models import Document
from app.report_scope import ScopeMismatch
from tests.isolated_app import isolated_app
from tests.test_semantic import DIGEST, account, document, put, vector


class ScopeTests(unittest.TestCase):
    def test_media_scope_depends_on_the_explicit_content(self):
        rows = [dict(document_title="音频视频制作规范",content=s) for s in
                ("录音限长8分钟", "录像不得超过4分钟", "应标注作者")]
        self.assertEqual(document_scope.guard("视频限长？", rows, scoped=True), rows[1:])
        self.assertEqual(document_scope.guard("音频限长？", rows), [rows[0], rows[2]])
        self.assertEqual(document_scope.guard("音频和视频分别限长多少？", rows), rows)
        self.assertEqual(document_scope.guard("谁是作者？", rows), rows)

    def test_limits_anywhere(self):
        docs = [(1, "北区说明"), (2, "南区说明"), (3, "科学与艺术手册")]
        for query in ("集合在哪？仅依据北区说明作答。", "你好，只根据北区说明回答。集合在哪？",
                      "请问，限于北区说明，集合在哪？", "地点在哪，请仅参考北区说明。",
                      "集合在哪？仅依据《北区说明》作答。", "只看北区说明，集合在哪？",
                      "集合在哪，请根据北区说明回答。", "只看《北区说明》中的集合地点"):
            with self.subTest(query=query):
                self.assertEqual(document_scope.resolve(query, docs).ids, (1,))
        self.assertEqual(document_scope.resolve("地点？只看北区说明和南区说明。", docs).ids, (1, 2))
        self.assertEqual(document_scope.resolve("流程？限于科学与艺术手册。", docs).ids, (3,))
        for q in ("地点？仅依据东区说明作答。", "地点？只看北区说明和东区说明。",
                  "地点？只根据北区说明旧版回答。", "地点？仅看《北区说明》以外的资料。"):
            with self.subTest(q=q), self.assertRaises(ScopeMismatch):
                document_scope.resolve(q, docs)

    def test_titles_and_attributes(self):
        titles = [(10, "《科学与艺术》任务书"), (11, "研究计划.md"), (12, "化学实验手册")]
        for query, ids in [
            ("《科学与艺术》任务书的进度计划是什么？", (10,)),
            ("根据《研究计划》的进度计划，何时结束？", (11,)),
            ("只看实验手册，如何验收？", (12,)),
            ("对比任务书与实验手册，提交方式有何不同？", (10, 12)),
            ("《研究计划》和《科学与艺术》任务书分别用什么材料？", (11, 10)),
            ("根据任务书，研究计划怎么交？", (10,)),
            ("给报告配图有什么要求？", ()),
        ]:
            with self.subTest(query=query):
                self.assertEqual(document_scope.resolve(query, titles).ids, ids)

    def test_missing_or_ambiguous_and_duplicate_titles(self):
        titles = [(1, "物理手册"), (2, "化学手册"), (3, "物理手册")]
        for q in ("只看手册，采用哪种试剂？", "《物理手册》何时更新？", "比较《化学手册》和《生物手册》"):
            with self.subTest(q=q), self.assertRaises(ScopeMismatch):
                document_scope.resolve(q, titles)

    def test_conflicts_and_qualifiers(self):
        rows = [{"content": "参考文献至少6篇。"}, {"content": "参考文献至少9篇，其中外文文献需4篇。"}]
        with self.assertRaises(ScopeMismatch):
            document_scope.guard("参考文献需要几篇？", rows)
        self.assertEqual(document_scope.guard("需要几篇外文文献？", rows), rows[1:])
        self.assertEqual(document_scope.guard("参考文献分别要求几篇？", rows), rows)


class ScopedApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        with self.app.app_context():
            uid, self.headers = account()
            other, _ = account()
            self.target = document(uid, "北区说明", ["入口在东门。"] * 6 + ["集合地点在广场。"])
            for key in self.target[:-1]:
                put(key, vector(1, 0))
            put(self.target[-1], vector(0.96, 0.28))
            self.second = document(uid, "南区说明", ["集合地点在展厅。"])[0]
            put(self.second, vector(1, 0))
            document(uid, "待处理", ["向量尚未生成。"])
            put(document(other, "北区说明", ["他人资料。"])[0], vector(1, 0))
            put(document(other, "另一账号", ["其他文件。"])[0], vector(1, 0))
            db.session.commit()
        self.enterContext(patch("app.ollama.model_digest", return_value=DIGEST))
        self.embed = self.enterContext(patch("app.ollama.embed", return_value=[vector(1, 0)]))
        self.chat = self.enterContext(patch("app.ollama.chat", return_value=json.dumps(
            dict(answer="广场", citations=[1]))))

    def ask(self, query):
        res = self.client.post("/api/qa", headers=self.headers, json=dict(query=query))
        self.assertEqual(res.status_code, 200)
        return res.json["data"]

    def test_keyword_promotion_and_prompt_isolation(self):
        result = self.ask("根据《北区说明》，集合地点在哪？")
        self.assertEqual([r["chunk_id"] for r in result["citations"]], self.target[-1:])
        prompt = json.loads(self.chat.call_args.args[0][1]["content"])
        self.assertEqual({r["标题"] for r in prompt["资料"]}, {"北区说明"})
        self.assertNotIn("他人资料", str(prompt))

    def test_postfix_restricts_retrieval_even_on_abstention(self):
        self.chat.return_value = json.dumps(dict(answer="资料未说明", citations=[]))
        result = self.ask("集合地点在哪？只根据南区说明回答。")
        self.assertEqual([r["chunk_id"] for r in result["candidates"]], [self.second])
        for call in self.chat.call_args_list:
            self.assertNotIn("北区说明", str(call))
        self.chat.reset_mock()
        result = self.ask("集合地点在哪？只根据另一账号回答。")
        self.assertEqual((result["status"], result["candidates"]), ("needs_review", []))
        self.chat.assert_not_called()

    def test_comparison_needs_every_source(self):
        query = "对比《北区说明》和《南区说明》，集合地点分别在哪？"
        result = self.ask(query)
        self.assertEqual((result["status"], result["citations"]), ("needs_review", []))
        self.chat.return_value = json.dumps(dict(answer="广场和展厅", citations=[1, 2]))
        result = self.ask(query)
        self.assertEqual([r["chunk_id"] for r in result["citations"]], [self.target[-1], self.second])

    def test_missing_private_or_unembedded_does_not_fall_back(self):
        for query, status in [("《另一账号》如何安排？", "needs_review"),
                              ("《待处理》如何安排？", "not_ready"),
                              ("比较《北区说明》和《待处理》", "needs_review")]:
            result = self.ask(query)
            self.assertEqual(result["status"], status)
            self.assertFalse(result["answer"] or result["citations"])
        self.chat.assert_not_called()

    def test_rename_during_embedding(self):
        def rename(*args):
            with self.app.app_context():
                doc = db.session.get(Document, self.client_doc)
                doc.title = "已改名"
                db.session.commit()
            return [vector(1, 0)]

        with self.app.app_context():
            self.client_doc = db.session.scalar(db.select(Document.id).where(
                Document.title == "南区说明").order_by(Document.id.desc()))
        self.embed.side_effect = rename
        result = self.ask("根据《南区说明》，集合地点在哪？")
        self.assertEqual(result["status"], "sources_changed")
        self.assertFalse(result["citations"] or result["candidates"])
        self.chat.assert_not_called()
