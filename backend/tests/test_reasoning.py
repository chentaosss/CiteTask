"""第六轮开发用例。与正式独立集的资料、计算结果分开。"""
import unittest
from unittest.mock import patch

from app import answer_style, generation, quantities, reasoning
from app.report_scope import ScopeMismatch


def fact(title, content):
    return dict(document_title=title, content=title + content)


A = fact("枫叶号", "发车时间为2032年2月28日23:52。")
B = fact("紫荆号", "发车时间为2032年3月1日00:12。")
P = fact("枫叶号", "票价为28.6元。")
Q = fact("紫荆号", "票价为39.5元。")
T = fact("枫叶号", "用时1小时。")
U = fact("紫荆号", "用时90分钟。")
ROWS = [A, B, P, Q, T, U]


class CalculationTests(unittest.TestCase):
    def test_leap_day_and_order(self):
        answer, refs, mode = generation.generate("紫荆与枫叶发车时间差多少分钟？", ROWS, "")
        self.assertIn("1460分钟", answer)
        self.assertIn("枫叶发车时间比紫荆早", answer)
        self.assertEqual(refs, [B, A])
        self.assertEqual(mode, "derived")

    def test_missing_year_is_not_inferred(self):
        for body in ["发车2月28日23:10", "发车00:00", "发车2031年2月29日00:15"]:
            with self.subTest(body=body), self.assertRaises(ScopeMismatch):
                reasoning.solve("枫叶与紫荆发车时间相差多久？", [A, fact("紫荆号", body)])

    def test_deadline_before_equal_after(self):
        row = fact("研修报名", "截止时间为2033年1月1日00:00。")
        for moment, expected in [("2032年12月31日23:45", "尚未截止"),
                                 ("2033年1月1日00:00", "边界规定"), ("2033年1月1日00:05", "已过")]:
            self.assertIn(expected, reasoning.solve(f"研修报名{moment}还来得及吗？", [row])[0])

    def test_money_exact_no_cost_mixing(self):
        value, refs = reasoning.solve("紫荆、枫叶的票价一共是多少？", ROWS + [fact("紫荆号", "押金20元。")])
        self.assertIn("68.1元", value)
        self.assertEqual(refs, [Q, P])
        with self.assertRaises(ScopeMismatch):
            reasoning.solve("枫叶与紫荆住宿费相差多少元？", ROWS)

    def test_titles_do_not_supply_extra_numbers_or_metrics(self):
        rows = [dict(row, document_title=row['document_title']+"2027列车时刻表") for row in ROWS]
        names = "《枫叶号2027列车时刻表》和《紫荆号2027列车时刻表》"
        price, refs = reasoning.solve(names + "票价合计多少元？", rows)
        self.assertIn("68.1元", price)
        self.assertEqual({r['content'] for r in refs}, {P['content'], Q['content']})
        filtered, refs = reasoning.solve(names + "谁票价低于39.5元且用时不超过90分钟？", rows)
        self.assertIn("符合", filtered)
        self.assertEqual(len(refs), 4)
        with self.assertRaises(ScopeMismatch):
            reasoning.solve(names + "票价和用时合计多少元？", rows)
        self.assertIsNone(reasoning.operation("《年度合计表》中有哪些条目？"))

    def test_unit_conversion(self):
        for a, b, unit, total in [("0.9公斤", "50克", "克", "950"),
                                  ("12毫升", "0.6升", "升", "0.612"),
                                  ("1.3公里", "500米", "米", "1800"),
                                  ("18分钟", "1小时", "小时", "1.3")]:
            rows = [fact("蓝色", a), fact("绿色", b)]
            self.assertIn(total + unit, reasoning.solve(f"蓝色与绿色合计多少{unit}？", rows)[0])
        self.assertIn("60分钟", reasoning.solve("枫叶用时换成分钟？", ROWS)[0])
        self.assertEqual(quantities.show(quantities.number("1", "分钟").value, "时长", "小时"), "1/60小时")

    def test_bad_inputs(self):
        for body in ["-50克", "150至350元", "2小时15分钟", "约3元", "2031年2月29日12:09", "24:10", "2元/人"]:
            with self.subTest(body=body), self.assertRaises(ScopeMismatch):
                quantities.read(fact("绿洲", body))
        for rows in [[P, U], [T, Q], [P, Q, fact("紫荆号", "票价36元")]]:
            with self.assertRaises(ScopeMismatch):
                reasoning.solve("枫叶和紫荆票价相差多少元？", rows)

    def test_all_four_sources_and_strict_inequality(self):
        for price, duration, expected in [("低于", "不超过", "只有枫叶"), ("不超过", "不超过", "两者都符合"),
                                          ("低于", "低于", "只有枫叶"), ("低于", "超过", "两者都不符合")]:
            q = f"枫叶和紫荆哪个票价{price}39.5元且用时{duration}90分钟？"
            rows = reasoning.prioritize(q, ROWS + [fact("晴空号", "用时12分钟")])
            value, refs = reasoning.solve(q, rows)
            self.assertIn(expected, value)
            self.assertEqual(refs, [P, T, Q, U])

    def test_relative_time_and_equal_units(self):
        rows = [fact("小河站", "截止时间为2030年1月2日09:00"),
                fact("江湾站", "截止时间为2030年1月2日10:15")]
        self.assertIn("75分钟", reasoning.solve("小河站比江湾站提前多久截止？", rows)[0])
        self.assertIn("1.25小时", reasoning.solve("小河站与江湾站的截止时间差是几小时？", rows)[0])
        self.assertIsNone(reasoning.operation("小河站提前多久检票？"))
        rows = [fact("小河站", "用时90分钟"), fact("江湾站", "用时1.5小时")]
        self.assertIn("两者相同", reasoning.solve("小河站和江湾站用时一样吗？", rows)[0])
        self.assertIn("小河站比江湾站长30分钟", reasoning.solve(
            "小河站和江湾站用时哪个更久，差多少分钟？", [rows[0], fact("江湾站", "用时1小时")])[0])

    def test_incomplete_filter_rejected(self):
        for q in ["枫叶和紫荆哪个票价低于40元且用时不超过2小时？", "枫叶和紫荆票价低于40元或用时长于50分钟？"]:
            with self.assertRaises(ScopeMismatch):
                reasoning.solve(q, ROWS[:-1])

    def test_same_units_different_metrics(self):
        with self.assertRaises(ScopeMismatch):
            reasoning.solve("枫叶全程和紫荆步行时间相差多少米？", [fact("枫叶号", "全程500米"), U])
        with self.assertRaises(ScopeMismatch):
            reasoning.solve("枫叶和紫荆费用差多少？", [P, fact("紫荆号", "押金30元")])
        with self.assertRaises(ScopeMismatch):
            reasoning.solve("枫叶和紫荆发车时间差多少分钟？", [A, fact("紫荆号", "到达时间2032年3月1日00:12。")])
        self.assertIsNone(reasoning.operation("短片最长几分钟？"))

    def test_exclusive_rules_keep_both_sources(self):
        rows = [fact("甲场", "允许打印件。"), fact("乙场", "只接受原件。")]
        answer, mode = generation.checked_answer("复印件能用吗？", "甲场可以，乙场不可以。", rows)
        self.assertEqual(mode, "excerpt")
        self.assertIn("只接受原件", answer)

    @patch("app.ollama.chat", return_value='{"属性":"时间","编号":[1,2],"对象":["布展","撤展"]}')
    def test_two_events_from_same_document(self, model):
        rows = [fact("工艺集市", "布展08:10"), fact("工艺集市", "撤展09:27")]
        self.assertIn("77分钟", reasoning.solve("工艺集市布展和撤展相隔多少分钟？", rows)[0])
        model.return_value = '{"属性":"时间","编号":[1,2],"对象":["布展","开幕"]}'
        with self.assertRaises(ScopeMismatch):
            reasoning.solve("工艺集市布展和开幕相隔多少分钟？", rows)

    def test_style_keeps_distinct_clauses_and_citations(self):
        def tidy(text):
            return answer_style.concise(text, "generated", [])
        clause = "书法活动由李老师负责。"
        self.assertEqual(tidy(clause * 2), clause)
        extra = "因此，书法活动改到周日。"
        self.assertEqual(tidy(clause + extra), clause + extra)
        self.assertEqual(tidy("书法活动由李老师负责，不是周老师。因此，书法活动不是周老师。"),
                         "书法活动由李老师负责，不是周老师。")
        self.assertEqual(answer_style.concise("《枫叶号》" + A["content"], "excerpt", [A]), A["content"])
