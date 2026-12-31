"""离线复查代码快照、引用、评分及补充题。无需连接数据库或模型。"""
import csv
import json
import sys
from pathlib import Path
from zipfile import ZipFile

here = Path(__file__).resolve().parent
root = here.parents[1]
sys.path.insert(0, str(here.parent / "generalization-round7"))
import score


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def same(a, b):
    return all(a[k] == b[k] for k in ("answer_sha256", "status", "refs", "resolved"))


meta = json.loads((here / "run.json").read_bytes())
assert meta["verified"] and meta["models"] == score.seal["inputs"]["models"]
for group in ("main", "blind", "holdout"):
    run = meta[group]
    assert run["total"] == run["ready"] == run["saved"] > 0
if "--current" in sys.argv:
    assert {p.name: score.digest(p.read_bytes()) for p in (root / "backend/app").glob("*.py")} == meta["code"]

log = (here / "backend.log").read_text(encoding="utf8")
assert log.count(" ... ok\n") == 335 and "Ran 335 tests" in log and log.rstrip().endswith("OK")
before = read(here.parent / "scope-followup/results.csv")
after = read(here / "results.csv")
assert len(after) == len(before) == len(score.cases)
checked = []
for a, b in zip(before, after, strict=True):
    assert all(a[k] == b[k] for k in ("id", "split", "question", "requirements", "evidence", "turn"))
    if same(a, b):
        assert a["review"] == b["review"]
    row = score.score(dict(b))
    assert {k: str(v) for k, v in row.items()} == b
    checked.append(row)
groups = {g["group"]: g for g in read(here / "summary.csv")}
for name in ("all", "main", "blind", "follow", "tables", "code"):
    batch = [r for r in checked if name in ("all", r["split"])
             or name == "follow" and int(r["turn"]) > 1
             or name in ("tables", "code") and r["id"].startswith("T")
             and (r["evidence"][0] in "IGMC") == (name == "tables")]
    assert {k: str(v) for k, v in score.summary(name, batch).items()} == groups[name]

if "--raw" in sys.argv:
    with ZipFile(root.parent / "tmp/precision-replays.zip") as z:
        assert z.testzip() is None
        for split in ("main", "blind"):
            lines = z.read("final/" + split + ".jsonl").splitlines()
            for line, row in zip(lines, (r for r in after if r["split"] == split), strict=True):
                raw = json.loads(line)
                text = raw.pop("answer")
                assert score.digest(text.encode()) == row["answer_sha256"] and len(text) == int(row["chars"])
                for key, value in raw.items():
                    assert row[key] == (" ".join(value) if isinstance(value, list) else
                                        "" if value is None else str(value)), (raw["id"], key)

source = (here.parent / "scope-round8/holdout.json").read_bytes()
assert meta["holdout_sha256"] == score.digest(source)
cases = json.loads(source)["cases"]
lines = (here / "holdout.jsonl").read_text(encoding="utf8").splitlines()
for (key, _, ref, fact), line in zip(cases, lines, strict=True):
    row = json.loads(line)
    assert row["id"] == key and row["http"] == 200
    if ref == "-":
        assert row["status"] in ("needs_review", "insufficient") and not row["refs"] and not row["answer"]
    else:
        assert row["status"] == "answered" and row["refs"] == [ref] and fact in row["answer"]
print("核对通过", len(after), "道回归题和", len(cases), "道补充题")
print("变动已答", sum(not same(a, b) and b["status"] == "answered" for a, b in zip(before, after)))
for field in ("correct", "readable", "refs_strict"):
    for v in ("1", "0"):
        print(field, "转为", v, *[a["id"] for a, b in zip(before, after) if a[field] != b[field] == v])
