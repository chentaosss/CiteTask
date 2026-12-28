"""在独立库内复测同名报告的封面和提交要求，输出候选与实际引用对照。"""
import json
from sqlalchemy import delete

from app import db, embedding_jobs, ollama
from app.models import ChunkEmbedding
from tests.isolated_app import isolated_app
from tests.retrieval_eval import CASES
from tests.semantic_eval import seed
from tests.test_semantic import account, document

# 同一事实分开问、合起来问、换说法。必须同时验证回答内容与来源。
QUESTIONS = (
    ("数据库实验报告要交纸质版吗？", ("纸质",)),
    ("数据库实验报告的封面要写什么？", ("实验编号",)),
    ("数据库实验报告要交纸质版吗？封面要写什么？", ("纸质", "实验编号")),
    ("数据库实验报告提交形式和封面要求是什么？", ("纸质", "实验编号")),
)


def evaluate(app):
    client = app.test_client()
    digest = ollama.model_digest()
    with app.app_context():
        _, mixed, labels = seed(digest, False)
        lab_cover = next(key for key, label in labels.items() if label == "E3")
        uid, alone = account()
        title, paragraphs = json.loads(CASES.read_text(encoding="utf-8"))["documents"]["E"]
        keys = document(uid, title, paragraphs)
        labels.update({key: f"E{i}" for i, key in enumerate(keys, 1)})
        db.session.commit()
        embedding_jobs.fill_missing(uid, digest)

    def request(path, query, headers):
        response = client.post("/api/" + path, headers=headers, json={"query": query})
        if response.status_code != 200:
            raise RuntimeError(response.json)
        return response.json["data"]

    def check(group, headers, query, expected, facts=(), forbidden=()):
        ranking = request("search/semantic", query, headers)["items"]
        data = request("qa", query, headers)
        refs = [labels[c["chunk_id"]] for c in data["citations"]]
        answer = data["answer"] or ""
        if expected:
            ok = (data["status"] == "answered" and sorted(refs) == sorted(expected)
                  and all(term in answer for term in facts)
                  and not any(term in answer for term in forbidden))
        else:
            ok = data["status"] in ("insufficient", "needs_review") and not refs and not answer
        return {"group": group, "query": query, "ranking": [labels[r["chunk_id"]] for r in ranking],
                "context_count": data["context_count"], "status": data["status"],
                "answer": answer, "citations": refs, "matched": ok}

    for group, headers in (("六份资料", mixed), ("仅实验指导", alone)):
        for query, facts in QUESTIONS:
            yield check(group, headers, query, ["E3"], facts,
                        ("无需", "不需要", "不用", "班级", "姓名", "学号", "PDF"))

    comparison = "课程设计报告与数据库实验报告的提交形式分别是什么？"
    yield check("对比", mixed, comparison, ["D5", "E3"], ("PDF", "以纸质版提交"))
    yield check("反向干扰", mixed, "课程设计报告要交纸质版吗？封面要写什么？",
                ["D5", "A1"], ("无需提交纸质版", "学号"), ("实验编号",))
    yield check("范围不明", mixed, "报告要交纸质版吗？", [])
    yield check("范围不明", mixed, "报告的封面要写什么？", [])
    yield check("缺少另一份报告", alone, comparison, [])
    # 仅撤掉混合账号中唯一能回答的片段，保留相似但不适用的报告。
    with app.app_context():
        db.session.execute(delete(ChunkEmbedding).where(ChunkEmbedding.chunk_id == lab_cover))
        db.session.commit()
    for query, _ in QUESTIONS:
        yield check("缺少依据", mixed, query, [])
    yield check("缺少一侧的提交规定", mixed, comparison, [])


if __name__ == "__main__":
    with isolated_app() as app:
        results = list(evaluate(app))
    for row in results:
        print(json.dumps(row, ensure_ascii=False))
    print(f"符合预期 {sum(r['matched'] for r in results)}/{len(results)}")
    if not all(r["matched"] for r in results):
        raise SystemExit("存在报告对象或答案不符，请核对上面的候选、回答和引用。")
