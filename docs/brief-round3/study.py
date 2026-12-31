"""从仓库根目录执行。复用第二轮的临时库、真实模型和逐题追踪，不接收数据库地址。"""
import hashlib
import json
import re
import sys
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cross-round2"))
import evaluate as bench
from common import chunks, out, pct, read, save, write_csv

# 45 道原题、10 道上轮补充题、12 道未用于本轮调试的普通和多条件题。
main = bench.cases
extra = [dict(id=f"H{i:02}", q=q, gold=g.split()) for i, (q, g) in enumerate(bench.transfer, 1)]
check = [bench.questions[k] for k in "A06 A09 A12 A15 A18 A30 B01 E07 E12 E15 E18 G15".split()]
batches = {"": main, "extra": extra, "check": check}
sources = {r[2]: (r[3], r[4]) for r in chunks[1:]}


def collect(version):
    data = {}
    for suffix, cases in batches.items():
        name = version + suffix
        info = read(out / (name + "-inputs.json"))
        assert info.pop("cases") == cases
        if not data:
            manifest = info
        assert info == manifest
        lines = (out / (name + ".jsonl")).read_text(encoding="utf8").splitlines()
        for c, line in zip(cases, lines, strict=True):
            r = json.loads(line)
            assert (r["id"], r["gold"]) == (c["id"], c["gold"])
            assert set(r["refs"]) <= set(r["selected"]) <= set(r["retrieved"])
            assert len(r["refs"]) == len(set(r["refs"]))
            data[c["id"]] = r
    assert len(data) == 67
    return data, manifest


def compare():
    old, first = collect("before")
    new, second = collect("after")
    codes = [m.pop("code") for m in (first, second)]
    assert first == second
    details = []
    for n, (key, left) in enumerate(old.items()):
        right = new[key]
        assert all(left[k] == right[k] for k in ("scope", "retrieved", "selected", "status")), key
        assert set(right["refs"]) <= set(left["refs"]), key
        assert {i.split('.')[0] for i in right["refs"]} == {i.split('.')[0] for i in left["refs"]}, key
        gold = set(left["gold"])
        if key == "H04":  # 沿用上一轮公开的勘误，失败分支在前一段。
            gold = {"O1c.118", "W3.46"}
        assert gold.intersection(left["refs"]) == gold.intersection(right["refs"]), key
        if left["answer"] != right["answer"]:
            assert len(right["answer"]) < len(left["answer"]), key
            # 多引文的顺序和编号须与真实卡片一致。逐项只允许显示原段中的连续子串。
            text = right["answer"]
            if len(right["refs"]) > 1:
                indices = re.findall(r"(?m)^\[(\d+)\] ", text)
                assert indices == [str(i+1) for i in range(len(right["refs"]))], key
                lines = re.split(r"(?m)^\[\d+\] ", text)[1:]
            else:
                lines = [text]
            for line, ref in zip(lines, right["refs"], strict=True):
                title, body = sources[ref]
                fragment = line.rstrip().removeprefix("《"+title+"》")
                assert fragment and fragment in body, key
        group = "negative" if not gold else "check" if n >= 55 else "standard" if 37 <= n < 45 else "cross"
        for version, row in (("before",left), ("after",right)):
            refs = set(row["refs"])
            details.append(dict(id=key, group=group, version=version, status=row["status"],
                chars=len(row["answer"]), count=len(refs), correct_refs=len(gold & refs),
                complete=int(gold <= refs) if gold else "", ms=row["ms"], **row["timing"],
                gold=" ".join(sorted(gold)), refs=" ".join(row["refs"]),
                retrieved=" ".join(row["retrieved"]), selected=" ".join(row["selected"]),
                answer_sha256=hashlib.sha256(row["answer"].encode()).hexdigest()))
    summary = []
    for group in ("cross", "standard", "negative", "check", "positive", "all"):
        for version in ("before","after"):
            rows = [r for r in details if r["version"] == version and (
                r["group"] == group or group == "all" or group == "positive" and r["gold"])]
            answered = [r for r in rows if r["status"] == "answered"]
            refs = sum(r["count"] for r in rows)
            hits = sum(r["correct_refs"] for r in rows)
            summary.append(dict(group=group, version=version, n=len(rows), answered=len(answered),
                chars=sum(r["chars"] for r in answered),
                median_chars=median([r["chars"] for r in answered]) if answered else "",
                p95_chars=pct([r["chars"] for r in answered],95) if answered else "",
                refs=refs, correct_refs=hits, precision=round(hits/refs,5) if refs else "",
                complete=sum(r["complete"] or 0 for r in rows),
                p50_ms=pct([r["ms"] for r in rows]), p95_ms=pct([r["ms"] for r in rows],95)))
    write_csv(out / "details.csv", details)
    write_csv(out / "summary.csv", summary)
    save(out / "inputs.json", dict(**first, before=codes[0], after=codes[1],
         groups={k:[c["id"] for c in cases] for k,cases in batches.items()}))


if __name__ == "__main__":
    if sys.argv[1:] == ["compare"]:
        compare()
    elif len(sys.argv) == 2 and sys.argv[1] in ("before", "after"):
        for suffix, cases in batches.items():
            bench.cases = cases
            bench.run(sys.argv[1] + suffix)
    else:
        raise SystemExit("study.py before | after | compare")
