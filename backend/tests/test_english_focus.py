"""英文检索和引用精简。样例不依赖评测题库。"""
import unittest
from unittest.mock import patch

from app import db, document_scope, excerpts, generation, hybrid, intent, ollama, semantic
from app.models import Document
from tests.isolated_app import isolated_app
from tests.test_excerpts import focus, record
from tests.test_semantic import DIGEST, account, document, put, vector


class EnglishSelectionTests(unittest.TestCase):
    def test_explicit_selection_is_required_to_skip_expansion(self):
        group = [record("The displayed price includes delivery."), record("Delivery options.", 2)]
        for result in (None, {"编号": []}, {"编号": [3]}, {"编号": [True]}, {"编号": [1, 1]}):
            with patch.object(intent, "_infer", return_value=result):
                self.assertEqual(intent.rank_passages("运费", group, evidence_only=True), [])
                self.assertEqual(intent.rank_passages("运费", group), group)
        with patch.object(intent, "_infer", return_value={"编号": [1]}):
            self.assertEqual(intent.rank_passages("运费", group, evidence_only=True), group[:1])

    def test_first_pass_requires_substantial_text(self):
        short = [record("Access", i) for i in range(8)]
        long = [record("All visitors may use the north entrance to receive their badges from reception.", 9)]
        long[0]["content"] += " The south entrance is closed."
        with patch.object(hybrid.db, "session"), patch.object(intent, "rank_passages") as rank:
            self.assertIsNone(hybrid._english_leads("能从哪里进", None, short))
            self.assertIsNone(hybrid._english_leads("如果入口封闭，去哪里", None, long + short))
            rank.assert_not_called()
            rank.return_value = short[:1]
            self.assertIsNone(hybrid._english_leads("能从哪里进", None, long + short))
            rank.return_value = long
            self.assertEqual(hybrid._english_leads("能从哪里进", None, long + short), long)

    def test_conditions_remain_verbatim(self):
        query = "谁可以进入"
        row = record("If a visitor has a pass and is accompanied by a member, they may enter.")
        answer, mode = generation.checked_answer(query, "访客可入场。", [row])
        self.assertEqual(mode, "excerpt")
        self.assertIn(row["content"], answer)
        pair = [record("First place the crate on the loading platform."),
                record("Wait until the door is fully closed before restarting.", 2)]
        self.assertEqual(generation.checked_answer("如果要重启呢", "先放置箱子。", pair)[1], "excerpt")

    def test_trim_generated_only_on_single_complete_support(self):
        lead = record("The Orion console can list and export packages and manifests.")
        extra = record("Use Orion to explore the project repository.", 2)
        group = [lead, extra]
        with patch.object(intent, "_infer", return_value={"编号": 1}):
            self.assertEqual(excerpts.generated_refs("支持哪些对象", "支持 packages、manifests。", group), [lead])
            self.assertEqual(excerpts.generated_refs("支持哪些对象", "支持 packages、archives。", group), group)
        for value in (None, {"编号": 0}, {"编号": True}, {"编号": 3}):
            with patch.object(intent, "_infer", return_value=value):
                self.assertEqual(excerpts.generated_refs("支持哪些对象", "支持 packages。", group), group)

    def test_cross_document_and_constrained_answers_keep_refs(self):
        base = record("A supervisor can approve invoices and receipts.")
        others = [record("Invoice access is allowed for staff.", 2, 2),
                  record("Only supervisors may approve a receipt.", 2),
                  record("The monthly allowance is 3 receipts.", 2)]
        with patch.object(intent, "covering_source") as choose:
            for other in others:
                group = [base, other]
                self.assertEqual(excerpts.generated_refs("能批准什么", "可以批准 invoices。", group), group)
            choose.assert_not_called()

    def test_return_value_must_agree_with_branch(self):
        query = "flush在空队列的返回值是什么"
        primary = record("flush() 在空队列返回 7。")
        duplicate = record("空队列返回的是 7。", 2)
        related = record("清空时返回值与 flush() 一致。", 3)
        self.assertEqual(focus(query, [primary, duplicate, related])[1], [primary])
        for body in ("空队列返回 9。", "空队列返回 7 或 8。", "空队列返回 7。但重试时返回 0。",
                     "满队列返回 2。", "clear() 在空队列返回 7。"):
            group = [primary, record(body, 2)]
            self.assertEqual(focus(query, group)[1], group)

    def test_named_tool_does_not_eliminate_required_instructions(self):
        named = record("Aurora Studio: This application provides real time editing.")
        setup = record("To install Aurora Studio, run the installer.", 2)
        self.assertEqual(focus("用什么工具", [setup, named])[1], [named])
        self.assertEqual(focus("用什么命令安装", [setup, named])[1], [setup, named])
        other = record("To install Aurora Studio Plus, run the installer.", 3)
        self.assertEqual(focus("用什么工具", [other, named])[1], [other, named])
        different = record("To install Aurora StudioX, open setup.", 4)
        self.assertEqual(focus("用什么工具", [different, named])[1], [different, named])


class EnglishScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.enterContext(self.app.app_context())
        self.uid, _ = account()
        self.other, _ = account()
        self.enterContext(patch.object(ollama, "embed", return_value=[vector(1, 0)]))
        self.translate = self.enterContext(patch.object(intent, "english_query", return_value=None))
        self.rank = self.enterContext(patch.object(intent, "rank_passages", side_effect=lambda q, rows, **kw: rows))

    def search(self, question, good, wrong):
        noise = ["Information about the monthly technical workshop for all participants."] * 26
        keys = document(self.uid, "技术节", noise + [good, wrong])
        for key in keys[:-2]:
            put(key, vector(1, 0))
        put(keys[-2], vector(0, 1))
        put(keys[-1], vector(1, 0), version=2)
        for uid, title in [(self.uid, "其他资料"), (self.other, "技术节")]:
            put(document(uid, title, [wrong])[0], vector(1, 0))
        db.session.commit()
        titles = db.session.execute(db.select(Document.id, Document.title).where(Document.user_id == self.uid)).all()
        scope = document_scope.resolve(question, titles)
        items = hybrid.retrieve(semantic._ranked, self.uid, DIGEST, question, scope)
        self.assertTrue({r["chunk_id"] for r in items} <= set(keys[:-1]))
        self.assertEqual(items[0]["chunk_id"], keys[-2])
        self.assertAlmostEqual(items[0]["similarity"], 0.0)
        self.translate.assert_not_called()

    def test_limit_beyond_first_neighbors(self):
        self.search("《技术节》演讲最多几分钟", "Each presentation must be at most 12 minutes in length.",
                    "Each presentation must be at most 40 minutes in length.")
        self.rank.assert_not_called()

    def test_filename_candidates_are_scoped(self):
        self.search("《技术节》提交的文件名是什么", "Please upload the completed registration as badge.xml today.",
                    "Upload the completed information in secret.csv instead.")
        self.assertEqual(len(self.rank.call_args.args[1]), 1)
