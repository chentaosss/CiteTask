"""无需模型服务或数据库，检查第 74 步样例边界和引用解析。"""
import json
import unittest
from pathlib import Path

from .generation_eval import EVIDENCE, GUIDED, MODEL, candidates, parse_response, payload, withheld_cases
from .retrieval_eval import load_cases


class GenerationEvalTests(unittest.TestCase):
    def setUp(self):
        self.chunks, self.cases = load_cases()
        self.ranked = candidates(self.cases, self.chunks)
        self.keys = self.ranked["Q21"]

    def result(self, refs, answer="实验楼203室，占20%。"):
        return {"model": MODEL, "done": True, "done_reason": "stop",
                "message": {"content": json.dumps({"answer": answer, "citations": refs})}}

    def test_frozen_context_and_no_answer_leakage(self):
        self.assertEqual(len(self.ranked), 30)
        for qid, keys in self.ranked.items():
            _, question, gold, _ = self.cases[qid]
            self.assertTrue(set(gold) <= set(keys))
            request = payload(question, keys, self.chunks)
            data = json.loads(request["messages"][-1]["content"])
            self.assertEqual(request["messages"][-1], payload(
                question, keys, self.chunks, GUIDED)["messages"][-1])
            lines = payload(question, keys, self.chunks, EVIDENCE)["messages"][-1]["content"]
            self.assertEqual(lines.splitlines(), [
                f"[{i}] 《{self.chunks[key][0]}》 {self.chunks[key][1]}"
                for i, key in enumerate(keys, 1)
            ] + ["学生提问：" + question])
            self.assertEqual(set(data), {"问题", "资料"})
            self.assertEqual(data["问题"], question)
            for i, passage in enumerate(data["资料"]):
                title, content = self.chunks[keys[i]]
                self.assertEqual(passage, {"编号": i + 1, "标题": title, "原文": content})

    def test_remove_support_not_question(self):
        probes = list(withheld_cases(self.cases, self.ranked))
        self.assertEqual(len(probes), 4)
        for qid, query, remaining in probes:
            _, original, gold, _ = self.cases[qid]
            self.assertEqual(query, original)
            self.assertEqual(set(remaining), set(self.ranked[qid]) - set(gold))
            fmt = payload(query, remaining, self.chunks)["format"]
            self.assertEqual(fmt["properties"]["citations"]["items"]["enum"],
                             list(range(1, len(remaining) + 1)))

    def test_cross_document_citations(self):
        _, keys = parse_response(self.result([1, 5]), self.keys)
        self.assertEqual(keys, ["C3", "F1"])
        self.assertEqual(parse_response(self.result([], "资料未说明"), self.keys), ("资料未说明", []))

    def test_saved_runs(self):
        root = Path(__file__).resolve().parents[2] / "docs/generation"
        for folder in (root, root / "guided", root / "evidence"):
            rows = json.loads((folder / "results.json").read_text(encoding="utf-8"))
            extra = json.loads((folder / "withheld.json").read_text(encoding="utf-8"))
            summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual([r["qid"] for r in rows], list(self.cases))
            self.assertEqual([(r["qid"], r["query"], r["candidates"]) for r in extra],
                             list(withheld_cases(self.cases, self.ranked)))
            for r in rows:
                self.assertEqual(r["candidates"], self.ranked[r["qid"]])
                self.assertEqual(r["gold"], self.cases[r["qid"]][2])
            for r in rows + extra:
                self.assertTrue(set(r["refs"]) <= set(r["candidates"]))
                self.assertEqual(r["declined"], r["valid"] and r["answer"] == "资料未说明"
                                 and not r["refs"])
            self.assertEqual(summary["valid"], sum(r["valid"] for r in rows))
            self.assertEqual(summary["exact_refs"], sum(
                set(r["refs"]) == set(r["gold"]) and r["valid"] for r in rows if r["gold"]))
            self.assertEqual(summary["refused"], sum(r["declined"] for r in rows if not r["gold"]))
            self.assertEqual(summary["false_refusal"], sum(r["declined"] for r in rows if r["gold"]))
            self.assertEqual(summary["withheld_refused"], sum(r["declined"] for r in extra))

    def test_malformed_and_invalid_ids(self):
        for refs in [[0], [-1], [6], [1, 1], [True], [1.0], ["1"], {}, None]:
            with self.subTest(ids=refs), self.assertRaises(ValueError):
                parse_response(self.result(refs), self.keys)
        for change in [{"done": False}, {"done_reason": "length"}, {"model": "other"},
                       {"message": {"content": "非 JSON"}}, {"message": {"content": "{}"}}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_response(self.result([1]) | change, self.keys)
        with self.assertRaises(ValueError):
            parse_response(self.result([], "   "), self.keys)
