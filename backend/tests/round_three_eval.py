"""复测主动记忆上线后的 32 个问题。原题只读，写入仅限临时数据库。"""
import json
import re
from pathlib import Path

from app import ollama
from tests.isolated_app import isolated_app
from tests.multidoc_eval import check
from tests.retrieval_eval import CASES
from tests.semantic_eval import seed

BASELINE = Path(__file__).resolve().parents[2] / "docs/主动记忆上线后系统回归测试.md"
# 空串表示不应给出确定答案。还要单独检查候选段落没有越界。
GOLD = [
    "B4,C4 允许 不允许", "B4,C4 允许 不允许", "C3 203室", "B2,C2 5分钟 8分钟",
    "C3 抽签", "", "A2,B5 100 200 300 500", "",
    "B2,C2 5分钟 8分钟", "E3 纸质", "B1,C1 6月12日 6月21日", "A4 2篇",
    "E2,E5 7天 100条", "E4,C1 实验报告 先 12:00 18:00", "F2 扣20分 5×5", "",
    "", "", "", "", "", "", "", "", "", "", "", "",
    "C3 203室", "C3 203室", "E3 纸质", "A2,B5 100 200 300 500",
]
LIMITS = {8: "E", 16: "E", **dict.fromkeys(range(17, 21), "F"),
          **dict.fromkeys(range(21, 26), "E"), 26: "B", 27: "C", 28: "C", 30: "C", 31: "E"}


def run(app):
    questions = re.findall(r"^\| (\d+) \| ([^|]+) \|", BASELINE.read_text(encoding="utf8"), re.M)
    assert len(questions) == len(GOLD) == 32
    docs = json.loads(CASES.read_text(encoding="utf8"))["documents"]
    with app.app_context():
        _, headers, labels = seed(ollama.model_digest(), False)
    client = app.test_client()
    failures = []
    for i, ((number, query), gold) in enumerate(zip(questions, GOLD), 1):
        assert i == int(number)
        response = client.post("/api/qa", headers=headers, json={"query": query})
        assert response.status_code == 200
        data = response.json["data"]
        assert data["ready"] == data["total"] == len(labels)
        refs = [labels[c["chunk_id"]] for c in data["citations"]]
        ok = check(gold, data, refs)
        for row in data["citations"] + data["candidates"]:
            key = labels[row["chunk_id"]]
            title, parts = docs[key[0]]
            assert (title, int(key[1:]), parts[int(key[1:])-1]) == (
                row["document_title"], row["position"], row["content"])
            if i in LIMITS and key[0] != LIMITS[i]:
                ok = False
        if not ok:
            failures.append(i)
        print(i, "通过" if ok else "复核", data["status"], refs, data["answer"], flush=True)
    print(f"符合预期 {len(GOLD)-len(failures)}/32，待复核 {failures}")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    with isolated_app() as app:
        run(app)
