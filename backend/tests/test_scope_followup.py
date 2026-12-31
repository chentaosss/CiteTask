"""补测并列版本、分组错配、对话指标变化和条件引用。"""
import unittest
from unittest.mock import patch

from app import conversation, cross_document, db, document_scope, generation, reading, reasoning, tables
from app.report_scope import ScopeMismatch
from tests.isolated_app import isolated_app
from tests.test_semantic import DIGEST, account, document, put, vector


class SourcePlanTests(unittest.TestCase):
    titles = [(7, "2032年海运简报"), (8, "2032年铁路简报"), (9, "2031年海运简报")]

    def test_parallel_topics(self):
        q = "按2032年铁路和海运两份简报，铁路、海运运量各多少吨？"
        scope = document_scope.resolve(q, self.titles)
        self.assertEqual(scope.ids, (8, 7))
        rail, sea = cross_document.subquestions(q, scope)
        self.assertIn("铁路运量", rail)
        self.assertNotIn("海运", rail)
        self.assertIn("海运运量", sea)
        self.assertNotIn("铁路", sea)

    def test_year_list_order(self):
        q = "分别查2032和2031年海运简报，货物运量各多少吨？"
        scope = document_scope.resolve(q, self.titles)
        self.assertEqual(scope.ids, (7, 9))
        first, second = cross_document.subquestions(q, scope)
        self.assertNotIn("2031", first)
        self.assertNotIn("2032", second)

    def test_missing_or_duplicate_title(self):
        for q in ("2031年海运和铁路两份简报，运量各是多少？", "2030年和2031年海运简报各有多少船？",
                  "2032年简报怎么说？", "2032年海运和航空两份简报，运量各多少吨？"):
            with self.subTest(q=q), self.assertRaises(ScopeMismatch):
                document_scope.resolve(q, self.titles)
        with self.assertRaises(ScopeMismatch):
            document_scope.resolve("2031年海运简报", self.titles + [(10, "2031年海运简报")])

    def test_option_with_same_name_as_other_command(self):
        titles = [(1, "Tool 8 READ"), (2, "Tool 8 RUN")]
        self.assertEqual(document_scope.resolve("Tool8 READ 的 RUN 和 LOG 默认开启吗？", titles).ids, (1,))
        self.assertEqual(document_scope.resolve("Tool8 READ 与 RUN 分别怎么用？", titles).ids, (1, 2))

    def test_year_without_title_in_one_candidate_family(self):
        rows = [dict(document_id=i, document_title=t, content="每户20元") for i, t in self.titles if "海运" in t]
        self.assertEqual(document_scope.guard("31年每户多少钱？", rows), rows[1:])
        with self.assertRaises(ScopeMismatch):
            document_scope.guard("30年每户多少钱？", rows)
        with self.assertRaises(ScopeMismatch):
            document_scope.guard("31年每户多少钱？", rows + [dict(rows[1], document_id=15)])

    def test_product_word_boundary(self):
        titles = [(1, "PostgreSQL 19 SET"), (2, "PostgreSQL 19 RESET"), (3, "PostgreSQL 20 RESET")]
        self.assertEqual(document_scope.resolve("PG19 中 RESET 的作用？", titles).ids, (2,))
        self.assertEqual(document_scope.resolve("When is RESET used in PostgreSQL 20?", titles).ids, (3,))
        with self.assertRaises(ScopeMismatch):
            document_scope.resolve("PG21 RESET 说明", titles)


