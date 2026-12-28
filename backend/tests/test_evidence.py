"""使用非演示数值和相反条款核对原文推算与拒答。"""
import unittest
from unittest.mock import patch

from app import answer_style, evidence, generation
from app.report_scope import ScopeMismatch


def row(title, content):
    return {"document_title": title, "content": content}


class EvidenceTests(unittest.TestCase):
    def test_penalties_respect_cap_and_preference(self):
        rule = row("考核办法", "迟交一天扣3分，累计最多扣11分。")
        for days, expected in [("二", 6), ("4", 11), ("十二", 11)]:
            with self.subTest(days=days), patch("app.ollama.chat") as chat:
                answer, refs, mode = generation.generate(f"迟交{days}天扣多少分？", [rule], "")
                self.assertEqual((refs, mode), ([rule], "derived"))
                self.assertIn(f"扣{expected}分。", answer.split("按")[0])
                self.assertIn(rule["content"], answer)
                brief, _, _ = answer_style.present(answer, mode, refs, {"answer_detail": "brief"})
                self.assertEqual(brief, answer)
                chat.assert_not_called()

    def test_no_mixed_or_conditional_arithmetic(self):
        rule = "逾期每天扣2分，最多扣10分。"
        for clauses in [[], [rule, "逾期每天扣3分，最多扣9分。"],
                        ["逾期每天扣2分。", "最多扣10分。"], [rule + "请假除外。"]]:
            with self.assertRaises(ScopeMismatch):
                evidence.resolve("逾期三天扣多少分？", [row("规定", c) for c in clauses])

    def test_compare_times_by_value_and_require_both(self):
        q = "期末答辩和中期检查哪个先截止？"
        a = row("期末答辩", "提交截止时间为5月29日8:15。")
        b = row("中期检查", "截止时间为5月29日19:50。")
        self.assertIn("期末答辩先截止", evidence.resolve(q, [b, a])[0])
        for rows in [[a], [a, a, b], [a, row("中期检查", "截止时间为5月29日28:30。")]]:
            with self.assertRaises(ScopeMismatch):
                evidence.resolve(q, rows)

    def test_correction_uses_stage_and_rejects_conflicts(self):
        q = "期末答辩在实验楼203室吗？"
        wrong = row("中期通知", "地点为实验楼203室。")
        right = row("期末通知", "答辩地点为文科楼415室。")
        answer, refs, mode = generation.generate(q, [wrong, right], "")
        self.assertEqual((refs, mode), ([right], "excerpt"))
        self.assertIn("415室", answer)
        self.assertNotIn("203室", answer)
        with self.assertRaises(ScopeMismatch):
            evidence.resolve(q, [right, row("期末调整", "地点为综合楼502室。")])

    def test_incomplete_summary_comparison(self):
        q = "中期和课程设计报告摘要各多少字？"
        with self.assertRaises(ScopeMismatch):
            evidence.resolve(q, [row("报告要求", "摘要不得多于600字。")])
