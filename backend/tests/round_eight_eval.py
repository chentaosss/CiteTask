"""第八轮。旧题沿用原判分，新增对话始终使用上一次成功回答的上下文。"""
import argparse
import hashlib
import json
from pathlib import Path

from tests.field_eval import evaluate
from tests.isolated_app import isolated_app
from tests.round_seven_eval import dialogues
from tests.round_six_eval import ALL


HISTORY = ALL + [
    ("dialogues", "round7_dialogues", 67, ""),
    ("independent", "round7_independent", 48, "I-"),
    ("transfer7", "round7_transfer", 36, "T-"),
]
SCENARIOS = ("scenarios", "round8_scenarios", 83, "R8-")
HOLDOUT = ("holdout8", "round8_holdout", 48, "H8-")
TRANSFER = ("transfer8", "round8_transfer", 24, "T8-")


def run(out, only=False, holdout=False):
    suites = ([] if only else HISTORY) + [SCENARIOS]
    if holdout:
        suites.extend([HOLDOUT, TRANSFER])
    out.mkdir(parents=True, exist_ok=False)
    summary = {}
    failures, seen = [], set()
    with isolated_app() as app:
        for spec in suites:
            name, source, size, *prefix = spec
            raw = Path(__file__).with_name(source + ".json").read_bytes()
            cases = json.loads(raw)
            multi = "conversations" in cases
            stream = dialogues(app, cases, False, prefix[0]) if multi else evaluate(app, cases)
            rows = []
            for row in stream:
                assert row["id"] not in seen, row["id"]
                seen.add(row["id"])
                rows.append(row)
                if row["errors"]:
                    failures.append(row["id"])
                if len(rows) % 16 == 0:
                    print(name, len(rows), "/", size, flush=True)
            assert len(rows) == size
            stats = {"passed": sum(not r["errors"] for r in rows), "total": size,
                     "sha256": hashlib.sha256(raw).hexdigest()}
            if multi:
                groups = {r["id"].rsplit("-", 1)[0] for r in rows}
                stats["conversations"] = len(groups)
                stats["complete"] = len(groups - {r["id"].rsplit("-", 1)[0] for r in rows if r["errors"]})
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
    parser.add_argument("--only", action="store_true")
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    run(args.out, args.only, args.holdout)