class EvidenceTests(unittest.TestCase):
    def rows(self, *lines):
        return [dict(content=line, document_id=3, document_title="月报", position=i)
                for i, line in enumerate(lines, 1)]

    def test_count_to_ratio_to_points(self):
        rows = self.rows("外出学员总量20人。线上学习人数占外出学员比重为45%，比上年增加3个百分点。分区域看，东部地区占23%。")
        prior = conversation.Turn("《月报》，外出学员总量是多少人？", rows)
        titles = [(3, "月报")]
        q, _ = conversation.resolve("这批外出的人里线上学习占比多少？", [prior], titles)
        q2, _ = conversation.resolve("这个比例比上年变了几个百分点？", [conversation.Turn(q, rows)], titles)
        for query in (q, q2):
            topic = document_scope.resolve(query, titles).topic
            self.assertIn("外出学员中线上学习", topic)
            body, refs = reading.statistic(topic, rows)
            self.assertIn("45%", body)
            self.assertIn("3个百分点", body)
            self.assertNotIn("23%", body)
            self.assertEqual(refs, rows)

    def test_region_only_or_missing_change(self):
        q = "全体学员中线上学习占比比上年变了几个百分点？"
        for s in ("南部地区线上学习人数占全体学员比重为42%，比上年增加9个百分点。",
                  "线上学习人数占全体学员比重为42%。", "线上学习人数占新学员比重为42%，比上年增加9个百分点。"):
            with self.subTest(s=s), self.assertRaises(ScopeMismatch):
                reading.statistic(q, self.rows(s))

    def test_growth_versus_length(self):
        self.assertIsNone(reasoning.operation("月均营业收入增长多少？"))
        self.assertEqual(reasoning.operation("主桥比引桥长多少米？"), "差值")

    def test_conditional_switch_is_not_a_negative_action(self):
        rows = self.rows("If a directory is given, -x is irrelevant. All matching items are processed.")
        answer, mode = generation.checked_answer("给了目录时 -x 会怎样？", "不处理任何文件", rows)
        self.assertEqual(mode, "excerpt")
        self.assertIn("All matching items", answer)

    def test_optional_argument_does_not_require_explicit_value(self):
        rows = self.rows("TRACE [boolean]", "This switch may only be used when DEBUG is on. It defaults to false.")
        answer, mode = generation.checked_answer("TRACE 默认是什么，依赖什么？", "必须显式设置为 TRUE。", rows)
        self.assertEqual(mode, "excerpt")
        self.assertIn("DEBUG", answer)
        self.assertNotIn("必须", answer)

    def test_heading_is_not_the_default_behavior(self):
        rows = self.rows("RUN", "Executes one task.", "Normally this runs all pending tasks.")
        result = cross_document.prioritize("默认处理对象是什么", rows)
        self.assertEqual(result, [rows[2], rows[1]])

    def test_example_is_not_a_rule(self):
        with self.assertRaises(generation.UnsupportedAnswer):
            generation.checked_answer("默认使用什么级别？", "3", self.rows("SET level = 3;"))
        self.assertTrue(reading.statement_block("START;\nCHECK;\nEND;", 3))
        self.assertFalse(reading.statement_block("START;\nCHECK;\nEND;", 2))

    def test_year_units_and_missing_column(self):
        rows = self.rows("表6 储量", "单位：吨", "类别 | 2030年 | 2031年", "精矿 | 8 | 12")
        q = "表6精矿2030、2031年各多少吨？"
        answer, refs, _ = tables.answer(q, tables.locate(q, rows))
        self.assertIn("2030年为8吨", answer)
        self.assertEqual([r["position"] for r in refs], [2, 3, 4])
        for other in (q.replace("2031", "2032"), q.replace("吨", "万吨"), q.replace("表6", "表7")):
            self.assertIsNone(tables.answer(other, tables.locate(other, rows)))

    def test_broken_or_ambiguous_table(self):
        q = "表1西站用电量多少度？"
        rows = self.rows("表1 监测", "站点 | 用电量（度）", "西站 | 13", "西站 | 14")
        self.assertFalse(tables.locate(q, rows))
        self.assertFalse(tables.locate(q, rows[:2] + rows[3:]))
        rows[2]["document_id"] = 4
        self.assertFalse(tables.locate(q, rows[:3]))


class TableApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        self.enterContext(patch("app.ollama.model_digest", return_value=DIGEST))
        self.enterContext(patch("app.ollama.embed", return_value=[vector(1, 0)]))
        self.enterContext(patch("app.ollama.chat", side_effect=AssertionError("不能让模型猜表头")))
        self.lines = ["表4 家庭用水", "指标 | 绝对量（吨） | 名义增长（%）", "（一）城镇居民 | 43 | 5",
                      "清洁 | 17 | 4", "（二）农村居民 | 56 | 8", "清洁 | 26 | 7"]

    def ask(self, skip=(), query="《用水调查》表4农村居民清洁多少吨、名义增速百分之几？"):
        with self.app.app_context():
            uid, headers = account()
            other, _ = account()
            for user in (uid, other):
                lines = self.lines if user == uid else self.lines[:-1] + ["清洁 | 99 | 90"]
                for pos, key in enumerate(document(user, "用水调查", lines), 1):
                    put(key, vector(1, 0), version=2 if user == uid and pos in skip else 1)
            db.session.commit()
        res = self.client.post("/api/qa", headers=headers, json={"query": query})
        self.assertEqual(res.status_code, 200, res.json)
        return res.json["data"]

    def test_group_and_header_cited(self):
        data = self.ask()
        self.assertEqual(data["status"], "answered")
        self.assertIn("26吨", data["answer"])
        self.assertIn("7%", data["answer"])
        self.assertEqual([r["position"] for r in data["citations"]], [2, 5, 6])

    def test_old_vector_or_missing_group_never_falls_back(self):
        for pos in (1, 2, 5, 6):
            with self.subTest(pos=pos):
                data = self.ask(skip=(pos,))
                self.assertIn(data["status"], ("insufficient", "needs_review"))
                self.assertFalse(data["answer"] or data["citations"])
