"""第五轮 200 道历史题与 48 道独立题。复用同一评分函数，每组使用全新的两个账号。"""
import argparse
import hashlib
import json
from pathlib import Path

from tests.field_eval import evaluate
from tests.isolated_app import isolated_app


SUITES = [
    ("field", "field_cases", 96),
    ("holdout", "round4_holdout", 48),
    ("fresh", "round4_fresh", 32),
    ("blind", "round4_blind", 24),
    ("fifth", "round5_holdout", 48),
]


def run(out, transfer=False):
    out.mkdir(parents=True, exist_ok=False)
    failures = []
    seen = set()
    summary = {}
    with isolated_app() as app:
        suites = SUITES + ([("transfer", "round5_transfer", 16)] if transfer else [])
        for name, source, size in suites:
            raw = Path(__file__).with_name(source + ".json").read_bytes()
            rows = []
            for r in evaluate(app, json.loads(raw)):
                assert r["id"] not in seen
                seen.add(r["id"])
                rows.append(r)
                if r["errors"]:
                    failures.append(r["id"])
                if len(rows) % 12 == 0 or len(rows) == size:
                    print(name, len(rows), "/", size, flush=True)
            assert len(rows) == size
            counts = {}
            for section, is_qa in [("rag", True), ("memory", False)]:
                subset = [r for r in rows if ("refs" in r) == is_qa]
                assert len(subset) * 2 == size
                counts[section] = sum(not r["errors"] for r in subset)
            summary[name] = dict(**counts, total=size, sha256=hashlib.sha256(raw).hexdigest())
            (out / (name + ".json")).write_text(
                json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
            print(name, counts, flush=True)
    summary["review"] = failures
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print("Review", failures)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--transfer", action="store_true", help="追加末轮独立验证题")
    args = parser.parse_args()
    run(args.out, args.transfer)
