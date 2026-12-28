"""八组问号与句号对照，用同一份模型输出验证程序的后处理。"""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

from app import memory_suggestions
from tests.field_eval import CASES


def compare():
    for case in CASES["memories"][:16]:
        if "？" not in case["q"][:-1]:
            continue
        for mark in ("？", "。"):
            q = case["q"].replace("？", mark)
            raw = memory_suggestions._extract(q, [])
            with patch.object(memory_suggestions, "_extract", return_value=raw):
                candidate = memory_suggestions.suggest(q, [], [])
            yield dict(id=case["id"], query=q, raw=raw, suggestion=candidate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with args.out.open("x", encoding="utf8") as out:
        json.dump(list(compare()), out, ensure_ascii=False, indent=2)
