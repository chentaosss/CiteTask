"""使用公开示例句验证本地 Ollama。无需数据库或额外的 Python 包。"""
import json
import math
import statistics
import time
import urllib.request

MODEL = "qwen3-embedding:0.6b"
SAMPLE = "课程设计报告的摘要应控制在100～200字之间。"
CLIENT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api(path, payload=None):
    data = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/" + path, data=data,
        headers={"Content-Type": "application/json"},
    )
    with CLIENT.open(request, timeout=120) as response:
        return json.load(response)


def loaded_model():
    return next((m for m in api("ps")["models"] if m["name"] == MODEL), None)


def embed(texts):
    start = time.perf_counter()
    result = api("embed", {
        "model": MODEL, "input": texts, "truncate": False, "keep_alive": "5m",
    })
    elapsed = (time.perf_counter() - start) * 1000
    vectors = result["embeddings"]
    if len(vectors) != len(texts):
        raise ValueError("输出向量数量与输入文本数量不符")
    for vector in vectors:
        if len(vector) != 1024 or not all(map(math.isfinite, vector)):
            raise ValueError("向量维度或数值异常")
        if not math.isclose(math.hypot(*vector), 1.0, abs_tol=1e-4):
            raise ValueError("向量未归一化")
    return vectors, elapsed, result["load_duration"] / 1e6, result["total_duration"] / 1e6


def main():
    print("Ollama", api("version")["version"], MODEL)
    print("首次请求前模型已加载", bool(loaded_model()))
    vectors, elapsed, load, total = embed([SAMPLE])
    first = vectors[0]
    print(f"首次请求 {elapsed:.2f} ms，服务端总耗时 {total:.2f} ms，其中加载 {load:.2f} ms")
    print(f"维度 {len(first)}，向量长度 {math.hypot(*first):.6f}")
    print("前 8 维", [round(x, 6) for x in first[:8]])
    timings = []
    for _ in range(5):
        repeated, elapsed, _, _ = embed([SAMPLE])
        if math.dist(first, repeated[0]) > 0.001:
            raise ValueError("相同输入的输出向量不稳定")
        timings.append(elapsed)
    print(f"预热后 5 次请求耗时中位数 {statistics.median(timings):.2f} ms")
    batch, _, _, _ = embed([SAMPLE, "数据库实验要求提交查询截图。"])
    if math.dist(first, batch[0]) > 0.01 or math.dist(*batch) < 0.01:
        raise ValueError("批量返回的向量顺序或内容异常")
    model = loaded_model()
    if not model:
        raise RuntimeError("模型未出现在 Ollama 运行列表中")
    print("模型摘要", model["digest"])
    print(f"Ollama 报告的模型显存占用 {model['size_vram'] / 1024**2:.1f} MiB")
    print("本地向量接口验证通过")


if __name__ == "__main__":
    main()
