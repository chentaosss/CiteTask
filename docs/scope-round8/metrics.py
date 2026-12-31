"""按第七轮分母计算对照表。"""
import csv
from pathlib import Path

here = Path(__file__).resolve().parent


def report(folder):
    with (folder/"summary.csv").open(encoding="utf-8-sig") as f:
        rows = {d["group"]: d for d in csv.DictReader(f)}
    a = rows["all"]

    def ratio(k, n, row=a):
        return f'{row[k]}/{row[n]} ({100*int(row[k])/int(row[n]):.2f}%)'

    return [ratio("correct", "n"), ratio("refused_positive", "positive"),
            ratio("safe", "negative"), ratio("refs_strict", "positive"),
            ratio("refs_alt", "positive"), ratio("hits", "count"),
            ratio("alt_hits", "count"), *[ratio("correct", "n", rows[g])
            for g in ("follow", "tables", "code", "main", "blind")],
            a["p50_ms"], a["p95_ms"]]


labels = "准确率 误拒率 安全拒答率 严格证据完整率 等价证据完整率 严格引用精度 等价引用精度 追问 表格 代码 主测 原盲测 P50毫秒 P95毫秒".split()
print("| 指标 | 第七轮 | 第八轮 |\n|---|---:|---:|")
for label, before, after in zip(labels, report(here.parent/"generalization-round7"), report(here), strict=True):
    print(f"| {label} | {before} | {after} |")
