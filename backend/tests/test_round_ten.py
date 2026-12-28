"""混合检索、范围、意图、记忆与追问的独立合同测试。"""
import unittest
from unittest.mock import patch

from app import (conversation, custom_style, document_scope, generation, hybrid, intent,
                 memory_suggestions, reasoning, references)
from app.report_scope import ScopeMismatch


def record(n, body, title="账号4.2说明", key=1):
    return dict(document_id=key, document_title=title, position=n, content=body,
                similarity=0.72, chunk_id=n)


class RangeTests(unittest.TestCase):
    titles = [(1, "账号4.2说明"), (2, "账号4.20说明"), (3, "中文开发指南"),
              (4, "系统架构"), (5, "数据库基础"), (6, "2025年版选课办法")]

    def test_explicit_prefix_prevents_secondary_binding(self):
        rows = [(1,"物理实验手册"),(2,"研究计划")]
        self.assertEqual(document_scope.resolve("根据实验手册，研究计划怎么写？",rows).ids,(1,))

    def test_short_words(self):
        self.assertFalse(document_scope.aliases("中文数据库系统的定义", dict(self.titles).values()))

    def test_version_boundary(self):
        for suffix, expected in [("仅引4.2版",1), ("只引4.20版",2), ("请看2025年版",6)]:
            self.assertEqual(document_scope.resolve("条款是什么？"+suffix, self.titles).ids,(expected,))
        with self.assertRaises(ScopeMismatch):
            document_scope.resolve("只引4.21版", self.titles)
        with self.assertRaises(ScopeMismatch):
            document_scope.resolve("《账号4.2说明》，只引4.20版", self.titles)
        self.assertFalse(document_scope.resolve("价格为4.2元吗", self.titles).ids)

    def test_ambiguous_version(self):
        with self.assertRaises(ScopeMismatch):
            document_scope.resolve("只引4.2版", self.titles+[(7,"支付4.2说明")])

    def test_split_and_shared(self):
        scope = document_scope.resolve("《甲册》和《乙册》", [(1,"甲册"),(2,"乙册")])
        prompts, split = hybrid.topics("《甲册》仓库在哪，《乙册》谁是负责人？",scope)
        self.assertTrue(split)
        self.assertNotIn("仓库",prompts[1])
        self.assertFalse(hybrid.topics("《甲册》和《乙册》要求的时间？",scope)[1])

    def test_definition_and_neighbor(self):
        row, explanation = record(7,"io.flush(stream)"), record(8,"失败返回 False。")
        items = hybrid.rerank("flush返回什么", [record(2,"flushed 属性"),row],[row],
                              [explanation,record(8,"其他资料",key=2)], ["flush"])
        self.assertEqual(items[:2],[row,explanation])
        self.assertEqual({r["document_id"] for r in items},{1})

    def test_paged_number(self):
        left,right = record(8,"累计不能超过20"),record(9,"分钟。")
        self.assertIn(right,hybrid.rerank("累计时长", [left], [],[right], []))

    def test_model_does_not_override_explicit_math(self):
        with patch("app.intent._infer",return_value={"任务":"读取"}) as infer:
            self.assertFalse(intent.lookup("两个会场容量相差多少？","差值"))
            infer.assert_not_called()
            self.assertTrue(intent.lookup("活动总时长上限？","合计"))

    def test_duration_equality_is_not_lookup(self):
        with patch("app.intent._infer", return_value={"任务": "读取"}) as model:
            self.assertFalse(intent.lookup("两段录音时长一样吗？","相等"))
            model.assert_not_called()

    def test_observation_is_not_a_bound(self):
        with self.assertRaises(generation.UnsupportedAnswer):
            generation.checked_answer("允许的最小值是多少？","实际记录 12", [record(3,"实际记录 12")])
        generation.checked_answer("允许的最大值是多少？","最多 15", [record(5,"最多 15")])

    def test_table(self):
        rows = [record(4,"实验操作 | 12分 | 演示"),record(5,"原理说明 | 18分 | 口述")]
        value, cited = reasoning.solve("实验操作加上原理说明共多少分？", rows)
        self.assertIn("30分",value)
        self.assertEqual(cited,rows)
        self.assertIsNone(reasoning.table_result("实验操作和原理说明合计",rows+[rows[0]],"合计"))
        self.assertIsNone(reasoning.table_result("实验操作和原理说明合计",
            [rows[0],dict(rows[1],document_id=2)],"合计"))

    def test_cross_document_attribute_is_not_object(self):
        turn = conversation.Turn("《甲》和《乙》对中文标题各有何规定",
            [record(1,"中文标注说明","甲"),record(2,"中文标题不宜太长","乙",2)])
        self.assertFalse(any(s.name for s in references.subjects(turn)))

    def test_pending_is_not_a_fact(self):
        titles = [(1,"湖边公园"),(2,"城市公园")]
        pending = {"focus":[[1,"湖边公园","stamp"],[2,"城市公园","stamp"]]}
        q,h = conversation.resolve("后者的入口呢？",[],titles,pending)
        self.assertIn("《城市公园》",q)
        self.assertFalse(h)
        with self.assertRaises(ScopeMismatch):
            conversation.resolve("它的入口呢？",[],titles,pending)

    def test_reason_and_reuse(self):
        text = "我常在地铁上看，以后请分段回答"
        with patch("app.memory_suggestions._extract",return_value={"分类":"长期偏好","摘录":text}):
            self.assertEqual(memory_suggestions.suggest(text,[],[]),"以后请分段回答")
            self.assertIsNone(memory_suggestions.suggest(text+"，不要存档",[],[]))

    def test_deadline_trigger(self):
        with patch("app.custom_style._understand") as model:
            self.assertEqual(custom_style.interpret(["问到截止日期时请考我"],"报告用什么纸？","白纸"),
                             {"memory_status":"no_match"})
            model.assert_not_called()

