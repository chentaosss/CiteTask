"""分项回答按来源取证，计算与冲突处理不能依赖题号或模型给出的数字。"""
import unittest
from unittest.mock import patch

from app import facets, generation
from app.report_scope import ScopeMismatch


def rows(*lines, doc=1, title="夏夜参观指南"):
    return [dict(document_title=title, document_id=doc, position=i, chunk_id=100*doc+i,
                 content=line) for i, line in enumerate(lines, 1)]


def check(query, source, complete=True):
    titles = tuple(dict.fromkeys(r["document_title"] for r in source))
    spec = facets.plan(query, titles)
    assert spec is not None, query
    return facets.collect(spec, query, source, complete=complete)


class FacetTests(unittest.TestCase):
    def test_price_and_specific_question(self):
        source = rows("报名费为39.5元。", "参观时间为20:00。", "车费12.8元。")
        chosen, note = check("要多少钱？", source)
        self.assertEqual(chosen, source[::2])
        self.assertIn("若", note)
        self.assertIn("52.3元", note)
        self.assertEqual(check("车费呢？", source), ([source[2]], ""))
        self.assertEqual(check("要多少钱？", source, False)[1], "")

    def test_independent_price_guards(self):
        for restriction in ("报名费包含材料费。", "材料费可抵扣报名费。", "材料费免缴。"):
            source = rows("报名费30元。", restriction, "材料费为5元。")
            self.assertEqual(check("收费标准是什么？", source), (source, ""))
            with self.assertRaises(ScopeMismatch):
                check("报名费和材料费加起来多少钱？", source)

    def test_direct_calculation_and_due_are_different(self):
        source = rows("注册费30元。", "课程费150元。")
        self.assertIn("180元", check("注册费和课程费合计多少？", source)[1])
        with self.assertRaises(ScopeMismatch):
            check("我一共需要交多少钱？", source)
        source = rows("须缴纳注册费30元。", "自选材料费15元。")
        self.assertEqual(check("我实际要缴多少钱？", source), (source[:1], "原文明示的必缴项合计30元。"))

    def test_choices_and_refundable_deposit_are_not_additive(self):
        for lines in [("押金100元。", "租金10元。"), ("成人票价90元。","儿童票价45元。"),
                      ("学费为300元。", "材料费每人20元。"), ("学费300元。", "可选的住宿费80元。")]:
            self.assertEqual(check("费用明细？", rows(*lines))[1], "")

    def test_match_metrics_not_position(self):
        first = rows("交通费13元。", "保险费22元。")
        second = rows("保险费20元。", "交通费18元。", doc=2, title="雨天参观指南")
        selected, note = check("费用相差多少？", first+second)
        self.assertEqual(len(selected), 4)
        self.assertIn("交通费相差5元", note)
        self.assertIn("保险费相差2元", note)
        with self.assertRaises(ScopeMismatch):
            check("费用相差多少？", first+second[:1])
        self.assertIsNone(facets.plan("保险费合计多少元？", ("第一份","第二份")))

    def test_same_field_conflicts(self):
        for question, parts in [("费用？", ("学费为30元。", "学费为50元。")),
                                ("时间安排呢？", ("签到时间为17:40。","签到时间为17:35。")),
                                ("地点呢？", ("集合地点在山门。","集合地点在东门。"))]:
            with self.assertRaises(ScopeMismatch):
                check(question, rows(*parts))

    def test_schedule_not_duration(self):
        source = rows("集合时间为08:30。", "活动时长为90分钟。", "参观结束时间为11:40。")
        self.assertEqual(check("重要时间节点有哪些？", source), (source[::2],""))
        self.assertIsNone(facets.plan("集合时间是几点？"))
        self.assertIsNone(facets.plan("什么时候开始报名？"))
        self.assertIsNone(facets.plan("不含住宿费的费用是多少？"))

    def test_score_and_conditions(self):
        source = rows("参赛者须持有学生证。", "现场展示占45分。", "展示限时3分钟。", "答辩占55分。")
        self.assertEqual(check("评分标准是什么？", source), (source[1::2],""))
        self.assertEqual(check("参赛要满足哪些条件？", source[:2]), (source[:1],""))

    def test_limits_and_stage(self):
        with self.assertRaises(ScopeMismatch):
            check("要交哪些材料？", rows(*(f"需提交附件{i}。" for i in range(13))))
        with self.assertRaises(generation.UnsupportedAnswer):
            generation.checked_answer("期末", "", rows("中期检查时交进度表。"), rechecked=True)

    def test_model_returns_only_existing_evidence(self):
        source = rows("可借三脚架。", "不得将灯架带出。", "开放至九点。")
        with patch("app.intent._infer",return_value={"编号":[1,2]}):
            self.assertEqual(check("可以借用哪些器材？", source),(source[:2],""))
        for ids in ([0], [True], [2,2], [4]):
            with patch("app.intent._infer",return_value={"编号":ids}), self.assertRaises(ScopeMismatch):
                check("可以借用哪些器材？", source)
