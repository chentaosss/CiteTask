"""列出不能复用原审阅的已答记录，供人工核读。"""
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
temp = here.parents[2]/"tmp"/os.environ["CITETASK_STUDY_RUN"]
old = {r["id"]: r for r in csv.DictReader((here.parent/"generalization-round7/results.csv").open(encoding="utf-8-sig"))}
for group in ("main", "blind"):
    path = temp/(group+".jsonl")
    if not path.exists():
        continue
    for line in path.read_text(encoding="utf8").splitlines():
        d = json.loads(line)
        k = d["id"]
        p = old[k]
        if d["status"] != "answered":
            continue
        if p["answer_sha256"] == hashlib.sha256(d["answer"].encode()).hexdigest() and p["refs"] == " ".join(d["refs"]) and p["resolved"] == d["resolved"] and p["status"] == d["status"]:
            continue
        if len(sys.argv)>1 and k in sys.argv[1:]:
            print(k,p["question"],d["answer"])
        elif len(sys.argv)==1:
            print(k,p["requirements"]," ".join(d["refs"]),d["answer"][:120].replace("\n"," "),len(d["answer"]))
