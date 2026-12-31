"""复用前两轮隔离运行器。执行与评分分开，模型不接触题号、标注和基线结果。"""
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if not os.environ.get("CITETASK_STUDY_RUN"):
    raise SystemExit("请用 CITETASK_STUDY_RUN 指定新的试验名，避免写入历史目录")
sys.path.insert(0, str(HERE.parent / "brief-round3"))
import study
from study import bench
from common import out, read, save, write_csv, pct

original = {c["id"]: c for group in study.batches.values() for c in group}
# 沿用第二轮核实过的失败分支，保留原试验文件。
original["H04"] = dict(original["H04"], gold=["O1c.118", "W3.46"])
targets = ["D05", "A30", "G15"]
probes = [
    ("《Python3.14垃圾回收接口》里 3.14 版本对 generation = 1 做了什么变更？", "V3.14"),
    ("《Python3.14垃圾回收接口》3.14.5 补丁中 threshold2 的行为怎么变了？", "V3.40"),
    ("《Python3.14垃圾回收接口》在 3.14.5 版本里对世代 1 做了什么改动？", "V3.26"),
    ("《Python3.14垃圾回收接口》在3.14版本与3.14.5补丁中，threshold2分别如何处理？", "V3.39 V3.40"),
    ("《Python3.14垃圾回收接口》3.14.5补丁中 generation=9 作了什么变更？", ""),
    ("《Python3.14垃圾回收接口》3.14.50补丁把 threshold2 改成了什么？", ""),
    ("《哈佛拍卖项目要求》演示视频最长能录几分钟？", "W3.46"),
    ("《哈佛搜索项目要求》演示视频开头要展示哪两个平台的用户名？", "W2.56"),
    ("《MIT数据库实验二操作符》里淘汰测试用的缓冲池容量是多少页？", "D2.107"),
    ("《哈佛拍卖项目要求》管理后台可以维护哪些业务数据？", "W3.31"),
    ("《哈佛搜索项目要求》视频规定最少要录几分钟？", ""),
    ("《哈佛拍卖项目要求》音频解说单独录制的时长上限是多少分钟？", ""),
    ("可控记忆刚开始那版每人顶多能存几条偏好？关掉的还占名额吗？", "N3.14"),
    ("《可控记忆设计与验收》第一版一个账号最多几条，停用的算在内么？", "N3.14"),
    ("武汉理工的毕业设计能免费查重几回呀？", "T2.67"),
    ("《西北农林科技大学论文撰写规范》论文关键词顶多能写几个呀？", "T1.22"),
    ("《可控记忆设计与验收》一个账号能白嫖几次快递，取消的也算吗？", ""),
    ("《西北农林科技大学论文撰写规范》每人能借几台平板呀？", ""),
]
added = [dict(id=f"P{i:02}", q=q, gold=g.split()) for i,(q,g) in enumerate(probes,1)]
cases = [original[k] for k in targets] + added + [c for k,c in original.items() if k not in targets]
assert len(cases) == len({c["id"] for c in cases}) == 85
assert all(set(c["gold"]) <= study.sources.keys() for c in cases)


