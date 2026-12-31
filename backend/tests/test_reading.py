"""跨语言、版本和数量问法。使用与评测语料无关的样例。"""
import unittest
from unittest.mock import patch

from app import db, document_scope, hybrid, intent, ollama, reading, reasoning, semantic
from app.models import Document
from app.report_scope import ScopeMismatch
from tests.isolated_app import isolated_app
from tests.test_semantic import DIGEST, account, document, put, vector


def row(body, doc=7):
    return dict(document_id=doc, content=body)


class ReadingTests(unittest.TestCase):
    def test_release_and_exact_assignment(self):
        change = row("Changed in version 7.2.1: mode = 2 starts the worker.")
        rows = [row("7.2.10 版本：mode=2 由主线程执行。"), row("7.2.1 版：mode=20 已弃用。"),
                row("7.2.1 版：old_mode=2 停止。"), row("7.3 版：mode=2 恢复到 7.2.1。"), change]
        self.assertEqual(reading.verified("7.2.1补丁把 mode＝2 改成什么", rows), ("", [change]))
        for topic in ("7.2.1补丁 mode=3 的变化", "7.2.11补丁 mode=2 的变化"):
            with self.assertRaises(ScopeMismatch):
                reading.verified(topic, rows)

    def test_multiple_releases_in_order_and_missing_or_conflicting_record(self):
        old = row("在 2.3 版本中：delay 被忽略。")
        new = row("在 2.4 版本中：delay 影响重试。")
        topic = "2.3和2.4中 delay 分别有什么改动"
        self.assertEqual(reading.release_matches(topic, [new, old]), [old, new])
        for group in ([old], [old, new, row("2.4 版：delay 无效。")]):
            with self.assertRaises(ScopeMismatch):
                reading.verified(topic, group)
        self.assertIsNone(reading.verified("为什么2.4中 delay 变了", [new]))
        self.assertIsNone(reading.verified(topic, [old, row(new["content"], 9)]))

    def test_language_and_direction(self):
        upper = row("The training video must not exceed eight minutes in total.")
        lower = row("The training video must be no less than 2 minutes in total.")
        rows = [row("The audio should be at most six minutes in length."), lower,
                row("The training video is limited to 90 seconds."), upper]
        self.assertEqual(reading.english_bounds("视频最长几分钟", rows), [upper])
        self.assertEqual(reading.english_bounds("视频下限是多少分钟", rows), [lower])
        with self.assertRaises(ScopeMismatch):
            reading.verified("视频至少多少小时", rows)
        self.assertIsNone(reading.english_bounds("视频最多几分钟", [row("每人限时三分钟")]))

    def test_quota_requires_both_parts_and_condition(self):
        hit = row("每人限三张通行证，过期的也计入。")
        rows = [row("每人限三张。"), row("作废的计入总数，每人限两张。"),
                row("最多五份，过期仍占用。"), hit]
        self.assertEqual(reading.quota_rows("最多几张，过期也算吗", rows), [hit])
        self.assertIsNone(reading.quota("一人能领几张"))
        self.assertIsNone(reading.quota("过期也算吗"))

    def test_quota_mismatch_and_separate_evidence(self):
        topic = "每人能借几台，过期算不算"
        with self.assertRaises(ScopeMismatch):
            reading.verified(topic, [row("每人可以办理三张卡，过期仍占用名额。")])
        for content in ("每人可借两台。", "借用数量不限。", "每人最多为 10。"):
            self.assertIsNone(reading.verified(topic, [row(content), row("过期还占用名额。")]))
        with patch.object(intent, "direct_sources", return_value=[]), self.assertRaises(ScopeMismatch):
            reading.verified(topic, [row("设备每人三台，过期也计入。")])

    def test_english_alternate_phrasings(self):
        rows = [row("The duration of the video presentation is 12 minutes maximum."),
                row("Your screen recording must not be under 2 hours in duration.")]
        self.assertEqual(reading.english_bounds("视频上限是多少分钟", rows), rows[:1])
        self.assertEqual(reading.english_bounds("录屏最长几小时", rows), [])
        self.assertEqual(reading.english_bounds("录屏最短几小时", rows), rows[1:])

    def test_edition_prefix_requires_unique_source(self):
        titles = [(7, "校园停车登记细则")]
        scope = document_scope.resolve("校园停车第一版能办几张", titles)
        self.assertEqual((scope.ids, scope.topic), ((7,), "第一版能办几张"))
        with self.assertRaises(ScopeMismatch):
            document_scope.resolve("校园停车第一版能办几张", titles + [(8, "校园停车补充说明")])

    def test_operation_word_boundaries(self):
        self.assertIsNone(reasoning.operation("可以免费查重几次"))
        self.assertEqual(reasoning.operation("甲比乙重几千克"), "差值")

    def test_expansion_does_not_invent_numbers(self):
        for reply in (None, {"英文": "Which 5 jobs?", "同义词": []},
                      {"英文": "有哪些任务", "同义词": []}):
            with patch.object(intent, "_infer", return_value=reply):
                self.assertIsNone(intent.english_query("有哪些任务"))
        with patch.object(intent, "_infer", return_value={"英文": "Which jobs?", "同义词": ["tasks", "9 jobs"]}):
            self.assertEqual(intent.english_query("有哪些任务"), "Which jobs? tasks")


class ScopedRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def test_expansion_inherits_scope_and_original_similarity(self):
        with self.app.app_context():
            uid, _ = account()
            other, _ = account()
            body = "A moderator can archive contracts for students upon request."
            keys = document(uid, "服务中心", ["Administrative tasks for the year are listed below."] * 25 + [body])
            for key in keys[:-1]:
                put(key, vector(1, 0))
            for key in (keys[-1], document(uid, "其他说明", [body])[0], document(other, "服务中心", [body])[0]):
                put(key, vector(0.8, 0.6))
            db.session.commit()
            scope = document_scope.resolve("《服务中心》谁能归档合同", db.session.execute(
                db.select(Document.id, Document.title).where(Document.user_id == uid)).all())
            self.enterContext(patch.object(intent, "english_query", return_value="archive contracts moderator"))
            self.enterContext(patch.object(intent, "rank_passages", side_effect=lambda q, rows, **kw: rows))
            for second in ([vector(0, 1)], ollama.EmbeddingError("offline")):
                with patch.object(ollama, "embed", side_effect=[[vector(1, 0)], second]):
                    result = hybrid.retrieve(semantic._ranked, uid, DIGEST, "《服务中心》谁能归档合同", scope)
                scores = {r["chunk_id"]: r["similarity"] for r in result}
                self.assertTrue(scores and set(scores) <= set(keys))
                if isinstance(second, list):
                    self.assertAlmostEqual(scores[keys[-1]], 0.8, places=5)
                else:
                    self.assertNotIn(keys[-1], scores)
