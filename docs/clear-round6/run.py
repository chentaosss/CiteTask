"""复用第五轮的题序、计时、摘要评分及隔离回归；补充可读性和逐对核对。"""
import csv
import json
import re
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("focus", HERE.parent / "focus-round5" / "run.py")
focus = module_from_spec(spec)
spec.loader.exec_module(focus)
from common import out, pct, read, write_csv
from app import reading


def rows(file):
    with file.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def compare():
    # 第五轮 compare 只读 HERE 下的 review.csv，实际输出一律在本次临时目录。
    focus.HERE = HERE
    focus.compare()
    info = read(out / "inputs.json")
    old = read(HERE.parent / "focus-round5" / "inputs.json")
    for key in ("source", "cases", "models"):
        assert info[key] == old[key]
    print("与第五轮向量摘要一致", info["encoded"] == old["encoded"])
    assert info["before"] == old["after"]
    details = rows(out / "details.csv")
    english = {c["id"] for c in focus.english}
    review = rows(HERE / "review.csv")
    paired, metrics = [], []
    for version in ("before", "after"):
        records = [json.loads(line) for line in (out / (version + ".jsonl")).read_text(
            encoding="utf8").splitlines()]
        batch = [d for d in details if d["version"] == version]
        for r, d, mark in zip(records, batch, review, strict=True):
            assert (d["id"], d["trial"]) == (mark["id"], mark["trial"])
            sources = [focus.previous.study.sources[k] for k in r["refs"]]
            text = r["answer"]
            for title, _ in sources:
                text = text.replace("《" + title + "》", "")
            d.update(english_source=int(any(reading.english([{"content": s}])
                     and not re.search("[\u3400-\u9fff]", s) for _, s in sources)),
                     han=len(re.findall("[\u3400-\u9fff]", text)),
                     latin=len(re.findall("[a-zA-Z]", text)),
                     readable=mark[version + "_readable"] if d["review_pass"] else "")
        if version == "before":
            baseline = batch
        else:
            for a, b, mark in zip(baseline, batch, review, strict=True):
                paired.append(dict(id=a["id"], trial=a["trial"], question=mark["question"],
                    **{k + "_equal": int(a[k] == b[k]) for k in (
                        "scope", "retrieved", "selected", "status", "refs", "answer_sha256")},
                    before_chars=a["chars"], after_chars=b["chars"], review=mark["review"]
                    if a["review_pass"] and b["review_pass"] else "需复核"))
        for label, group in (
            ("all95", [d for d in batch if d["trial"] == "1"]),
            ("english17", [d for d in batch if d["trial"] == "1" and d["id"] in english]),
            ("english51", [d for d in batch if d["id"] in english]),
            ("additional_english", [d for d in batch if d["id"] not in english and d["english_source"]]),
            ("other78", [d for d in batch if d["id"] not in english]),
        ):
            pos = [d for d in group if d["status"] == "answered"]
            lengths = [int(d["chars"]) for d in pos]
            han, latin = (sum(int(d[k]) for d in pos) for k in ("han", "latin"))
            if not lengths:
                continue
            metrics.append(dict(group=label, version=version, answers=len(pos), chars=sum(lengths),
                mean_chars=round(mean(lengths), 2), median_chars=median(lengths), p95_chars=pct(lengths, 95),
                han=han, latin=latin, han_ratio=round(han / (han + latin), 5) if han + latin else "",
                mean_answer_ms=round(mean(float(d["ms"]) for d in pos), 2),
                readable=sum(int(d["readable"]) for d in pos) if all(d["readable"] for d in pos) else ""))
    write_csv(out / "details.csv", details)
    write_csv(out / "pairs.csv", paired)
    write_csv(out / "reading.csv", metrics)


if __name__ == "__main__":
    if sys.argv[1:] in (["before"], ["after"]):
        focus.measure(sys.argv[1], focus.schedule)
    elif sys.argv[1:] == ["test"]:
        focus.previous.regression()
    elif sys.argv[1:] == ["compare"]:
        compare()
    else:
        raise SystemExit("run.py before | after | compare | test")
