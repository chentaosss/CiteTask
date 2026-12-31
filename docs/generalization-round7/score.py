"""仅离线计分。缺少原始回答时可直接重算存档。新输出与原审阅不一致时拒绝套分。"""
import csv
import hashlib
import json
import math
import os
import re
from collections import Counter
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).resolve().parent
run = os.getenv("CITETASK_STUDY_RUN", "NewDocs7")
assert run.startswith("NewDocs7") and run.isalnum() and run.isascii()
temp = HERE.parents[2]/"tmp"/run


def read(name, sep=","):
    with (HERE/name).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=sep))


def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


cases = {c["id"]: c for c in read("cases.psv", "|")}
sources = {s["key"]: s for s in json.loads((HERE/"sources.json").read_bytes())}
seal = json.loads((HERE/"seal.json").read_bytes())
for name, h in seal["inputs"]["files"].items():
    assert digest((HERE/name).read_bytes()) == h, name


def review():
    old = {d["id"]: d for d in read("results.csv")} if (HERE/"results.csv").exists() else {}
    if not (temp/"main.jsonl").exists():
        return list(old.values())
    gradefile = temp/"grades.json"
    grades = json.loads(gradefile.read_bytes()) if gradefile.exists() else {}
    rows = []
    for split in ("main", "blind"):
        for line in (temp/(split+".jsonl")).read_text(encoding="utf8").splitlines():
            d = json.loads(line)
            k = d["id"]
            body = d.pop("answer")
            for field in ("scope", "refs", "retrieved", "selected"):
                d[field] = " ".join(d[field])
            d.update(chars=len(body), answer_sha256=digest(body.encode()))
            if d["status"] == "answered":
                if k in grades:
                    flag, note = grades[k]
                else:
                    assert k in old and all(d[n] == old[k][n] for n in
                        ("status", "refs", "answer_sha256", "resolved")), f"{k} 需独立复核"
                    flag, note = old[k]["review"], old[k]["note"]
                assert body and d["refs"]
            else:
                assert not body and not d["refs"]
                flag = "-"
                note = d["message"]
            rows.append(dict(**d, review=flag, note=note))
    return rows


def score(d):
    c = cases[d["id"]]
    negative = c["evidence"] == "-"
    allowed = [] if negative else [a.split("/") for a in c["evidence"].split()]
    gold = {a[0] for a in allowed}
    alternative = {x for a in allowed for x in a}
    required = {x.split(".")[0] for x in gold}
    refs = d["refs"].split()
    status, flag = d["status"], d["review"]
    answered = status == "answered"
    refused = status in ("insufficient", "needs_review") and not refs and not int(d["chars"])
    assert len(refs) == len(set(refs))
    assert set(refs) <= set(d["selected"].split()) <= set(d["retrieved"].split())
    assert all(sources[x.split(".")[0]]["split"] == d["split"] for x in d["retrieved"].split())
    assert answered == (flag != "-")
    ok = int(int(d["http"]) == 200 and (refused if negative else flag.startswith("1")))
    d.update(correct=ok, positive=int(not negative), false_refusal=int(not negative and refused),
             omission=int("u" in flag), readable=int("n" not in flag) if answered and
             re.search("[一-鿿]", c["question"]) else "", count=len(refs),
             hits=len(gold.intersection(refs)), alt_hits=len(alternative.intersection(refs)))
    for field in ("retrieved", "selected", "refs"):
        found = set(d[field].split())
        d[field+"_strict"] = int(gold <= found) if gold else ""
        d[field+"_alt"] = int(all(found.intersection(a) for a in allowed)) if gold else ""
    if ok:
        stage = "安全拒答" if negative else "正确"
    elif not answered and not refused:
        stage = "接口或生成故障"
    elif negative:
        stage = "无依据仍答"
    elif not d["retrieved"] and int(d["turn"]) > 1:
        stage = "追问解析"
    elif not d["retrieved"] or (d["scope"] and not required <= set(d["scope"].split())):
        stage = "资料范围"
    elif not d["retrieved_alt"]:
        stage = "候选不全"
    elif not d["selected_alt"]:
        stage = "筛选或装入"
    elif refused:
        stage = "装入后拒答"
    elif not d["refs_alt"]:
        stage = "选引不全"
    else:
        stage = "引齐仍错"
    d["stage"] = stage
    return dict({"id":d["id"],"split":d["split"],"question":c["question"],"requirements":c["requirements"],
                 "evidence":c["evidence"],"correct":ok,"stage":stage,"note":d["note"]}, **d)


