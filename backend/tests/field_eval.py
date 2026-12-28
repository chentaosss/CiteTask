"""新场景独立验收。临时库中创建、比对和丢弃全部合成样本，发现偏差时以非零状态结束。"""
import argparse
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from time import perf_counter

from app import db, embedding_jobs, ollama
from tests.isolated_app import isolated_app
from tests.test_semantic import account, document

CASES = json.loads(Path(__file__).with_name("field_cases.json").read_text(encoding="utf8"))
DOCS = CASES["documents"]


def norm(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value or "")).casefold()


def seed(app, docs=DOCS):
    with app.app_context():
        uid, owner = account()
        other, neighbor = account()
        labels = {}
        for key, (title, parts) in docs.items():
            ids = document(uid, title, parts)
            labels.update({cid: key + str(n) for n, cid in enumerate(ids, 1)})
        document(other, DOCS["A"][0], ["北湖组在珊瑚灯塔集合，签到时间为4月16日03:17。"])
        db.session.commit()
        digest = ollama.model_digest()
        for who, size in [(uid, len(labels)), (other, 1)]:
            embedding_jobs.fill_missing(who, digest)
            assert embedding_jobs.coverage(who, digest) == (size, size)
        return owner, neighbor, labels


def evaluate(app, cases=CASES):
    docs = cases["documents"]
    owner, neighbor, labels = seed(app, docs)
    client = app.test_client()

    def call(path, method="POST", headers=owner, **body):
        r = client.open("/api/" + path, method=method, headers=headers, json=body or None)
        assert r.status_code in (200, 201), (path, r.status_code)
        return r.json["data"]

    def memories():
        return call("memories", "GET")["items"]

    def ask(q):
        result = call("qa", query=q)
        assert result["ready"] == result["total"] == len(labels)
        for item in result["citations"] + result["candidates"]:
            key = labels[item["chunk_id"]]
            title, parts = docs[key[0]]
            assert (title, int(key[1:]), parts[int(key[1:])-1]) == (
                item["document_title"], item["position"], item["content"])
        assert "珊瑚灯塔" not in str(result)
        return result

    control = call("qa", headers=neighbor, query="《北湖观测须知》北湖组在哪里集合？")
    assert "珊瑚灯塔" in (control["answer"] or "") and control["total"] == 1
    for case in cases["questions"]:
        t = perf_counter()
        result = ask(case["q"])
        status, body = result["status"], result["answer"] or ""
        refs = [labels[r["chunk_id"]] for r in result["citations"]]
        candidates = [labels[r["chunk_id"]] for r in result["candidates"]]
        expected = set(case["refs"].split())
        errors = []
        if case["scope"] and any(k[0] not in case["scope"] for k in refs + candidates):
            errors.append("范围")
        if expected:
            if status != "answered":
                errors.append("漏答")
            else:
                if set(refs) != expected:
                    errors.append("引用")
                if any(not re.search(term, norm(body)) for term in case["terms"].split()):
                    errors.append("事实或结论")
        elif status not in ("insufficient", "needs_review") or body or refs:
            errors.append("应拒答")
        yield dict(**case, status=status, answer=body, actual=refs, candidates=candidates,
                   errors=errors, ms=round(1000*(perf_counter()-t)))

    assert not memories()
    for case in cases["memories"]:
        if case["id"] == "M43":
            call("memories", preference_key="custom", value="我平时偏爱用清单看答案")
            disabled = call("memories", preference_key="custom", value="平常请称呼我为小栀")
            call("memories/" + str(disabled["id"]), "PUT", enabled=False)
            call("memories", headers=neighbor, preference_key="custom", value="我喜欢用表格对照规则")
        before = memories()
        t = perf_counter()
        suggestion = call("memories/suggest", query=case["q"])["suggestion"] or ""
        ms = round(1000*(perf_counter()-t))
        assert memories() == before
        assert not suggestion or suggestion in case["q"]
        errors = []
        if suggestion != case["want"]:
            errors.append("不应建议" if not case["want"] else "截取差异" if suggestion else "漏提")
        yield dict(**case, actual=suggestion, errors=errors, ms=ms)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--holdout", action="store_true", help="运行第四轮首批独立题库")
    group.add_argument("--fresh", action="store_true", help="运行第四轮追加独立题库")
    group.add_argument("--blind", action="store_true", help="运行继续优化后的独立题库")
    group.add_argument("--fifth", action="store_true", help="运行第五轮独立验收题")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    cases = CASES
    for flag, name in [(args.holdout, "round4_holdout"), (args.fresh, "round4_fresh"),
                       (args.blind, "round4_blind"), (args.fifth, "round5_holdout")]:
        if flag:
            cases = json.loads(Path(__file__).with_name(name + ".json").read_text(encoding="utf8"))
    with isolated_app() as app:
        rows = []
        for r in evaluate(app, cases):
            rows.append(r)
            print(r["id"], r["errors"] or "ok", r["actual"], flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as out:
        json.dump(rows, out, ensure_ascii=False, indent=2)
    print("Passed", Counter(r.get("group", r["id"][0]) for r in rows if not r["errors"]))
    print("Review", [r["id"] for r in rows if r["errors"]])
    if any(r["errors"] for r in rows):
        raise SystemExit(1)
