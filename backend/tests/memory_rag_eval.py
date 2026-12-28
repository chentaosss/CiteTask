"""第 81 步。用本机模型在一次性 PostgreSQL 上对照三种回答设置。"""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from app import memories, ollama
from tests.isolated_app import isolated_app
from tests.retrieval_eval import load_cases
from tests.semantic_eval import seed

# 人工挑选两组边界题，避免只看格式应用总数。其余题按引用与回答内容逐题核对。
ACTION_CASES = {"Q01", "Q02", "Q03", "Q05", "Q07", "Q08"}
FACT_OR_RESTRICTION = {"Q04", "Q06", "Q09", "Q10", "Q11", "Q12", "Q13", "Q14",
                       "Q15", "Q16", "Q17", "Q18", "Q20", "Q21", "Q22"}


def evaluate(app):
    chunks, cases = load_cases()
    with app.app_context():
        _, headers, labels = seed(ollama.model_digest(), False)
    client = app.test_client()

    def call(method, path, **payload):
        result = client.open("/api/" + path, method=method, headers=headers, json=payload or None)
        if result.status_code not in (200, 201):
            raise RuntimeError(result.json)
        return result.json["data"]

    def set_options(order, detail):
        current = {row["preference_key"]: row["id"] for row in call("GET", "memories")["items"]}
        options = {"answer_order": order, "answer_detail": detail}
        for key, value in options.items():
            if key in current:
                call("PUT", f"memories/{current[key]}", value=value)
            else:
                call("POST", "memories", preference_key=key, value=value)
        return options

    original = memories.enabled_preferences
    reads = []

    def trace(user_id):
        snapshot = original(user_id)
        reads.append(snapshot)
        return snapshot

    results, baseline = [], {}
    for group, order, detail in [
        ("默认", None, None), ("待办简明", "tasks_first", "brief"),
        ("结论详细", "conclusion_first", "expanded"),
    ]:
        expected = set_options(order, detail) if order else {}
        for qid, (_, query, gold, _) in cases.items():
            reads.clear()
            with patch.object(memories, "enabled_preferences", trace):
                data = call("POST", "qa", query=query)
            if reads != [expected]:
                raise AssertionError((group, qid, reads))
            refs = [labels[r["chunk_id"]] for r in data["citations"]]
            for item in data["citations"] + data["candidates"]:
                key = labels[item["chunk_id"]]
                if ((item["document_title"], item["content"]) != chunks[key]
                        or item["position"] != int(key[1:])):
                    raise AssertionError("原文或段号发生变化")
            status, body = data["status"], data["answer"]
            applied = data["applied_preferences"]
            if (not gold and (body or applied or refs)) or not applied.items() <= expected.items():
                raise AssertionError((qid, body, applied, refs))
            if status == "answered" and detail and applied.get("answer_detail") != detail:
                raise AssertionError("详略偏好未应用")
            if applied.get("answer_order") == "tasks_first":
                if not body.startswith("待办\n") or not all(chunks[key][1] in body for key in refs):
                    raise AssertionError("待办缺少完整原文")
            if order == "tasks_first" and qid in ACTION_CASES | FACT_OR_RESTRICTION:
                if (applied.get("answer_order") == order) != (qid in ACTION_CASES):
                    raise AssertionError(("行动要求判断错误", qid, body))
            if gold and order == "conclusion_first" and not (body or "").startswith("结论\n"):
                raise AssertionError("缺少结论")
            signature = status, refs, data["context_count"]
            baseline.setdefault(qid, signature)
            results.append({
                "组别": group, "题号": qid, "问题": query, "读取顺序": reads[0].get("answer_order"),
                "读取详略": reads[0].get("answer_detail"), "应用顺序": applied.get("answer_order"),
                "应用详略": applied.get("answer_detail"), "状态": status, "方式": data["answer_mode"],
                "回答": body, "引用": " ".join(refs), "标注": " ".join(gold),
                "状态与引用命中": status == ("answered" if gold else "insufficient") and set(refs) == set(gold),
                "状态引用与上下文数量同默认": signature == baseline[qid],
            })
        print(group, len(cases), "题完成", flush=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out
    with isolated_app() as app:
        rows = evaluate(app)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "answers.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "model": ollama.CHAT_MODEL, "embedding": ollama.MODEL, "requests": len(rows),
        "statuses": Counter(row["状态"] for row in rows),
        "matched": sum(row["状态与引用命中"] for row in rows),
        "same_as_default": sum(row["状态引用与上下文数量同默认"] for row in rows if row["组别"] != "默认"),
        "applied_order": Counter(row["应用顺序"] for row in rows if row["应用顺序"]),
        "applied_detail": Counter(row["应用详略"] for row in rows if row["应用详略"]),
    }
    print(summary)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if summary["matched"] != len(rows) or summary["same_as_default"] != len(rows) * 2 // 3:
        raise SystemExit("存在差异，请核对 answers.csv")


if __name__ == "__main__":
    main()
