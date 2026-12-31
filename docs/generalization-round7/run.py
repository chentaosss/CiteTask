"""从仓库根目录运行。只使用每组新建的隔离数据库和本地独立模型。"""
import csv
import json
import secrets
import sys
from datetime import datetime
from unittest.mock import patch

from corpus import HERE, ROOT, RUN, TEMP, load, sha

sys.path.insert(0, str(HERE.parent / "retrieval-study"))
# common 加载时验证旧输入。这里只使用隔离、计时和文件接口，不读取旧向量。
from common import db, isolated_app, models, ms, ollama, read, save, write_csv
from app import embedding_jobs, semantic, generation

sources = read(HERE / "sources.json")
history = read(HERE.parent / "clear-round6/inputs.json")
seal = HERE / "seal.json"


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def inputs():
    files = {f: sha((HERE / f).read_bytes()) for f in
             ["cases.psv", "sources.json", "protocol.md", "corpus.py", "run.py"]}
    code = {p.name: sha(p.read_bytes()) for p in (ROOT / "backend/app").glob("*.py")}
    assert len(code) == 35 and code == history["after"]
    return dict(files=files, after=code, models=history["models"])


def schedule():
    src = {s["key"]: s for s in sources}
    with (HERE / "cases.psv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f, delimiter="|"))
    old = {x["q"] for x in history["cases"] + read(HERE.parent / "round9/cases.json")}
    assert len(rows) == len({c["id"] for c in rows}) == len({c["question"] for c in rows}) == 190
    jobs = {"main": [], "blind": []}
    for c in rows:
        k, g = c["id"], c["evidence"]
        assert c["question"] not in old and (g == "-") == k.startswith("Z")
        if g == "-":
            group = src[c["requirements"].split()[0]]["split"]
        else:
            groups = set()
            for label in g.replace("/", " ").split():
                doc, pos = label.split(".")
                assert 0 < int(pos) <= src[doc]["chunks"]
                groups.add(src[doc]["split"])
            group, = groups
        jobs[group].append((k, c["question"]))
    assert list(map(len, jobs.values())) == [130, 60]
    return jobs


def measure(group, jobs, docs, tags, report):
    with isolated_app() as app:
        client = app.test_client()
        user = client.post("/api/auth/register", json=dict(
            username=secrets.token_hex(10), password=secrets.token_hex(20))).json["data"]
        headers = {"Authorization": "Bearer " + user["access_token"]}
        uid = user["user"]["id"]
        digest = tags[ollama.MODEL]
        titles, keys = {}, {}
        with app.app_context():
            report[group] = dict(start=now(), pg=db.session.execute(
                db.text("show server_version")).scalar(), vector=db.session.execute(
                db.text("select extversion from pg_extension where extname='vector'")).scalar())
            assert report[group]["pg"].startswith("18.") and report[group]["vector"]
            assert embedding_jobs.coverage(uid, digest) == (0, 0)
        imports = []
        for s in docs:
            k = s["key"]
            body, parts = load(s)
            t = ms()
            res = client.post("/api/documents", headers=headers, json=dict(title=s["title"], body=body))
            assert res.status_code == 201, (k, res.status_code)
            n = res.json["data"]["id"]
            titles[n] = k
            detail = client.get(f"/api/documents/{n}", headers=headers).json["data"]
            assert detail["body"] == body and detail["title"] == s["title"]
            for i, (chunk, text) in enumerate(zip(detail["chunks"], parts, strict=True), 1):
                assert chunk["position"] == i and chunk["content"] == text
                keys[chunk["id"]] = (n, f"{k}.{i}", text)
            imports.append(dict(key=k, http=res.status_code, chars=len(body), chunks=len(parts),
                                save_read_ms=round(ms()-t, 2)))
        t = ms()
        with app.app_context():
            progress = embedding_jobs.fill_missing(uid, digest)
            ready, total = embedding_jobs.coverage(uid, digest)
            assert total == len(keys)
        report[group].update(imports=imports, embed_ms=round(ms()-t, 2), ready=ready,
                             total=total, **vars(progress))
        print(group, ready, total, flush=True)
        save(TEMP/"run.json", report)
        ollama.embed(["预热"], digest)
        ollama.chat([dict(role="user", content="回答好")],
                    dict(type="object", properties={"ok": {"type": "boolean"}}))
        search, context = semantic.search, generation.context

        def labels(items):
            for r in items:
                doc, label, text = keys[r["chunk_id"]]
                assert doc == r["document_id"] and text == r["content"]
                yield label

        def record(*args, **kwargs):
            trace["scope"] = [titles[n] for n in kwargs["scope"].ids]
            result = search(*args, **kwargs)
            trace["retrieved"] = list(labels(result["items"]))
            return result

        def observe(*args, **kwargs):
            result = context(*args, **kwargs)
            for label in labels(result[0]):
                if label not in trace["selected"]:
                    trace["selected"].append(label)
            return result

        token = ""
        with (patch.object(semantic, "search", record), patch.object(generation, "context", observe),
              (TEMP / (group+".jsonl")).open("x", encoding="utf8") as f):
            for i, (key, q) in enumerate(jobs, 1):
                data = dict(query=q)
                turn = (int(key[1:])-1) % 5 + 1 if key.startswith("R") else 0
                if turn:
                    if turn == 1:
                        token = ""
                    data["context"] = token
                trace = dict(scope=[], retrieved=[], selected=[])
                start = ms()
                r = client.post("/api/qa", headers=headers, json=data)
                elapsed = round(ms()-start, 3)
                obj = r.get_json(silent=True) or {}
                d = obj.get("data") or {}
                if turn:
                    if d.get("context"):
                        token = d["context"]
                    elif d.get("status") == "sources_changed":
                        token = ""
                row = dict(id=key, split=group, turn=turn, sent=int(bool(data.get("context"))),
                           issued=int(bool(d.get("context"))), http=r.status_code,
                           status=d.get("status","error"), mode=d.get("answer_mode"),
                           answer=d.get("answer") or "", resolved=d.get("resolved_query") or "",
                           refs=list(labels(d.get("citations", []))), message=obj.get("message"),
                           ms=elapsed, **(d.get("timing_ms") or {}), **trace)
                f.write(json.dumps(row, ensure_ascii=False)+"\n")
                f.flush()
                if i % 10 == 0:
                    print(group, i, now(), flush=True)
        report[group]["end"] = now()


if __name__ == "__main__":
    jobs = schedule()
    for s in sources:
        load(s)
    if sys.argv[1:] == ["seal"]:
        assert not seal.exists()
        save(seal, dict(frozen=now(), inputs=inputs()))
        print(now(), inputs()["files"])
    elif sys.argv[1:] == ["run"]:
        assert not (TEMP/"run.json").exists()
        assert inputs() == read(seal)["inputs"]
        report = dict(start=now(), run=RUN, seal=sha(seal.read_bytes()))
        with models() as tags:
            assert tags == history["models"]
            report["models"] = tags
            for group, batch in jobs.items():
                assert inputs() == read(seal)["inputs"]
                measure(group, batch, [s for s in sources if s["split"] == group], tags, report)
        report.update(end=now(), verified=inputs() == read(seal)["inputs"])
        save(TEMP/"run.json", report)
    else:
        raise SystemExit("run.py seal | run")
