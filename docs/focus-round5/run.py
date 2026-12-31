"""第五轮隔离对照。按同一顺序预热，前95题评分，后两组重复仅用于英文耗时与稳定性。"""
import csv
import hashlib
import json
import sys
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("previous", HERE.parent / "meaning-round4" / "run.py")
previous = module_from_spec(spec)
spec.loader.exec_module(previous)
from common import out, read, save, write_csv, pct
from app import intent, hybrid
from flask.testing import FlaskClient

extra = [
    ("《哈佛搜索项目要求》高级搜索按钮的底色和文字颜色分别是什么？", "W2.35"),
    ("《哈佛拍卖项目要求》创建超级用户账号要执行什么命令？", "W3.33"),
    ("《哈佛搜索项目要求》常规搜索页的文件名是什么？", "W2.24"),
    ("《哈佛拍卖项目要求》谁有权结束拍卖，谁会成为赢家？", "W3.26"),
    ("《哈佛拍卖项目要求》出价不符合限制时应该怎么处理？", "W3.25"),
    ("《哈佛搜索项目要求》搜索按钮在搜索框的上方还是下方？", "W2.27"),
    ("《MIT数据库实验二操作符》如果缓冲池已满，下一页加载前要做什么？", "D2.95"),
    ("《哈佛拍卖项目要求》视频录制时间最多是多少分钟？", "W3.46"),
    ("《哈佛搜索项目要求》演示录像必须用哪一种麦克风？", ""),
    ("《哈佛拍卖项目要求》管理员的密码最少要多少个字符？", ""),
]
probes = [dict(id=f"L{i:02}", q=q, gold=g.split()) for i, (q, g) in enumerate(extra, 1)]
cases = previous.cases + probes
english = [r for r in cases if r["id"] in "A30 P07 P08 P09 P10 P11 P12".split()] + probes
schedule = cases + english + english
assert len(cases) == len({r["id"] for r in cases}) == 95
assert all(set(c["gold"]) <= previous.study.sources.keys() for c in cases)


def measure(label, batch):
    # 只记录时长、次数和段落编号。模型输入、排序和 HTTP 返回值均不修改。
    trace = []
    post = FlaskClient.post
    views = hybrid._views

    def record(self, *args, **kwargs):
        trace.append(dict(translations=0, translate_ms=0, reranks=0, rank_ms=0, dense=[]))
        return post(self, *args, **kwargs)

    def timed(fn, calls, elapsed):
        def invoke(*args, **kwargs):
            start = perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                trace[-1][calls] += 1
                trace[-1][elapsed] += round(1000 * (perf_counter() - start), 3)
        return invoke

    def capture(*args, **kwargs):
        dense, sparse = views(*args, **kwargs)
        if not trace[-1]["dense"]:
            trace[-1]["dense"] = [[r["position"], round(r["similarity"], 4)] for r in dense]
        return dense, sparse

    with (patch.object(FlaskClient, "post", record), patch.object(hybrid, "_views", capture),
          patch.object(intent, "english_query", timed(intent.english_query, "translations", "translate_ms")),
          patch.object(intent, "rank_passages", timed(intent.rank_passages, "reranks", "rank_ms"))):
        previous.bench.cases = batch
        previous.bench.run(label)
    assert len(trace) == len(batch)
    save(out / (label + "-trace.json"), trace)


