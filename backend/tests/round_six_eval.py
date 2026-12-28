"""同一套判分检查旧版与新版。每组测试新建账号，旧题沿用原有预期。"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from tests.field_eval import evaluate
from tests.isolated_app import isolated_app
from tests.round_five_eval import SUITES

NEW = ("six", "round6_holdout", 48)
ALL = SUITES + [("transfer", "round5_transfer", 16), NEW, ("extra", "round6_transfer", 32)]


def expression(answer):
    """供复核的语言信号。保留出处和原句有时是必要的，不据此改变业务分数。"""
    clauses = [s for s in re.split(r"[，。；\n]", answer) if len(s) >= 5]
    return {
        "title": "《" in answer,
        "repeat": len(clauses) > len(set(clauses)) or bool(
            re.search(r"([^，。；\n]{6,})[，。；\n][^，。；\n]*\1", answer)),
        "generic": bool(re.search(r"的金额更|的数值更|的时长更|在先，|在后。|两项相同。", answer)),
    }


def run(out, baseline=False):
    suites = [NEW] if baseline else ALL
    # 在启动临时库之前检查跨题库的编号，避免重复编号导致整轮中途退出。
    ids = set()
    for _, source, size in suites:
        cases = json.loads(Path(__file__).with_name(source + ".json").read_bytes())
        keys = [row["id"] for row in cases["questions"] + cases["memories"]]
        if len(keys) != size or len(set(keys)) != size or ids.intersection(keys):
            raise ValueError(f"题量不符或编号重复：{source}")
        ids.update(keys)
    out.mkdir(exist_ok=False, parents=True)
    result = {}
    failures = []
    seen = set()
    with isolated_app() as app:
        for name, source, size in suites:
            raw = Path(__file__).with_name(source + ".json").read_bytes()
            rows = []
            for row in evaluate(app, json.loads(raw)):
                assert row["id"] not in seen
                seen.add(row["id"])
                if "answer" in row:
                    row["expression"] = expression(row["answer"])
                if row["errors"]:
                    failures.append(row["id"])
                rows.append(row)
                if not len(rows) % 16:
                    print(name, len(rows), "/", size, flush=True)
            assert len(rows) == size
            stats = {}
            for part, qa in [("rag", True), ("memory", False)]:
                group = [r for r in rows if ("answer" in r) == qa]
                stats[part] = [sum(not r["errors"] for r in group), len(group)]
            result[name] = dict(**stats, sha256=hashlib.sha256(raw).hexdigest())
            (out / (name + ".json")).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
            print(name, stats, flush=True)
    result["review"] = failures
    (out / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print("Review", failures)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.out, args.baseline)