def compare():
    manifests, details = {}, []
    with (HERE / "review.csv").open(encoding="utf-8-sig") as f:
        review = {r["id"]: r for r in csv.DictReader(f)}
    for version in ("before", "after"):
        info = read(out / (version + "-inputs.json"))
        manifests[version] = info.pop("code")
        if version == "before":
            shared = info
        assert shared == info and info["cases"] == cases
        lines = (out / (version + ".jsonl")).read_text(encoding="utf8").splitlines()
        for case, line in zip(cases, lines, strict=True):
            r = json.loads(line)
            key = case["id"]
            assert (key, case["gold"]) == (r["id"], r["gold"])
            gold, refs = set(r["gold"]), set(r["refs"])
            assert refs <= set(r["selected"]) <= set(r["retrieved"])
            assert len(refs) == len(r["refs"]) and bool(refs) == bool(r["answer"])
            group = ("version", "english", "spoken")[(int(key[1:])-1)//6] if key.startswith("P") else "original"
            digest = hashlib.sha256(r["answer"].encode()).hexdigest()
            prev = review[key]
            assert prev["question"] == case["q"]
            # 回放时，回答、引用或状态变化均需重新阅读，不自动继承原评分。
            same = (digest, " ".join(r["refs"]), r["status"]) == tuple(
                prev[version + "_" + k] for k in ("sha256", "refs", "status"))
            passed = int(prev[version + "_pass"]) if same else ""
            if not gold and same:
                assert passed == int(not refs and not r["answer"] and r["status"] in {"needs_review", "insufficient"})
            details.append(dict(id=key, group=group, version=version, status=r["status"],
                review_pass=passed, chars=len(r["answer"]), count=len(refs), correct_refs=len(gold & refs),
                complete=int(gold <= refs) if gold else "",
                selected_complete=int(gold <= set(r["selected"])) if gold else "",
                ms=r["ms"], **r["timing"], scope=" ".join(map(str, r["scope"])),
                gold=" ".join(r["gold"]), refs=" ".join(r["refs"]),
                retrieved=" ".join(r["retrieved"]), selected=" ".join(r["selected"]), answer_sha256=digest))
    summary = []
    for group in ("original", "targets", "version", "english", "spoken", "probes", "all"):
        for version in ("before", "after"):
            rows = [r for r in details if r["version"] == version and (
                group in ("all", r["group"]) or group == "targets" and r["id"] in targets
                or group == "probes" and r["group"] != "original")]
            pos = [r for r in rows if r["gold"]]
            neg = [r for r in rows if not r["gold"]]
            refs = sum(r["count"] for r in rows)
            hits = sum(r["correct_refs"] for r in rows)
            def passed(items):
                return sum(r["review_pass"] for r in items) if all(r["review_pass"] != "" for r in items) else ""
            summary.append(dict(group=group, version=version, n=len(rows), positive=len(pos),
                correct=passed(pos), negative=len(neg), safe=passed(neg),
                selected_complete=sum(r["selected_complete"] for r in pos),
                complete=sum(r["complete"] for r in pos), refs=refs, correct_refs=hits,
                precision=round(hits/refs, 5) if refs else "",
                chars=sum(r["chars"] for r in rows),
                p50_ms=pct([r["ms"] for r in rows]), p95_ms=pct([r["ms"] for r in rows], 95),
                total_ms=round(sum(r["ms"] for r in rows), 3)))
    write_csv(out / "details.csv", details)
    write_csv(out / "summary.csv", summary)
    save(out / "inputs.json", dict(**shared, **manifests))
    print("需要重新复核", [(r["id"], r["version"]) for r in details if r["review_pass"] == ""])


def regression():
    """按项目的 unittest 入口运行，两个 HTTP 客户端都限定在本次临时模型端口。"""
    import unittest
    from http.client import HTTPConnection
    from unittest.mock import patch
    from common import models, ollama
    from tests import embedding_smoke

    os.environ["TEST_OLLAMA"] = "1"
    with models() as tags:
        port = ollama.HTTPConnection("127.0.0.1", 11434).port

        class Local(HTTPConnection):
            def __init__(self, host, default, **kw):
                super().__init__("127.0.0.1", port, **kw)

        original_open = embedding_smoke.CLIENT.open

        def local_open(request, **kw):
            request.full_url = request.full_url.replace("127.0.0.1:11434", f"127.0.0.1:{port}")
            return original_open(request, **kw)

        with (patch.object(ollama, "HTTPConnection", Local),
              patch.object(embedding_smoke.CLIENT, "open", local_open),
              (out / "backend.log").open("x", encoding="utf8") as log):
            print(tags, file=log)
            suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
            result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
            print(result.testsRun, len(result.failures), len(result.errors), len(result.skipped))
            if not result.wasSuccessful():
                raise SystemExit(1)


if __name__ == "__main__":
    if sys.argv[1:] in (["before"], ["after"]):
        bench.cases = cases
        bench.run(sys.argv[1])
    elif sys.argv[1:] == ["compare"]:
        compare()
    elif sys.argv[1:] == ["test"]:
        regression()
    else:
        raise SystemExit("run.py before | after | compare | test")
