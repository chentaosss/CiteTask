"""独立展示层探针。用新写的合成例子跑真实模型，和 95 道端到端题分开统计。"""
import os
import sys
from pathlib import Path

if not os.environ.get("CITETASK_STUDY_RUN"):
    raise SystemExit("需要独立试验名")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "retrieval-study"))
from common import models, out, write_csv
from app import document_scope, english_brief

examples = [
    ("通讯简报最多几页？", ["The community bulletin is limited to at most 8 pages. Send the final draft to the editor."]),
    ("工坊至少需要多少小时？", ["Plan for at least 3 hours for the workshop. Bring a notebook and safety goggles."]),
    ("谁可以领取钥匙？", ["If the tenant has paid the deposit and has signed the lease, the tenant can collect the key."]),
    ("试印时实际印了多少页？", ["The trial run printed 7 pages. The default print job is set to 20 pages."]),
    ("谁可以带访客？", ["Members may bring visitors except during the annual inventory, when all visits are suspended."]),
    ("怎么启动设备？", ["Lock the cover before you start the motor.", "If the warning light is on, do not start the motor."]),
    ("请逐字给出导出命令。", ["To export the archive, run atlas pack --archive out.tar from the working directory."]),
    ("临时证可以转借吗？", ["You must not lend your temporary badge to another person, even for a short period."]),
]


def run():
    output = []
    with models():
        for question, bodies in examples:
            scope = document_scope.Scope((1,), question, ("说明",))
            refs = [dict(document_id=1, document_title="说明", position=i, chunk_id=i, content=text)
                    for i, text in enumerate(bodies, 1)]
            original = "\n".join("《说明》" + s for s in bodies)
            result, mode = english_brief.present(question, question, (), scope, original, "excerpt", refs, {}, {})
            assert [r["content"] for r in refs] == bodies
            assert (result == original and mode == "excerpt") or (len(result) < len(original) and mode == "generated")
            output.append(dict(question=question, source=" / ".join(bodies), mode=mode,
                               result=result if mode == "generated" else "保留原文"))
            print(question, output[-1]["result"], flush=True)
    write_csv(out / "transfer.csv", output)


if __name__ == "__main__":
    run()
