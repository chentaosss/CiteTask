"""多轮验收。每个对话单独开始，逐轮检查来源、事实、边界和跨账号隔离。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from time import perf_counter

from tests.field_eval import evaluate, norm, seed
from tests.isolated_app import isolated_app
from tests.round_six_eval import ALL


def dialogues(app, cases, baseline, prefix=""):
    docs = cases["documents"]
    owner, neighbor, labels = seed(app, docs)
    client = app.test_client()
    for conversation in cases["conversations"]:
        context = ""
        for index, turn in enumerate(conversation["turns"], 1):
            if turn["reset"]:
                context = ""
            body = {"query": turn["q"]}
            if not baseline:
                body["context"] = context
            started = perf_counter()
            response = client.post("/api/qa", headers=owner, json=body)
            assert response.status_code == 200, response.status_code
            data = response.json["data"]
            assert data["total"] == data["ready"] == len(labels)
            refs = [labels[r["chunk_id"]] for r in data["citations"]]
            candidates = [labels[r["chunk_id"]] for r in data["candidates"]]
            for row in data["citations"] + data["candidates"]:
                key = labels[row["chunk_id"]]
                title, parts = docs[key[0]]
                assert (title, parts[int(key[1:])-1]) == (row["document_title"], row["content"])
            expected = set(turn["refs"].split())
            answer = data["answer"] or ""
            errors = []
            if turn["scope"] and any(key[0] not in turn["scope"] for key in refs + candidates):
                errors.append("范围")
            if expected:
                if data["status"] != "answered":
                    errors.append("漏答")
                else:
                    if set(refs) != expected:
                        errors.append("引用")
                    if any(not re.search(term, norm(answer)) for term in turn["terms"].split()):
                        errors.append("事实或结论")
                    if not baseline:
                        context = data["context"]
                        assert context
            elif data["status"] not in ("insufficient", "needs_review") or answer or refs:
                errors.append("应澄清或拒答")
            if not baseline and data["status"] == "needs_review" and data.get("context"):
                context = data["context"]
            yield dict(**turn, id=prefix + conversation["id"] + "-" + str(index), group=conversation["group"],
                       status=data["status"], answer=answer, actual=refs, candidates=candidates,
                       resolved=data.get("resolved_query", ""), errors=errors,
                       ms=round((perf_counter()-started)*1000))
    if not baseline:
        cross = client.post("/api/qa", headers=neighbor, json={"query": "地点呢？", "context": context})
        assert cross.status_code == 200 and cross.json["data"]["status"] == "needs_review"
        assert not cross.json["data"]["citations"] and not cross.json["data"]["candidates"]
        assert not cross.json["data"]["answer"]
    assert not client.get("/api/memories", headers=owner).json["data"]["items"]


def run(out, baseline=False, dialogue_only=False, extra=False, transfer=False):
    out.mkdir(parents=True, exist_ok=False)
    summary = {}
    failures = []
    suites = [] if baseline or dialogue_only else ALL
    suites = suites + [("dialogues", "round7_dialogues", 67)]
    if extra:
        suites.append(("independent", "round7_independent", 48))
    if transfer:
        suites.append(("transfer7", "round7_transfer", 36))
    with isolated_app() as app:
        for name, source, size in suites:
            raw = Path(__file__).with_name(source + ".json").read_bytes()
            cases = json.loads(raw)
            multi = "conversations" in cases
            rows = []
            prefix = {"independent": "I-", "transfer7": "T-"}.get(name, "")
            for row in (dialogues(app, cases, baseline, prefix) if multi else evaluate(app, cases)):
                rows.append(row)
                if row["errors"]:
                    failures.append(row["id"])
                if len(rows) % 16 == 0:
                    print(name, len(rows), "/", size, flush=True)
            assert len(rows) == size == len({row["id"] for row in rows})
            stats = {"passed": sum(not r["errors"] for r in rows), "total": len(rows),
                     "sha256": hashlib.sha256(raw).hexdigest()}
            if multi:
                stats["conversations"] = len(cases["conversations"])
                stats["complete"] = sum(not any(r["errors"] for r in rows if r["id"].startswith(prefix+c["id"]+"-"))
                                        for c in cases["conversations"])
            else:
                stats["memory"] = sum("answer" not in r and not r["errors"] for r in rows)
                stats["rag"] = stats["passed"] - stats["memory"]
            summary[name] = stats
            (out / (name + ".json")).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
            print(name, stats, flush=True)
    summary["review"] = failures
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print("Review", failures)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--dialogue-only", action="store_true")
    parser.add_argument("--extra", action="store_true")
    parser.add_argument("--transfer", action="store_true")
    args = parser.parse_args()
    run(args.out, args.baseline, args.dialogue_only, args.extra, args.transfer)
