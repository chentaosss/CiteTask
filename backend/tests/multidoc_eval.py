"""复用上轮原题、原判定和实际导入正文。仅在隔离 PostgreSQL 中运行。"""
import argparse
import json
import re
import unicodedata
from pathlib import Path

from app import db, embedding_jobs, ollama
from app.documents import split_paragraphs
from tests.isolated_app import isolated_app
from tests.retrieval_eval import CASES
from tests.test_semantic import account, document

BASELINE = Path(__file__).resolve().parents[2] / "docs/5173统一测试与上传资料混用复测.md"
# 每题要求的原文段号、回答中须有的事实。额外段落只允许来自所问资料。
# 空表示证据不足或应澄清。没有可靠依据却生成结论，不能算通过。
DEMO = [
    "E3 纸质 实验编号", "A1,D5 学号 PDF 无需", "D5,E3 PDF 以纸质版提交", "", "",
    "B4 允许", "C4 不允许", "B3,C3 302 203 学号 抽签", "C1,E4 18:00 12:00",
    "B5 300 500", "A2 100 200", "", "", "", "E1 截图", "", "C2 8分钟 5分钟",
    "B2 5分钟 3分钟", "C1 6月21日18:00", "B1 6月12日18:00", "E4 6月21日12:00",
    "E3 实验编号", "A1 姓名 学号 班级 课程", "", "", "", "", "", "", "A1,E3 姓名 实验编号", "",
]
MIX = [
    "W110 8篇", "A4 5篇 2篇", "", "", "A4,W110 5篇 8篇", "W92 Gitee", "M32 GitHub",
    "W92,M32 Gitee GitHub", "M32 1月9日", "C5 6月23日 9点", "M32 分页 向量",
    "W54 1张 3 5张", "W98 指导教师 学号", "M2 方向七", "W98 100 200 3 5个",
    "W97 3000字 附录 代码 图表", "M33 5条", "",
]
PAIR = [MIX[i-1] for i in (1, 3, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18)]
PAIR += ["M2 GitHub", "M2 方向七", "W54 1张", ""]
SINGLE = ["", MIX[0], MIX[5], "", "M2 GitHub", MIX[13], MIX[13], MIX[6], ""]
GROUPS = [("ABCDEF", DEMO), ("ABCDEFWM", MIX), ("WM", PAIR), ("W", SINGLE[:4]), ("M", SINGLE[4:])]


def check(gold, data, refs):
    answer = unicodedata.normalize("NFKC", data["answer"] or "").replace(" ", "")
    if not gold:
        return data["status"] in ("insufficient", "needs_review") and not refs and not answer
    ids, *facts = gold.split()
    required = set(ids.split(","))
    return (data["status"] == "answered" and required <= set(refs)
            and {r[0] for r in refs} == {r[0] for r in required}
            and all(term.lower() in answer.lower() for term in facts))


def run(app, source):
    questions = re.findall(r"^\| \d+ \| ([^|]+) \| ([^|]+) \|", BASELINE.read_text(encoding="utf8"), re.M)
    assert len(questions) == 76 and sum(v == "通过" for _, v in questions) == 52
    docs = json.loads(CASES.read_text(encoding="utf8"))["documents"]
    for key, upload, size in zip("WM", json.loads(source.read_text(encoding="utf-8-sig")), (244, 36), strict=True):
        parts = split_paragraphs(upload["body"])
        assert len(parts) == size, (key, len(parts))
        docs[key] = upload["title"], parts
    digest = ollama.model_digest()
    client = app.test_client()
    offset = 0
    for group, expected in GROUPS:
        with app.app_context():
            uid, headers = account()
            labels = {}
            for key in group:
                title, parts = docs[key]
                ids = document(uid, title, parts)
                labels.update({cid: key + str(pos) for pos, cid in enumerate(ids, 1)})
            db.session.commit()
            embedding_jobs.fill_missing(uid, digest)
            assert embedding_jobs.coverage(uid, digest) == (len(labels), len(labels))
        for gold in expected:
            question, before = questions[offset]
            offset += 1
            response = client.post("/api/qa", json={"query": question}, headers=headers)
            assert response.status_code == 200, (offset, response.status_code)
            data = response.json["data"]
            assert data["ready"] == data["total"] == len(labels)
            for row in data["citations"] + data["candidates"]:
                label = labels[row["chunk_id"]]
                title, parts = docs[label[0]]
                assert (row["document_title"], row["position"], row["content"]) == (
                    title, int(label[1:]), parts[int(label[1:])-1])
            refs = [labels[c["chunk_id"]] for c in data["citations"]]
            ok = check(gold, data, refs)
            # 仅打印公开的测试编号和段号，不向日志写入私人资料。
            print(offset, group, before, "通过" if ok else "复核", data["status"],
                  data["answer_mode"], ",".join(refs) or "-", flush=True)
            yield dict(index=offset, group=group, question=question, before=before, ok=ok,
                       status=data["status"], mode=data["answer_mode"], refs=refs,
                       answer=data["answer"], message=response.json["message"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="浏览器预览导出的两份资料 JSON")
    parser.add_argument("--private-results", type=Path, help="可选，含原文的本地复核文件，勿提交")
    args = parser.parse_args()
    with isolated_app() as app:
        rows = list(run(app, args.source))
    if args.private_results:
        with args.private_results.open("x", encoding="utf8") as out:
            json.dump(rows, out, ensure_ascii=False, indent=2)
    assert len(rows) == 76
    print("自动核对符合", sum(r["ok"] for r in rows), "/ 76，另需复核原文语义和冲突条件。")
