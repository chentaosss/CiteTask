"""第三轮直接摘录保护。覆盖条件、原文身份、偏好和追问。"""
import unittest
from unittest.mock import patch

from app import answer_style, document_scope, excerpts, generation, db
from app.models import Document
from tests.isolated_app import isolated_app
from tests.test_semantic import DIGEST, account, document, put, vector


def record(body, n=1, doc=1):
    return dict(document_id=doc, document_title=f"资料{doc}", chunk_id=n, position=n, content=body)


def focus(query, refs, topics=()):
    ids = tuple(dict.fromkeys(r["document_id"] for r in refs))
    scope = document_scope.Scope(ids, query, tuple(f"资料{i}" for i in ids))
    original = "\n".join(f"《{r['document_title']}》{r['content']}" for r in refs)
    return excerpts.focus(query, topics, scope, original, refs)


INTRO = "第3届会议的整理和归档由各部门负责人担任，档案由资料馆统一管理。"
END = "其他业务可在服务大厅办理。"
RULE = "会场的演讲时长上限为8分钟。"


class ExcerptTests(unittest.TestCase):
    def test_keep_original_identity(self):
        row = record(INTRO+RULE+END)
        answer, refs = focus("演讲时长上限是多少？", [row])
        self.assertEqual(answer, "《资料1》"+RULE)
        self.assertIs(refs[0], row)
        self.assertEqual(refs[0]["content"], INTRO+RULE+END)
        for order in ("brief", "conclusion_first"):
            prefs = dict(answer_detail="brief", answer_order=order)
            self.assertEqual(answer_style.present(answer, "excerpt", refs, prefs)[0],
                             ("结论\n" if order == "conclusion_first" else "") + RULE)

    def test_exceptions_alternative_values_and_multi_part(self):
        for tail in ("但特邀嘉宾不受限制。", "补充规定以最新公告为准。", "提问限时5分钟。",
                     "其中特别场次不受限制。", "不得超时。", "分组提问的时长另有安排。"):
            row = record(INTRO+RULE+tail)
            self.assertIn(row["content"], focus("演讲时长是多少？", [row])[0])
        for q in ("详细列出演讲时长", "演讲时长多少，在哪里举行？", "演讲时长和地点是什么？"):
            row = record(INTRO+RULE+END)
            self.assertIn(row["content"], focus(q, [row])[0])

    def test_separate_titles_and_numbers(self):
        a = record(INTRO+RULE+END)
        b = record(INTRO+RULE+END, 5, 2)
        answer, refs = focus("两个会场", [a,b], ("演讲时长？", "演讲时长？"))
        self.assertEqual(answer, f"[1] 《资料1》{RULE}\n[2] 《资料2》{RULE}")
        self.assertEqual(refs, [a,b])

    def test_key_value_row_preserves_qualifier_and_value(self):
        text = "| 参数 | 说明 |\n|---|---|\n| width | 默认宽度 50，允许 10 到 90 |\n| height | 默认高度 30，允许 10 到 80 |"
        answer, refs = focus("width默认宽度是什么？", [record(text)])
        self.assertIn("width | 默认宽度 50，允许 10 到 90", answer)
        self.assertNotIn("height", answer)
        self.assertEqual(refs[0]["content"], text)
        table = text.replace("说明", "说明（单位 mm）")
        self.assertIn(table, focus("width默认宽度是什么？", [record(table)])[0])

    def test_keep_neighbors_and_conflicting_codes(self):
        first, second = record("参加活动至少需要20"), record("分钟，包括演讲和讨论。", 2)
        self.assertEqual(focus("参加活动多久？", [first,second])[1], [first,second])
        codes = [record("分配失败时返回-1。"), record("写入错误时返回-2。", 2)]
        self.assertEqual(focus("失败返回什么？", codes)[1], codes)

    def test_duplicate_and_scoring_overview(self):
        line = record("界面设计 | 16分 | 导航层次清楚")
        other = record("范围包含界面设计、交互设计，合计50分。", 2)
        self.assertEqual(focus("界面设计占几分？", [line,other])[1], [line])
        self.assertEqual(focus("界面设计占几分？", [line,record(line["content"], 3)])[1], [line])
        self.assertEqual(focus("界面设计占几分，合计多少分？", [line,other])[1], [line,other])

    def test_no_rewrite_of_other_modes_or_if_recheck_fails(self):
        row = record(INTRO+RULE+END)
        s = document_scope.Scope((1,), "演讲时长", ("资料1",))
        self.assertEqual(excerpts.focus("演讲时长", (), s, "补充说明", [row]), ("补充说明", [row]))
        with patch("app.generation.checked_answer", side_effect=generation.UnsupportedAnswer):
            self.assertIn(row["content"], focus("演讲时长", [row])[0])


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        with self.app.app_context():
            uid, self.headers = account()
            self.key, = document(uid, "会场说明", [INTRO+RULE+END])
            put(self.key, vector(1,0))
            db.session.commit()
        self.enterContext(patch("app.ollama.model_digest", return_value=DIGEST))
        self.enterContext(patch("app.ollama.embed", return_value=[vector(1,0)]))
        self.enterContext(patch("app.ollama.chat", return_value='{"answer":"8分钟","citations":[1]}'))

    def ask(self, context=""):
        res = self.client.post("/api/qa", headers=self.headers,
                               json=dict(query="《会场说明》演讲时长的上限是多少？", context=context))
        self.assertEqual(res.status_code, 200)
        return res.json["data"]

    def test_expanded_and_tasks_preferences(self):
        for prefs in ({"answer_detail":"expanded"}, {"answer_order":"tasks_first"}):
            with patch("app.memories.enabled_preferences", return_value=prefs):
                self.assertIn(INTRO+RULE+END, self.ask()["answer"])

    def test_round_trip_uses_full_original(self):
        data = self.ask()
        self.assertEqual(data["answer"], "《会场说明》"+RULE)
        ref, = data["citations"]
        self.assertEqual((ref["chunk_id"],ref["content"]), (self.key, INTRO+RULE+END))
        with self.app.app_context():
            db.session.get(Document, ref["document_id"]).title = "调整后"
            db.session.commit()
        changed = self.ask(data["context"])
        self.assertEqual(changed["status"], "sources_changed")
        self.assertFalse(changed["answer"] or changed["citations"])