def summary(label, rows):
    def total(key):
        return sum(int(d[key] or 0) for d in rows)

    def p95(xs):
        return sorted(xs)[math.ceil(len(xs)*.95)-1] if xs else ""

    times = [float(d["ms"]) for d in rows]
    lengths = [int(d["chars"]) for d in rows if d["status"] == "answered"]
    pos = total("positive")
    return dict(group=label, n=len(rows), correct=total("correct"),
        accuracy_pct=round(total("correct")*100/len(rows), 2), positive=pos,
        pos_correct=sum(d["correct"] for d in rows if d["positive"]),
        refused_positive=total("false_refusal"), negative=len(rows)-pos,
        safe=sum(d["correct"] for d in rows if not d["positive"]),
        answers=len(lengths), omissions=total("omission"),
        **{f:total(f) for f in ("retrieved_strict","retrieved_alt","selected_strict","selected_alt",
                                  "refs_strict","refs_alt","count","hits","alt_hits")},
        zh_answers=sum(d["readable"] != "" for d in rows), readable=total("readable"),
        short=sum(n <= 120 for n in lengths), median_chars=median(lengths) if lengths else "",
        mean_chars=round(mean(lengths),2) if lengths else "", p95_chars=p95(lengths),
        mean_ms=round(mean(times),2), p50_ms=round(median(times),3), p95_ms=p95(times))


if __name__ == "__main__":
    data = [score(d) for d in review()]
    assert len(data) == len(cases) == 190 and {d["id"] for d in data} == cases.keys()
    groups = {"all": data}
    for label in ("main","blind"):
        groups[label] = [d for d in data if d["split"] == label]
    for k in "FQKXBRZVT":
        groups[k] = [d for d in data if d["id"][0] == k]
    groups["follow"] = [d for d in data if int(d["turn"])>1]
    for label, ids in (("统计","IGMC"),("PG","PTVALNEU"),("假期","H"),("Git","D")):
        groups[label] = [d for d in data if (cases[d["id"]]["evidence"] if d["positive"] else
                         cases[d["id"]]["requirements"])[0] in ids]
    for label in ("answered", "needs_review", "insufficient"):
        groups[label] = [d for d in data if d["status"] == label]
    groups["pos_answered"] = [d for d in groups["answered"] if d["positive"]]
    groups["english_query"] = [d for d in data if not re.search("[一-鿿]", cases[d["id"]]["question"])]
    groups["zh_en"] = [d for d in groups["PG"]+groups["Git"] if d["readable"] != ""]
    for label, test in (
        ("year4", lambda q: re.search(r"20[0-9]{2}年",q)),
        ("book_title", lambda q: "《" in q),
        ("no_book_title", lambda q: "《" not in q),
    ):
        groups[label] = [d for d in groups["统计"]+groups["假期"] if d["positive"] and test(cases[d["id"]]["question"])]
    groups["version_guard"] = [d for d in data if d["positive"] and "同名资料的多个版本" in d["message"]]
    groups["guard_year4"] = [d for d in groups["version_guard"] if d in groups["year4"]]
    groups["correct_zh_en"] = [d for d in groups["zh_en"] if d["correct"]]
    groups["tables"] = [d for d in groups["T"] if d in groups["统计"]]
    groups["code"] = [d for d in groups["T"] if d not in groups["统计"]]
    sums = [summary(k,v) for k,v in groups.items() if v]
    for label in ("all", "main", "blind", "follow"):
        print(label, Counter(d["stage"] for d in groups[label]))
    dest = temp if (temp/"main.jsonl").exists() else None
    if dest:
        write(dest/"results.csv",data)
        write(dest/"summary.csv",sums)
    else:
        assert list(csv.DictReader((HERE/"summary.csv").open(encoding="utf-8-sig"))) == [
            {k:str(v) for k,v in s.items()} for s in sums]
        print("归档汇总核对通过")


