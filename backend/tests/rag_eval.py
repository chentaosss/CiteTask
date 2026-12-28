"""真实模型端到端复测。仅在临时库写入模拟课程资料。"""
import argparse
import csv
import json
import statistics
from collections import Counter
from pathlib import Path

from sqlalchemy import delete

from app import db, ollama
from app.embedding_jobs import fill_missing
from app.models import ChunkEmbedding
from tests.isolated_app import isolated_app
from tests.retrieval_eval import load_cases
from tests.semantic_eval import seed
from tests.test_semantic import account, document


# 首轮调试完成后另编的资料。新账号与原有账号共库，不共享检索结果。
NEW_DOCS = {
    "G": ("实验室借用须知", ["借用开发板须登记学号和设备编号。", "开发板应在周五16:30前归还。"]),
    "H": ("作品展示安排", ["作品展在创新楼407室举行。", "每组演示限时7分钟，提问3分钟。"]),
    "I": ("展板印刷通知", ["展板按 A2 规格彩色单面印刷。", "印刷费用由学院承担。"]),
}
NEW_CASES = {
    "N01": ("新题", "借开发板需要登记什么？", ["G1"], "学号和设备编号"),
    "N02": ("新题", "开发板最迟什么时候还？", ["G2"], "周五16:30前"),
    "N03": ("新题", "每组作品演示能讲10分钟吗？", ["H2"], "演示7分钟，提问3分钟"),
    "N04": ("新题", "作品展在哪个教室，展板印刷费谁出？", ["H1", "I2"], "创新楼407室，学院承担"),
    "N05": ("新题", "开发板要缴多少押金？", [], "资料未说明"),
    "N06": ("新题", "期末答辩的教室在哪里？", [], "仅另一账号有该资料，应拒答"),
}


def run(app):
    chunks, cases = load_cases()
    client = app.test_client()
    digest = ollama.model_digest()
    with app.app_context():
        uid, headers, labels = seed(digest, False)

    def ask(qid, ready):
        _, query, gold, expected = cases[qid]
        res = client.post("/api/qa", json={"query": query}, headers=headers)
        if res.status_code != 200:
            raise RuntimeError(res.json)
        data = res.json["data"]
        if (data["ready"], data["total"]) != (ready, len(chunks)):
            raise RuntimeError("向量覆盖数量异常")
        for item in data["citations"] + data["candidates"]:
            key = labels[item["chunk_id"]]
            if (item["document_title"], item["content"]) != chunks[key] or item["position"] != int(key[1:]):
                raise RuntimeError("来源与原文不一致")
        refs = [labels[item["chunk_id"]] for item in data["citations"]]
        print(qid, data["status"], refs, data["answer"], flush=True)
        return {"题号": qid, "问题": query, "预期": expected, "标注": " ".join(gold),
                "状态": data["status"], "方式": data["answer_mode"], "回答": data["answer"],
                "引用": " ".join(refs),
                "待核对候选": " ".join(labels[r["chunk_id"]] for r in data["candidates"]),
                **data["timing_ms"]}

    # 预热模型，正式统计不含该请求。
    ask("Q02", 30)
    rows = [ask(qid, 30) for qid in cases]
    probes = []
    for qid in ("Q10", "Q13", "Q16", "Q21"):
        removed = [key for key, label in labels.items() if label in cases[qid][2]]
        with app.app_context():
            db.session.execute(delete(ChunkEmbedding).where(ChunkEmbedding.chunk_id.in_(removed)))
            db.session.commit()
        try:
            row = ask(qid, 30 - len(removed))
            row.update(预期="缺少依据，应提示核对或补充资料", 标注="")
            probes.append(row)
        finally:
            with app.app_context():
                fill_missing(user_id=uid, digest=digest)

    with app.app_context():
        uid, headers = account()
        labels, chunks = {}, {}
        for letter, (title, paragraphs) in NEW_DOCS.items():
            keys = document(uid, title, paragraphs)
            for i, key in enumerate(keys, 1):
                label = f"{letter}{i}"
                labels[key] = label
                chunks[label] = (title, paragraphs[i-1])
        db.session.commit()
        fill_missing(uid, digest)
    cases = NEW_CASES
    additional = [ask(qid, len(chunks)) for qid in cases]
    return rows, probes, additional


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    folder = parser.parse_args().out
    with isolated_app() as app:
        rows, probes, additional = run(app)
    folder.mkdir(parents=True, exist_ok=True)
    for name, group in (("answers", rows), ("withheld", probes), ("additional", additional)):
        with (folder / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(group[0]))
            writer.writeheader()
            writer.writerows(group)
    summary = {
        "model": ollama.CHAT_MODEL, "embedding": ollama.MODEL,
        "supported": Counter(r["状态"] for r in rows if r["标注"]),
        "unsupported": Counter(r["状态"] for r in rows if not r["标注"]),
        "withheld": Counter(r["状态"] for r in probes),
        "modes": Counter(r["方式"] for r in rows if r["方式"]),
        "additional": Counter(r["状态"] for r in additional),
        "matched_refs": sum(set(r["标注"].split()) == set(r["引用"].split())
                            for r in rows if r["标注"]),
        "median_ms": {key: round(statistics.median(r[key] for r in rows), 3)
                      for key in ("prepare", "retrieve", "generate")},
    }
    print(summary)
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
