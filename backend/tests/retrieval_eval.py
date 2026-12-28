"""第 70 步。仅访问本机 Ollama，按全部段落精确排序。"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

if __package__:
    from .embedding_smoke import MODEL, api, embed, loaded_model
else:
    from embedding_smoke import MODEL, api, embed, loaded_model

CASES = Path(__file__).with_name("retrieval_cases.json")
MODES = ("仅正文", "标题＋正文")
KS = (1, 3, 5)
THRESHOLDS = (0.4, 0.5, 0.6, 0.7, 0.8)


def load_cases():
    data = json.loads(CASES.read_text(encoding="utf-8"))
    chunks = {
        f"{doc}{i}": (title, body)
        for doc, (title, paragraphs) in data["documents"].items()
        for i, body in enumerate(paragraphs, 1)
    }
    cases = {}
    for qid, group, query, gold, answer in data["questions"]:
        if qid in cases or len(set(gold)) != len(gold) or not set(gold) <= chunks.keys():
            raise ValueError(f"{qid} 题号或证据编号错误")
        if group in ("资料缺项", "无关问题"):
            valid = not gold
        elif group == "跨资料":
            valid = len({key[0] for key in gold}) >= 2
        else:
            valid = len(gold) == 1
        if not valid:
            raise ValueError(f"{qid} 证据数量与题型不匹配")
        if group == "无共同关键词":
            common = set(query) & set("".join(chunks[gold[0]]))
            if any(c.isalnum() for c in common):
                raise ValueError(f"{qid} 与目标标题或正文有共同字符")
        cases[qid] = (group, query, gold, answer)
    return chunks, cases


def encode(texts):
    vectors = []
    for i in range(0, len(texts), 8):
        batch, *_ = embed(texts[i:i + 8])
        vectors.extend(batch)
    return vectors


def cosine(a, b):
    return math.sumprod(a, b) / (math.hypot(*a) * math.hypot(*b))


def rank(query, vectors):
    pairs = [(key, cosine(query, v)) for key, v in vectors.items()]
    return sorted(pairs, key=lambda pair: (-pair[1], pair[0]))


def evaluate(chunks, cases):
    queries = encode([case[1] for case in cases.values()])
    runs = {}
    for mode in MODES:
        texts = [body if mode == MODES[0] else title + "\n" + body
                 for title, body in chunks.values()]
        vectors = dict(zip(chunks, encode(texts), strict=True))
        runs[mode] = {qid: rank(q, vectors) for qid, q in zip(cases, queries, strict=True)}
    return runs


def metrics(cases, rankings, k):
    any_hit = complete = total = 0
    for qid, (_, _, gold, _) in cases.items():
        if gold:
            top = {key for key, _ in rankings[qid][:k]}
            total += 1
            any_hit += bool(top.intersection(gold))
            complete += top.issuperset(gold)
    return any_hit, complete, total


def gate_errors(cases, rankings, threshold):
    # 只判整道题是否放行，不对候选逐段过滤。
    missed = []
    false_accepts = []
    for qid, (_, _, gold, _) in cases.items():
        passed = rankings[qid][0][1] >= threshold
        if gold and not passed:
            missed.append(qid)
        if not gold and passed:
            false_accepts.append(qid)
    return missed, false_accepts


def write_csv(path, chunks, cases, runs):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["方案", "题号", "类型", "问题", "预期段落", "预期答案", "排名",
                         "段落", "余弦相似度", "是否预期", "资料标题", "段号", "原文"])
        for mode, rankings in runs.items():
            for qid, ranking in rankings.items():
                group, query, gold, answer = cases[qid]
                for i, (key, score) in enumerate(ranking, 1):
                    writer.writerow([mode, qid, group, query, " ".join(gold), answer,
                                     i, key, score, int(key in gold), chunks[key][0],
                                     key[1:], chunks[key][1]])


def fraction(count, total):
    return f"{count}/{total}（{count / total:.1%}）"


def write_tables(path, cases, runs, model, version):
    digest = hashlib.sha256(CASES.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    lines = [
        "# 中文检索逐题实测", "",
        f"Ollama {version} · `{MODEL}` · {model['details']['quantization_level']} · "
        f"1024 维 · 上下文 {model['context_length']} · 禁止截断", "",
        f"模型摘要 `{model['digest']}`", "",
        f"样例 SHA-256（LF）`{digest}`", "",
        "仅使用问题原句。A2 表示 A 资料第 2 段。相似度显示四位小数，排序和阈值判断使用原值。"
        "参见[全部排名与原文](rankings.csv)。", "",
        "## 有依据题", "",
        "| 范围 | 输入 | K | 至少命中一段 | 找齐全部依据 |",
        "|---|---|---:|---:|---:|",
    ]
    for group in ["全部"] + list(dict.fromkeys(g for g, _, gold, _ in cases.values() if gold)):
        subset = {qid: c for qid, c in cases.items() if group == "全部" or c[0] == group}
        for mode, rankings in runs.items():
            for k in KS:
                hit, full, n = metrics(subset, rankings, k)
                lines.append(f"| {group} | {mode} | {k} | {fraction(hit,n)} | {fraction(full,n)} |")
    lines += ["", "## 阈值试验", "", "仅当第一名分数 ≥ 阈值时放行。误拒按有依据题计，误放按无依据题计。"
              "放行不代表已经找齐依据。", "",
              "| 输入 | 阈值 | 误拒 | 误放 | 误放题号 |", "|---|---:|---:|---:|---|"]
    n = sum(bool(c[2]) for c in cases.values())
    for mode, rankings in runs.items():
        for t in THRESHOLDS:
            miss, false = gate_errors(cases, rankings, t)
            lines.append(f"| {mode} | {t:.2f} | {len(miss)}/{n} | {len(false)}/{len(cases)-n} "
                         f"| {' '.join(false) or '—'} |")
    lines += ["", "## 标注与证据名次", "", "名次顺序与预期段落一一对应。空标注的题目不参与命中率计算。", "",
              "| 编号 | 类型 | 原问题 | 预期答案 | 预期段落 | 仅正文名次 | 标题＋正文名次 |",
              "|---|---|---|---|---|---:|---:|"]
    for qid, (group, query, gold, answer) in cases.items():
        cells = [qid, group, query, answer, "、".join(gold) or "—"]
        for rankings in runs.values():
            positions = {key: str(i) for i, (key, _) in enumerate(rankings[qid], 1)}
            cells.append("、".join(positions[key] for key in gold) or "—")
        lines.append("| " + " | ".join(cells) + " |")
    for mode, rankings in runs.items():
        lines += ["", f"## {mode}前五名", "", "粗体为预期段落。", "",
                  "| 题号 | 1 | 2 | 3 | 4 | 5 |", "|---|---|---|---|---|---|"]
        for qid, ranking in rankings.items():
            cells = [qid]
            for key, score in ranking[:5]:
                label = f"{key} {score:.4f}"
                cells.append(f"**{label}**" if key in cases[qid][2] else label)
            lines.append("| " + " | ".join(cells) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="实验输出目录")
    out = parser.parse_args().out
    chunks, cases = load_cases()
    version = api("version")["version"]
    runs = evaluate(chunks, cases)
    model = loaded_model()
    if not model:
        raise RuntimeError("无法确认运行中的嵌入模型")
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "rankings.csv", chunks, cases, runs)
    write_tables(out / "results.md", cases, runs, model, version)
    for mode, rankings in runs.items():
        for k in KS:
            hit, full, n = metrics(cases, rankings, k)
            print(f"{mode} Top-{k} 命中 {hit}/{n}，找齐 {full}/{n}")
    print(out.resolve())


if __name__ == "__main__":
    main()
