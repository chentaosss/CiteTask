"""英文长摘录的中文展示。使用独立例句和可重复的故障注入。"""
import copy
import unittest
from unittest.mock import patch

from app import db, document_scope, english_brief as brief, intent, ollama
from app.models import Document
from tests.isolated_app import isolated_app
from tests.test_excerpts import record
from tests.test_semantic import DIGEST, account, document, put, vector

RULE = ("Each talk may last at most 12 minutes. Please check in at the information desk "
        "before the conference begins.")
GATE = ("If a visitor has a valid pass and is accompanied by a member, the visitor may enter "
        "the library through the main entrance.")
OK = {"忠实": True, "完整": True}


def display(q, refs, questions=(), mode="excerpt", prefs=None, plan=None, original=None):
    ids = tuple(dict.fromkeys(r["document_id"] for r in refs))
    scope = document_scope.Scope(ids, q, tuple(f"资料{i}" for i in ids))
    answer = "\n".join(f"《{r['document_title']}》{r['content']}" for r in refs)
    return brief.present(q, original or q, questions, scope, answer, mode, refs, prefs or {}, plan or {})


class BriefTests(unittest.TestCase):
    def test_limit_still_requires_review(self):
        refs = [record(RULE)]
        with patch.object(intent, "_infer", return_value=OK) as infer:
            self.assertEqual(display("发言最多几分钟", refs), ("不超过 12 分钟。", "generated"))
            self.assertEqual(infer.call_count, 1)
            self.assertEqual(infer.call_args.args[2]["原文"], [RULE])
        for raw in ("{}", '{"完整":1,"忠实":true}', '{"完整":false,"忠实":true}', "bad"):
            with patch.object(ollama, "chat", return_value=raw):
                self.assertIn(RULE, display("发言最多几分钟", refs)[0])
        with patch.object(ollama, "chat", side_effect=ollama.GenerationError):
            self.assertIn(RULE, display("发言最多几分钟", refs)[0])

    def test_number_unit_direction_and_default(self):
        for text in ("不超过2分钟。", "至少12分钟。", "不超过12小时。", "不超过-12分钟。",
                     "约12分钟。", "不超过12分钟或15分钟。"):
            self.assertFalse(brief._quantity_ok("最长几分钟", RULE, text), text)
        for body in ("The default is 12 pages.", "We load 12 pages but reserve 15 pages.",
                     "A load of 112 pages.", "An average of 1.12 pages."):
            self.assertFalse(brief._quantity_ok("实际多少页", body, "加载12页。"))
        self.assertTrue(brief._quantity_ok("实际多少页", "The run uses 12 pages (DEFAULT_SIZE is 32).", "加载12页。"))

    def test_compound_preconditions(self):
        refs = [record(GATE)]
        for text in ("访客可以进入。", "持证访客可进入。", "由会员陪同的访客可进入。"):
            with patch.object(intent, "_infer", side_effect=[{"回答": text}, OK]):
                self.assertIn(GATE, display("谁能进馆", refs)[0])
        text = "持有效通行证且有会员陪同的访客可从正门进馆。"
        with patch.object(intent, "_infer", side_effect=[{"回答": text}, OK]):
            self.assertEqual(display("谁能进馆", refs), (text, "generated"))

    def test_multiple_steps_and_separate_conditions(self):
        refs = [record("Call closeValve before starting the pump."),
                record("If the pressure drops, call stopPump immediately.", 2)]
        for text in ("先调用closeValve，再启动泵。", "若压力下降，调用stopPump。", "先调用stopPump再调用closeValve。"):
            with patch.object(intent, "_infer", side_effect=[{"回答": text}, OK]):
                self.assertEqual(display("如果要启动泵，如何操作", refs)[1], "excerpt")
        with patch.object(intent, "_infer", side_effect=[
                {"回答": "先启动泵再调用closeValve，若压力下降则调用stopPump。"}, {**OK, "忠实": False}]):
            self.assertEqual(display("若要启动泵，如何操作", refs)[1], "excerpt")

    def test_unsupported_terms_negation_and_fake_references(self):
        body = "Guests must not share their Aurora keys with visitors, including visiting lecturers."
        for text in ("来宾可以分享Aurora密钥。", "来宾不得分享Orion密钥。", "禁止分享[2]。", "禁止分享。\n管理员"):
            self.assertFalse(brief._faithful("可以分享吗", [record(body)], text))
        self.assertTrue(brief._faithful("可以分享吗", [record(body)], "来宾不得向访客分享Aurora密钥。"))

    def test_preserve_explicit_style_and_complex_requests(self):
        refs = [record(RULE)]
        with patch.object(intent, "_infer") as infer:
            for q in ("请详细说明", "用英文回答", "给我原文", "列出命令和代码", "比较两次的实际时长",
                      "导出文件名是什么", "What is the limit?", "《资料1》What is the limit?"):
                self.assertIn(RULE, display(q, refs)[0])
            for kw in (dict(prefs={"answer_detail": "expanded"}), dict(plan={"detail": "expanded"}),
                       dict(plan={"order": "tasks_first"}), dict(prefs={"answer_order": "tasks_first"}),
                       dict(mode="generated"), dict(mode="derived")):
                self.assertIn(RULE, display("最多几分钟", refs, **kw)[0])
            self.assertIn(RULE, display("最多几分钟", [record(RULE + " Except on Sundays.")])[0])
            infer.assert_not_called()

    def test_mixed_documents_retain_labels_and_identity(self):
        refs = [record("现场在北楼登记。"), record(RULE, 2, 2)]
        snapshot = copy.deepcopy(refs)
        with patch.object(intent, "_infer", return_value=OK) as infer:
            text, mode = display("两份资料各怎么规定", refs, ("在哪里登记", "发言最多几分钟"))
            self.assertEqual((mode, text), ("generated", "[1] 《资料1》现场在北楼登记。\n[2] 《资料2》不超过 12 分钟。"))
            self.assertEqual(infer.call_args.args[2]["原文"], [RULE])
            self.assertEqual(refs, snapshot)
            self.assertEqual(display("谁能参加", refs)[1], "excerpt")

    def test_one_failed_subquestion_keeps_whole_answer(self):
        refs = [record(RULE), record(RULE.replace("12", "19"), 2, 2)]
        with patch.object(intent, "_infer", side_effect=[OK, None]):
            text, mode = display("发言限制", refs, ("最多几分钟", "最长几分钟"))
            self.assertEqual(mode, "excerpt")
            for ref in refs:
                self.assertIn(ref["content"], text)

    def test_same_wording_keeps_two_citations(self):
        refs = [record(RULE), record(RULE, 2, 2)]
        with patch.object(intent, "_infer", return_value=OK) as infer:
            text, mode = display("各自最多几分钟", refs)
            self.assertEqual(mode, "generated")
            self.assertEqual(text.count("12 分钟"), 2)
            self.assertEqual(infer.call_count, 1)

    def test_strict_bounds_ranges_and_estimates_do_not_become_exact(self):
        for expression in ("under 12", "approximately 12", "8 to 12", "8–12", "< 12"):
            body = f"During the summer session the presentation will last {expression} minutes."
            self.assertFalse(brief._quantity_ok("发言时长是多少分钟", body, "12 分钟。"))

    def test_distinct_values_or_roles_keep_original(self):
        rows = [record("The prototype uses 6 pages. The default setting reserves 14 pages for each trial.")]
        for answer in ("6 页。", "14 页。", "6 页，默认14页。"):
            with patch.object(intent, "_infer", side_effect=[{"回答": answer}, OK]):
                self.assertEqual(display("实际使用多少页", rows)[1], "excerpt")

    def test_invalid_translation_or_truncated_input(self):
        refs = [record(GATE)]
        for raw in ('{"回答":null}', '{"回答":"持证且有人陪同。","编号":1}', '{"回答":"\\ud800"}'):
            with patch.object(ollama, "chat", return_value=raw):
                self.assertIn(GATE, display("谁可以进馆", refs)[0])
        with patch.object(intent, "_infer") as infer:
            self.assertEqual(display("谁可以进馆", [record(GATE * 32)])[1], "excerpt")
            infer.assert_not_called()

    def test_read_in_order_without_reordering_citations(self):
        a = record("Call openLatch before connecting the line.", 1)
        b = record("If the lamp is red, call resetValve before connecting.", 2)
        refs = [b, a]
        text = "先调用openLatch；若灯为红色则调用resetValve，然后接线。"
        for passed in (True, False):
            audit = {**OK, "每个动作的对象、顺序和触发条件都正确": passed}
            with patch.object(intent, "_infer", side_effect=[{"回答": text}, audit]) as infer:
                result, mode = display("接线前如何操作？", refs)
                self.assertEqual(mode, "generated" if passed else "excerpt")
                self.assertEqual(infer.call_args.args[2]["原文"], [a["content"], b["content"]])
                self.assertEqual(refs, [b, a])
                if passed:
                    self.assertEqual(result, text)


class BriefApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        with self.app.app_context():
            uid, self.headers = account()
            self.key, = document(uid, "交流会须知", [RULE])
            put(self.key, vector(1, 0))
            db.session.commit()
        self.enterContext(patch.object(ollama, "model_digest", return_value=DIGEST))
        self.enterContext(patch.object(ollama, "embed", return_value=[vector(1, 0)]))
        self.enterContext(patch.object(intent, "direct_sources", side_effect=lambda q, rows: rows))
        self.enterContext(patch.object(ollama, "chat", return_value='{"忠实":true,"完整":true}'))

    def ask(self, query="《交流会须知》发言最长几分钟？", context=""):
        res = self.client.post("/api/qa", headers=self.headers, json=dict(query=query, context=context))
        self.assertEqual(res.status_code, 200)
        return res.json["data"]

    def test_full_citation_and_context(self):
        with patch("app.memories.enabled_preferences", return_value={"answer_detail": "brief"}):
            data = self.ask()
        ref, = data["citations"]
        self.assertEqual((ref["chunk_id"], ref["content"]), (self.key, RULE))
        self.assertEqual((data["answer"], data["answer_mode"]), ("不超过 12 分钟。", "generated"))
        self.assertEqual(data["applied_preferences"]["answer_detail"], "brief")
        follow = self.ask("《交流会须知》发言最长几分钟？请给出原文", data["context"])
        self.assertEqual(follow["answer_mode"], "excerpt")
        self.assertIn(RULE, follow["answer"])
        self.assertEqual(follow["citations"][0]["chunk_id"], self.key)

    def test_changed_during_review(self):
        def rename(*args, **kwargs):
            db.session.execute(db.update(Document).where(Document.title == "交流会须知").values(title="新须知"))
            db.session.commit()
            return OK
        with patch.object(intent, "_infer", side_effect=rename):
            data = self.ask()
        self.assertEqual(data["status"], "sources_changed")
        self.assertFalse(data["answer"] or data["citations"] or data["candidates"])