def compare():
    with (HERE / "review.csv").open(encoding="utf-8-sig") as f:
        review = {(r["id"], int(r["trial"])): r for r in csv.DictReader(f)}
    details, codes = [], {}
    english_ids = {c["id"] for c in english}
    extra_ids = {c["id"] for c in probes}
    for version in ("before", "after"):
        info = read(out / (version + "-inputs.json"))
        codes[version] = info.pop("code")
        if version == "before":
            shared = info
        assert shared == info and shared["cases"] == schedule
        raw = (out / (version + ".jsonl")).read_text(encoding="utf8").splitlines()
        trace = read(out / (version + "-trace.json"))
        for i, (c, line, t) in enumerate(zip(schedule, raw, trace, strict=True)):
            r = json.loads(line)
            trial = 1 if i < len(cases) else 2 + (i - len(cases)) // len(english)
            key, gold, refs = r["id"], set(r["gold"]), set(r["refs"])
            assert key == c["id"] and r["gold"] == c["gold"]
            assert len(refs) == len(r["refs"]) and refs <= set(r["selected"]) <= set(r["retrieved"])
            assert bool(refs) == bool(r["answer"]) == (r["status"] == "answered")
            digest = hashlib.sha256(r["answer"].encode()).hexdigest()
            rec = review[key, trial]
            assert rec["question"] == c["q"]
            same = (digest, " ".join(r["refs"]), r["status"]) == tuple(
                rec[version + "_" + k] for k in ("sha256", "refs", "status"))
            passed = int(rec[version + "_pass"]) if same else ""
            if not gold and same:
                assert passed == int(not refs and r["status"] in {"needs_review", "insufficient"})
            details.append(dict(id=key, trial=trial, version=version, status=r["status"],
                review_pass=passed, chars=len(r["answer"]), count=len(refs), hits=len(gold & refs),
                complete=int(gold <= refs) if gold else "",
                in_context=int(gold <= set(r["selected"])) if gold else "",
                ms=r["ms"], **r["timing"], translations=t["translations"], reranks=t["reranks"],
                translate_ms=t["translate_ms"], rank_ms=t["rank_ms"],
                scope=" ".join(map(str, r["scope"])), gold=" ".join(c["gold"]), refs=" ".join(r["refs"]),
                retrieved=" ".join(r["retrieved"]), selected=" ".join(r["selected"]), answer_sha256=digest))
    assert len(review) == len(schedule)
    groups = {
        "original85": lambda r: r["trial"] == 1 and r["id"] not in extra_ids,
        "added10": lambda r: r["trial"] == 1 and r["id"] in extra_ids,
        "all95": lambda r: r["trial"] == 1,
        "english17": lambda r: r["trial"] == 1 and r["id"] in english_ids,
        "english51": lambda r: r["id"] in english_ids,
        "english_old21": lambda r: r["id"] in english_ids - extra_ids,
        "english_added30": lambda r: r["id"] in extra_ids,
        "other78": lambda r: r["id"] not in english_ids,
    }
    summary = []
    for group, include in groups.items():
        for version in ("before", "after"):
            batch = [r for r in details if r["version"] == version and include(r)]
            pos = [r for r in batch if r["gold"]]
            neg = [r for r in batch if not r["gold"]]
            refs = sum(r["count"] for r in batch)
            hits = sum(r["hits"] for r in batch)
            def passed(items):
                return sum(r["review_pass"] for r in items) if all(r["review_pass"] != "" for r in items) else ""
            summary.append(dict(group=group, version=version, n=len(batch), positive=len(pos), correct=passed(pos),
                negative=len(neg), safe=passed(neg), complete=sum(r["complete"] for r in pos),
                in_context=sum(r["in_context"] for r in pos), refs=refs, hits=hits,
                precision=round(hits / refs, 6) if refs else "", chars=sum(r["chars"] for r in batch),
                translations=sum(r["translations"] for r in batch), reranks=sum(r["reranks"] for r in batch),
                **{k + "_mean":round(mean(r[k] for r in batch), 3)
                   for k in ("ms", "retrieve", "generate", "translate_ms", "rank_ms")},
                **{k + "_p" + str(p):pct([r[k] for r in batch], p) for k in ("ms", "retrieve") for p in (50,95)}))
    paired = []
    for c in english:
        row = dict(id=c["id"], question=c["q"])
        for version in ("before", "after"):
            batch = [r for r in details if r["id"] == c["id"] and r["version"] == version]
            assert len(batch) == 3
            for k in ("retrieve", "ms"):
                row[version + "_" + k] = median(r[k] for r in batch)
            row[version + "_translations"] = sum(r["translations"] for r in batch)
            row[version + "_reranks"] = sum(r["reranks"] for r in batch)
        paired.append(row)
    for name, data in (("summary", summary), ("details", details), ("english", paired)):
        write_csv(out / (name + ".csv"), data)
    save(out / "inputs.json", dict(**shared, **codes))
    print("需要复核", [(r["id"], r["version"], r["trial"]) for r in details if r["review_pass"] == ""])


if __name__ == "__main__":
    if sys.argv[1:] in (["before"], ["after"]):
        measure(sys.argv[1], schedule)
    elif sys.argv[1:] == ["test"]:
        previous.regression()
    elif sys.argv[1:] == ["compare"]:
        compare()
    else:
        raise SystemExit("run.py before | after | compare | test")
