"""第 73 步实测。仅使用临时 PostgreSQL、本机模型和公开模拟样例。"""
import argparse
import csv
import json
import statistics
from pathlib import Path

from app import db, embedding_jobs, ollama, semantic
from tests.isolated_app import isolated_app
from tests.retrieval_eval import CASES, KS, MODES, load_cases, metrics
from tests.test_semantic import PATH, account, document

BASELINE = Path(__file__).resolve().parents[2] / "docs/retrieval/rankings.csv"


def baseline():
    rankings = {}
    with BASELINE.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["方案"] == MODES[1] and int(row["排名"]) <= 5:
                rankings.setdefault(row["题号"], []).append(row["段落"])
    return rankings


def seed(digest, large):
    uid, headers = account()
    labels = {}
    if large:
        topics = ["摘要字数", "答辩地点", "交付格式", "提交时间", "演示顺序",
                  "外文文献", "录屏要求", "评分细则", "备份期限", "迟交扣分"]
        for i in range(1, 101):
            parts = [f"第{i}组的{topic}详见实验手册第{i+j}页。" for j, topic in enumerate(topics)]
            keys = document(uid, f"实践课程第{i}组通知", parts)
            labels.update({key: f"G{i}-{j}" for j, key in enumerate(keys, 1)})
    else:
        for doc, (title, parts) in json.loads(CASES.read_text(encoding="utf-8"))["documents"].items():
            keys = document(uid, title, parts)
            labels.update({key: f"{doc}{j}" for j, key in enumerate(keys, 1)})
    db.session.commit()
    progress = embedding_jobs.fill_missing(uid, digest)
    if progress.saved != len(labels):
        raise RuntimeError(f"生成数量不符 {progress}")
    for table in ("documents", "chunks", "chunk_embeddings"):
        db.session.connection().exec_driver_sql("ANALYZE " + table)
    db.session.commit()
    return uid, headers, labels


def plan(uid, digest, vector):
    stmt = semantic.nearest_statement(uid, digest, vector, 5)
    sql = str(stmt.compile(db.engine, compile_kwargs={"literal_binds": True}))
    result = db.session.connection().exec_driver_sql(
        "EXPLAIN (ANALYZE, FORMAT JSON) " + sql).scalar_one()[0]

    def simplify(node):
        # 省略含 1024 维向量的排序表达式。
        return {k: node[k] for k in ("Node Type", "Relation Name", "Index Name",
                                     "Actual Rows", "Actual Loops") if k in node} | {
            "Plans": [simplify(n) for n in node.get("Plans", [])]}

    return {"Execution Time": result["Execution Time"], "Plan": simplify(result["Plan"])}


def run(app, owner, digest, cases, reference, name, folder):
    uid, headers, labels = owner
    client = app.test_client()
    rankings, matches, overlap = {}, 0, 0
    prepare, retrieve = [], []
    rows = []
    for qid, (_, query, gold, _) in cases.items():
        response = client.post(PATH, json={"query": query}, headers=headers)
        if response.status_code != 200:
            raise RuntimeError(response.json)
        data = response.json["data"]
        if data["ready"] != len(labels) or data["total"] != len(labels) or len(data["items"]) != 5:
            raise RuntimeError(f"{qid} 可见片段数异常")
        times = data["timing_ms"]
        prepare.append(times["prepare"])
        retrieve.append(times["retrieve"])
        # 通过当前账号的 ID 映射核验全部结果，跨账号 ID 会立即报错。
        ranked = [(labels[r["chunk_id"]], r["similarity"]) for r in data["items"]]
        rankings[qid] = ranked
        keys = [k for k, _ in ranked]
        if len(set(keys)) != 5:
            raise RuntimeError("检索返回重复片段")
        with app.app_context():
            vector, = ollama.embed([query], digest)
            if not rows:
                sample = plan(uid, digest, vector)
                (folder / f"{name}-plan.json").write_text(
                    json.dumps(sample, indent=2) + "\n", encoding="utf-8")
            exact = semantic.nearest_statement(uid, digest, vector, 5, exact=True)
            expected = [labels[r.chunk_id] for r in db.session.execute(exact)]
        if reference and expected != reference[qid]:
            raise RuntimeError(f"{qid} 数据库精确排序与第 70 步不一致，请核对模型与样例")
        matches += keys == expected
        overlap += len(set(keys) & set(expected))
        rows.append([qid, query, " ".join(gold) if reference else "", " ".join(expected),
                     " ".join(keys), *(round(s, 7) for _, s in ranked),
                     times["prepare"], times["retrieve"]])

    with (folder / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["题号", "问题", "标注", "精确前五名", "接口前五名",
                         "分数1", "分数2", "分数3", "分数4", "分数5", "准备ms", "检索ms"])
        writer.writerows(rows)
    summary = {
        "owner_chunks": len(labels), "questions": len(cases),
        "identical_top5": matches, "overlap": overlap, "positions": 5 * len(cases),
        "median_prepare_ms": round(statistics.median(prepare), 3),
        "median_retrieve_ms": round(statistics.median(retrieve), 3),
        "q01_hnsw": "ix_chunk_embeddings_cosine" in str(sample),
    }
    if reference:
        summary["hit_complete_total"] = {k: metrics(cases, rankings, k) for k in KS}
    print(name, summary, flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    folder = parser.parse_args().out
    folder.mkdir(parents=True, exist_ok=True)
    _, cases = load_cases()
    reference, digest = baseline(), ollama.model_digest()
    report = {"model": ollama.MODEL, "digest": digest}
    with isolated_app() as app:
        with app.app_context():
            a = seed(digest, False)
        report["small"] = run(app, a, digest, cases, reference, "small", folder)
        with app.app_context():
            b = seed(digest, True)
        report["mixed"] = run(app, a, digest, cases, reference, "mixed", folder)
        report["large"] = run(app, b, digest, cases, None, "large", folder)
    (folder / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
