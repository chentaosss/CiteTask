"""保留原判分。仅对开发前已经标出的三道歧义题另列独立核验列。"""
from pathlib import Path
from collections import Counter
import csv
import json
import statistics

base = Path(__file__).resolve().parent


def rows(name):
    return [json.loads(s) for s in (base/name).read_text(encoding="utf8").splitlines()]


def write_csv(name, header, table):
    with (base/name).open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for record in table:
            writer.writerow(["、".join(map(str,v)) if isinstance(v,list) else v for v in record])


def stats(data):
    return {"pass": sum(not x["errors"] for x in data), "total": len(data),
            "ms": sum(x["ms"] for x in data), "median_ms": statistics.median(x["ms"] for x in data),
            "status": dict(Counter(x["status"] for x in data))}


old = rows("baseline.jsonl")
new = rows("confirmed.jsonl")
fresh = rows("challenge.jsonl")
retest = rows("challenge-confirmed.jsonl")
assert len(new) == len(old) == 38 and len(fresh) == len(retest) == 16
table = []
for label, before, after in [("同题",old,new),("迁移",fresh,retest)]:
    for a,b in zip(before,after,strict=True):
        assert all(a[k]==b[k] for k in ("id","q","refs","terms"))
        table.append([label,b["id"],b["q"],b["refs"],b["terms"],a["actual"],a["answer"] or a["message"],
                      a["errors"] or "通过",b["resolved"],b["status"],b["actual"],b["answer"] or b["message"],
                      b["errors"] or "通过",a["ms"],b["ms"]])
write_csv("54项分项回答对照.csv",
          ["组别","编号","问题","预期出处","预期要点","基线或首次引用","基线或首次回答","基线或首次判分",
           "最终解析","最终状态","最终引用","最终回答","最终判分","基线或首次毫秒","最终毫秒"],table)

legacy = rows("final-replay/checks.jsonl")
assert len(legacy) == 406
criteria = json.loads((base/"criteria.json").read_bytes())
table = []
changed = []
failed = []
for r in legacy:
    case = r["id"]
    rule = criteria.get(case)
    if r["errors"] != r["before"]:
        changed.append(case)
    if rule:
        passed = (r["status"]=="answered" and sorted(r["actual"])==sorted(rule["refs"].split())
                  and all(t in r["answer"] for t in rule["terms"]))
    else:
        passed = not r["errors"]
    if not passed:
        failed.append(case)
    table.append([r["suite"],case,r["q"],r.get("resolved",""),r.get("refs",""),r.get("terms",r.get("want","")),
                  r.get("status",""),r.get("answer",""),r["actual"],r["before"] or "通过",r["errors"] or "通过",
                  rule["refs"] if rule else "",rule["terms"] if rule else "","通过" if passed else "失败",r["ms"]])
write_csv("406项历史回归双口径.csv",["题组","编号","问题","解析","原预期引用","原预期要点","实际状态","回答","现引用或结果",
          "历史判分","本轮原判分","变更预期引用","变更预期要点","本轮分项标准","毫秒"],table)
summary = {"baseline": stats(old),"new":stats(new),"first_transfer":stats(fresh),"retest":stats(retest),
           "legacy":{"total":len(legacy),"previous":sum(not x["before"] for x in legacy),
                     "original":sum(not x["errors"] for x in legacy),"changed":changed,
                     "itemized":len(legacy)-len(failed),"failed":failed,
                     "ms":sum(x["ms"] for x in legacy)}}
(base/"summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
print(summary)
