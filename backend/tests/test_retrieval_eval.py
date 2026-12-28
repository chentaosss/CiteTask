"""离线检查检索指标和随项目保存的第 70 步实测数据。"""
import csv
import math
import unittest
from pathlib import Path

from .retrieval_eval import MODES, gate_errors, load_cases, metrics, rank


class RetrievalTests(unittest.TestCase):
    def test_cosine_order_and_tie(self):
        vectors = {"D": [-1, 0], "C": [0, 3], "B": [6, 8], "A": [3, 4], "E": [2, 0]}
        self.assertEqual(rank([5, 0], vectors),
                         [("E", 1), ("A", 0.6), ("B", 0.6), ("C", 0), ("D", -1)])

    def test_partial_evidence_and_empty_labels(self):
        cases = {"one": ("", "", ["A"], ""), "two": ("", "", ["A", "B"], ""),
                 "none": ("", "", [], "")}
        rankings = {"one": [("A", 0.5), ("B", 0.4)],
                    "two": [("B", 0.49), ("A", 0.3)],
                    "none": [("B", 0.5), ("A", 0.1)]}
        self.assertEqual(metrics(cases, rankings, 1), (2, 1, 2))
        self.assertEqual(metrics(cases, rankings, 2), (2, 2, 2))
        self.assertEqual(gate_errors(cases, rankings, 0.5), (["two"], ["none"]))

    def test_saved_rankings(self):
        chunks, cases = load_cases()
        self.assertEqual((len(chunks), len(cases)), (30, 30))
        self.assertEqual([sum(len(c[2]) == n for c in cases.values()) for n in range(3)],
                         [8, 18, 4])
        folder = Path(__file__).resolve().parents[2] / "docs" / "retrieval"
        runs = {mode: {qid: [] for qid in cases} for mode in MODES}
        with (folder / "rankings.csv").open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                key, qid = row["段落"], row["题号"]
                group, query, gold, answer = cases[qid]
                self.assertEqual((row["类型"], row["问题"], row["预期段落"].split(), row["预期答案"]),
                                 (group, query, gold, answer))
                self.assertEqual((row["资料标题"], row["原文"]), chunks[key])
                self.assertEqual(int(row["是否预期"]), int(key in gold))
                ranking = runs[row["方案"]][qid]
                score = float(row["余弦相似度"])
                self.assertTrue(math.isfinite(score) and -1 <= score <= 1)
                self.assertEqual(int(row["排名"]), len(ranking) + 1)
                ranking.append((key, score))
        for rankings in runs.values():
            for ranking in rankings.values():
                self.assertCountEqual([key for key, _ in ranking], list(chunks))
                self.assertEqual(ranking, sorted(ranking, key=lambda x: (-x[1], x[0])))
        # 仅核对仓库中这次实测快照，不作为其他模型的达标线。
        self.assertEqual([metrics(cases, r, k) for r in runs.values() for k in (1, 3, 5)],
                         [(19, 15, 22), (22, 21, 22), (22, 21, 22),
                          (21, 17, 22), (22, 21, 22), (22, 22, 22)])
        self.assertEqual(gate_errors(cases, runs[MODES[1]], 0.7),
                         (["Q01", "Q02", "Q04", "Q05", "Q06"], ["Q24", "Q25", "Q26"]))
