"""限主测完成、盲测预热中断且尚未发送第一题时使用。"""
import run as r

assert not (r.TEMP / "blind.jsonl").exists()
report = r.read(r.TEMP / "run.json")
assert report["seal"] == r.sha(r.seal.read_bytes())
assert r.inputs() == r.read(r.seal)["inputs"]
batch = r.schedule()
main = (r.TEMP / "main.jsonl").read_text(encoding="utf8").splitlines()
assert [r.json.loads(x)["id"] for x in main] == [k for k, _ in batch["main"]]
report.setdefault("warmup_interrupts", []).append(dict(
    error="GenerationError during ollama.chat warmup", requests=0, **report.pop("blind")))
with r.models() as tags:
    assert tags == report["models"]
    r.measure("blind", batch["blind"], [s for s in r.sources if s["split"] == "blind"], tags, report)
report.update(end=r.now(), verified=r.inputs() == r.read(r.seal)["inputs"])
r.save(r.TEMP/"run.json", report)
