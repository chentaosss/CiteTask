"""复用第七轮入口和隔离环境，另存本轮代码摘要。"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "generalization-round7"))
import run as base
from corpus import sha, TEMP, ROOT, split_paragraphs


def snapshot():
    return {p.name: sha(p.read_bytes()) for p in (ROOT/"backend/app").glob("*.py")}


def measure(group, jobs, docs, tags, report):
    # 只重试导入后的模型预热。创建答卷后，任何失败按实记录。
    for attempt in range(3):
        try:
            return base.measure(group, jobs, docs, tags, report)
        except base.ollama.GenerationError:
            if (TEMP/(group+".jsonl")).exists() or attempt == 2:
                raise
            print(group, "warmup retry", attempt+1, flush=True)


if __name__ == "__main__":
    frozen = base.read(base.seal)["inputs"]
    for name, digest in frozen["files"].items():
        assert sha((base.HERE/name).read_bytes()) == digest
    for source in base.sources:
        base.load(source)
    h = HERE/"holdout.json"
    assert sha(h.read_bytes()) == "d9b2d1be36b6ce4e688898982f34db2c557f08e0befcdb66044ee487f4a59587"
    holdout = base.read(h)
    assert not (TEMP/"run.json").exists()
    report = dict(start=base.now(), code=snapshot(), holdout_sha256=sha(h.read_bytes()), run=base.RUN)
    with base.models() as tags:
        assert tags == frozen["models"]
        report["models"] = tags
        for group, jobs in base.schedule().items():
            assert snapshot() == report["code"]
            measure(group, jobs, [s for s in base.sources if s["split"] == group], tags, report)
        docs = [dict(key=k, title=t, body=b) for k,(t,b) in holdout["docs"].items()]
        base.load = lambda s: (s["body"], split_paragraphs(s["body"]))
        measure("holdout", [(k,q) for k,q,*_ in holdout["cases"]], docs, tags, report)
    report.update(end=base.now(), verified=snapshot() == report["code"])
    base.save(TEMP/"run.json", report)
    assert report["verified"]
