"""只读验收档案，复用原评分函数。--current 额外要求当前应用与回放时逐字节相同。"""
import csv
import json
import sys
from pathlib import Path
from zipfile import ZipFile

here = Path(__file__).resolve().parent
old = here.parent / "scope-round8"
sys.path.insert(0, str(here.parent / "generalization-round7"))
import score


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def sha(path):
    return score.digest(path.read_bytes())


meta = json.loads((here / "run.json").read_bytes())
assert meta["verified"] and meta["models"] == score.seal["inputs"]["models"]
assert meta["holdout_sha256"] == sha(old / "holdout.json")
for split in ("main", "blind", "holdout"):
    assert meta[split]["total"] == meta[split]["ready"] > 0
    assert meta[split]["saved"] == meta[split]["ready"]
if "--current" in sys.argv:
    app = here.parents[1] / "backend/app"
    assert {p.name: sha(p) for p in app.glob("*.py")} == meta["code"]

log = (here / "backend.log").read_text(encoding="utf8")
assert log.count(" ... ok\n") == 319 and "Ran 319 tests" in log and log.rstrip().endswith("OK")

before = read(old / "results.csv")
after = read(here / "results.csv")
assert len(before) == len(after) == len(score.cases)
if "--raw" in sys.argv:
    # 原始正文只在本地存放。核对摘要和引用，不能自动断定回答正确。
    with ZipFile(here.parents[2] / "tmp/scope-followup-replays.zip") as z:
        for split in ("main", "blind"):
            lines = z.read("final/" + split + ".jsonl").splitlines()
            for line, record in zip(lines, (r for r in after if r["split"] == split), strict=True):
                raw = json.loads(line)
                assert score.digest(raw["answer"].encode()) == record["answer_sha256"]
                assert len(raw["answer"]) == int(record["chars"])
                for key, value in raw.items():
                    if key != "answer":
                        assert record[key] == (" ".join(value) if isinstance(value, list) else
                                               "" if value is None else str(value)), (raw["id"], key)
delta = {"修复": [], "退步": []}
reviewed = 0
checked = []
for a, b in zip(before, after, strict=True):
    assert all(a[k] == b[k] for k in ("id", "split", "question", "requirements", "evidence", "turn"))
    if all(a[k] == b[k] for k in ("status", "resolved", "refs", "answer_sha256")):
        assert a["review"] == b["review"]
    elif b["status"] == "answered":
        reviewed += 1
    if a["correct"] != b["correct"]:
        delta["修复" if a["correct"] == "0" else "退步"].append(b["id"])
    data = score.score(dict(b))
    assert {k: str(v) for k, v in data.items()} == b
    checked.append(data)

for group in read(here / "summary.csv"):
    label = group["group"]
    if label not in ("all", "main", "blind", "follow", "tables", "code"):
        continue
    items = [d for d in checked if label in ("all", d["split"])
             or label == "follow" and int(d["turn"]) > 1
             or label in ("tables", "code") and d["id"].startswith("T")
             and (d["split"] == "main" and d["evidence"][0] in "IGMC") == (label == "tables")]
    assert {k: str(v) for k, v in score.summary(label, items).items()} == group

cases = json.loads((old / "holdout.json").read_bytes())["cases"]
lines = (here / "holdout.jsonl").read_text(encoding="utf8").splitlines()
for (key, _, ref, fact), line in zip(cases, lines, strict=True):
    row = json.loads(line)
    assert row["id"] == key and row["http"] == 200
    if ref == "-":
        assert row["status"] in ("needs_review", "insufficient") and not row["refs"] and not row["answer"]
    else:
        assert row["status"] == "answered" and row["refs"] == [ref] and fact in row["answer"]
print("核对通过", len(after), "道回归题，变动已答", reviewed, "道，补充题", len(cases), "道")
for label, ids in delta.items():
    print(label, len(ids), *ids)
