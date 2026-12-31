"""跨资料分问与证据核对。端到端用临时 PostgreSQL，替身仅代替本地推理。"""
import unittest
from unittest.mock import patch

from app import cross_document as cross, db, document_scope, intent
from app.models import Document
from app.report_scope import ScopeMismatch
from tests.isolated_app import isolated_app
from tests.test_semantic import DIGEST, account, document, put, vector


class PlanTests(unittest.TestCase):
    def parts(self, query, titles=("甲册", "乙册")):
        return cross.subquestions(query, document_scope.resolve(query, list(enumerate(titles, 1))))

    def test_split_in_source_order(self):
        self.assertEqual(self.parts("《甲册》和《乙册》，谁是负责人，地点在哪？"),
                         ("谁是负责人", "地点在哪"))
        titles = ["艺术与科学", "乙册", "丙册", "丁册", "戊册"]
        q = "，".join(f"《{name}》规定几天" for name in reversed(titles))
        self.assertEqual(self.parts(q, titles), ("规定几天",) * 5)

    def test_institutions_and_notes(self):
        self.assertEqual(self.parts("湖西大学报名何时截止，山南学院收多少费用？",
                                    ("山南学院招生细则", "湖西大学招生简章")),
                         ("报名何时截止", "收多少费用"))
        s = document_scope.Scope((2, 1), "", ("系统安装说明", "项目采购清单"))
        self.assertEqual(cross.subquestions("采购笔记里选哪个型号，安装笔记里怎么调试？", s),
                         ("怎么调试", "选哪个型号"))
        self.assertFalse(cross.subquestions("安装笔记里怎么调试，安装笔记里何时关机？", s))

    def test_shared_and_joint_are_preserved(self):
        for q in ("《甲册》和《乙册》时间分别是多少？", "《甲册》几天，《乙册》几天，合计多久？",
                  "《甲册》和《乙册》各自在哪报名，何时结束？",
                  "《甲册》多久，《乙册》多久，哪份更长？", "只考虑中期，《甲册》几分，《乙册》几分？",
                  "《甲册》费用多少，《甲册》地点在哪，《乙册》何时截止？"):
            with self.subTest(q=q):
                self.assertFalse(self.parts(q))

    def test_value_and_definition_are_candidates_not_proof(self):
        for question, wanted in [("容量是多少页", "12\npages"),
                                 ("文件怎么交", "电子版交至办公室"),
                                 ("rate的定义是什么", "rate(x) is the growth rate")]:
            group = [dict(content="总览"), dict(content=wanted)]
            self.assertEqual(cross.prioritize(question, group), group[::-1])
        row = dict(document_title="原文", content="总览")
        for obj in ({"回答": "未说明", "编号": [1]}, {"回答": "12", "编号": [2]},
                    {"回答": "12", "编号": [True]}, {"回答": "12", "编号": [1, 1]}, None):
            with patch("app.intent._infer", return_value=obj), self.assertRaises(ScopeMismatch):
                intent.direct_sources("容量多少页", [row])

    def test_title_outside_brackets_and_suffix(self):
        self.assertEqual(self.parts("《艺术与科学》任务书何时提交，《化学》地点在哪？",
                                    ("《艺术与科学》任务书", "化学.pdf")), ("何时提交", "地点在哪"))

    def test_reserve_then_weight_and_redistribute(self):
        groups = [["a", "b", "c"], ["d", "e", "f", "g"], ["h"]]
        self.assertEqual(cross.allocate(groups, ("地点在哪", "何时开门,谁值班", "几天"), 5),
                         list("adheb"))
        self.assertEqual(set(cross.allocate(groups, ("谁", "几天", "多久"), 10)), set("abcdefgh"))
        self.assertEqual(cross.allocate(groups, (), 5), list("adhbe"))

    def test_missing_lead_cannot_be_replaced_by_a_distractor(self):
        s = document_scope.Scope((1, 2), "", ("甲册", "乙册"))
        rows = [dict(document_id=k, chunk_id=n) for n, k in enumerate((1, 2, 2))]
        with self.assertRaises(ScopeMismatch):
            cross.check_leads(s, rows, rows[::2])
        cross.check_leads(s, rows, rows[:2])


class ApiTests(unittest.TestCase):
    query = "《东馆》音频限时多久，《西馆》视频限时多久？"

    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        with self.app.app_context():
            uid, self.headers = account()
            other, _ = account()
            self.east = document(uid, "东馆", ["音频限时8分钟。"])[0]
            self.west = document(uid, "西馆", ["视频限时4分钟。"])[0]
            document(uid, "新馆", ["尚未处理"])
            for k in (self.east, self.west, document(other, "东馆", ["其他用户"])[0],
                      document(other, "北馆", ["隐私"])[0]):
                put(k, vector(1, 0))
            db.session.commit()
        self.enterContext(patch("app.ollama.model_digest", return_value=DIGEST))
        self.embed = self.enterContext(patch("app.ollama.embed",
                                            side_effect=lambda ts, _: [vector(1, 0)] * len(ts)))
        self.review = self.enterContext(patch("app.intent.direct_sources", side_effect=lambda q, group: group))

    def ask(self, q=None):
        response = self.client.post("/api/qa", headers=self.headers, json={"query": q or self.query})
        self.assertEqual(response.status_code, 200)
        return response.json["data"]

    def test_scope_and_local_numbering(self):
        data = self.ask()
        self.assertEqual([r["chunk_id"] for r in data["citations"]], [self.east, self.west])
        self.embed.assert_called_once_with(["音频限时多久", "视频限时多久"], DIGEST)
        self.assertEqual([(c.args[0], [r["chunk_id"] for r in c.args[1]])
                          for c in self.review.call_args_list],
                         [("音频限时多久", [self.east]), ("视频限时多久", [self.west])])

    def test_partial_answer_is_not_published(self):
        self.review.side_effect = lambda q, group: group if "音频" in q else []
        data = self.ask()
        self.assertEqual((data["status"], data["answer"], data["citations"]), ("needs_review", None, []))

    def test_pending_and_other_user_are_not_substitutes(self):
        for name in ("新馆", "北馆"):
            data = self.ask(self.query.replace("西馆", name))
            self.assertEqual(data["status"], "needs_review")
            self.assertFalse(data["answer"] or data["citations"])
        self.review.assert_not_called()

    def test_source_renamed_during_verification(self):
        def review(question, group):
            if "视频" in question:
                with self.app.app_context():
                    db.session.get(Document, group[0]["document_id"]).title = "更名"
                    db.session.commit()
            return group
        self.review.side_effect = review
        data = self.ask()
        self.assertEqual(data["status"], "sources_changed")
        self.assertFalse(data["citations"] or data["answer"] or data["candidates"])
