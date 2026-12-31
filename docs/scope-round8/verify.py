"""离线验证冻结摘要、授权组边界、回归分数和合成题证据。"""
import csv
import hashlib
import json
import statistics
from pathlib import Path

here = Path(__file__).resolve().parent
prev = here.parent/"generalization-round7"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


meta = json.loads((here/"run.json").read_bytes())
assert meta["verified"] and all(digest(here.parents[1]/"backend/app"/f) == h for f,h in meta["code"].items())
assert digest(here/"holdout.json") == "d9b2d1be36b6ce4e688898982f34db2c557f08e0befcdb66044ee487f4a59587"
old = {r["id"]:r for r in read_csv(prev/"results.csv")}
rows = read_csv(here/"results.csv")
assert len(rows) == len(old) == 190 and {r["id"] for r in rows} == old.keys()
grades = json.loads((here/"grades.json").read_bytes())
sources = {s["key"]:s["split"] for s in json.loads((prev/"sources.json").read_bytes())}
for r in rows:
    p = old[r["id"]]
    assert all(r[k] == p[k] for k in ("question","requirements","evidence","split"))
    assert set(r["refs"].split()) <= set(r["selected"].split()) <= set(r["retrieved"].split())
    assert all(sources[x.split(".")[0]] == r["split"] for x in r["retrieved"].split())
    if r["status"] == "answered":
        if r["id"] in grades:
            assert grades[r["id"]] == [r["review"],r["note"]]
        else:
            assert all(r[k] == p[k] for k in ("status","refs","answer_sha256","resolved","review"))
summary = read_csv(here/"summary.csv")[0]
for key in ("correct","positive","false_refusal","refs_strict","refs_alt","hits","alt_hits","count"):
    assert sum(int(r[key] or 0) for r in rows) == int(summary["refused_positive" if key=="false_refusal" else key])
for before, after in (("0","1"),("1","0")):
    changed = [r["id"] for r in rows if old[r["id"]]["correct"]==before and r["correct"]==after]
    print(before, after, len(changed), changed)
cases = json.loads((here/"holdout.json").read_bytes())["cases"]
trial = [json.loads(line) for line in (here/"holdout.jsonl").read_text(encoding="utf8").splitlines()]
assert len(cases)==len(trial)==8
for (key, question, ref, fact), r in zip(cases, trial, strict=True):
    assert r["id"]==key and r["http"]==200
    if ref=="-":
        assert r["status"] in ("insufficient","needs_review") and not r["refs"] and not r["answer"]
    else:
        assert r["status"]=="answered" and fact in r["answer"] and r["refs"]==[ref]
assert trial[1]["sent"]
times = [r["ms"] for r in trial]
print("holdout", len(trial), statistics.median(times), max(times))
