"""固定访问本机 Ollama。直接使用 HTTPConnection，不走代理或跟随重定向。"""
import json
import math
import re
from http.client import HTTPConnection, HTTPException

MODEL = "qwen3-embedding:0.6b"
CHAT_MODEL = "qwen3:4b-instruct-2507-q4_K_M"


class EmbeddingError(Exception):
    """错误消息只含运行信息，不含用户资料和服务端响应正文。"""


class InputRejected(EmbeddingError):
    """Ollama 拒绝了这批输入，可以逐段重试。"""


class GenerationError(Exception):
    """生成服务不可用或返回不完整的消息。"""


def _api(path, payload=None):
    failure = GenerationError if path == "chat" else EmbeddingError
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    connection = HTTPConnection("127.0.0.1", 11434, timeout=120 if body else 5)
    try:
        connection.request("POST" if body else "GET", "/api/" + path, body,
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status == 400 and path == "embed":
            raise InputRejected("模型拒绝输入，请检查片段长度")
        if response.status != 200:
            raise failure(f"Ollama 返回 HTTP {response.status}")
        result = json.load(response)
        if not isinstance(result, dict):
            raise failure("Ollama 响应结构异常")
        return result
    except (HTTPException, OSError, ValueError) as error:
        raise failure("本地 Ollama 无法访问、超时或响应无效") from error
    finally:
        connection.close()


def model_digest(path="tags"):
    models = _api(path).get("models")
    if isinstance(models, list):
        for entry in models:
            if isinstance(entry, dict) and entry.get("name") == MODEL:
                digest = entry.get("digest")
                if isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest):
                    return digest
    raise EmbeddingError(f"未能确认 {MODEL} 的模型摘要")


def embed(texts: list[str], digest: str) -> list[list[float]]:
    if not texts:
        return []
    result = _api("embed", {
        "model": MODEL, "input": texts, "truncate": False, "keep_alive": "5m",
    })
    vectors = result.get("embeddings")
    if result.get("model") != MODEL or model_digest("ps") != digest:
        raise EmbeddingError("运行模型与预期版本不符，请重新补算")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise EmbeddingError("向量数量与输入不符")
    for vector in vectors:
        if (not isinstance(vector, list) or len(vector) != 1024
                or not all(type(x) in (float, int) and -1.0001 <= x <= 1.0001 for x in vector)
                or not math.isclose(math.hypot(*vector), 1, abs_tol=1e-4)):
            raise EmbeddingError("向量维度、数值或归一化检查失败")
    return vectors


def chat(messages: list[dict], schema: dict, *, context=4096, predict=256) -> str:
    result = _api("chat", {
        "model": CHAT_MODEL, "messages": messages, "format": schema,
        "stream": False, "keep_alive": "5m",
        "options": {"temperature": 0, "seed": 74, "num_ctx": context, "num_predict": predict},
    })
    message = result.get("message")
    if (result.get("model") != CHAT_MODEL or result.get("done") is not True
            or result.get("done_reason") != "stop" or not isinstance(message, dict)
            or message.get("role") != "assistant" or not isinstance(message.get("content"), str)):
        raise GenerationError("生成模型不符、回答缺失或未正常结束")
    return message["content"]


def memory_chat(messages: list[dict], schema: dict) -> str:
    # 记忆最多 10 条，较长输入单独扩容，避免挤掉前面的系统提示。
    # 记忆提取的示例与系统提示约 1650 tokens，动态部分按 UTF-8 字节保守估算。
    size = len(messages[-1]["content"].encode()) + 2000
    if size > 15000:
        raise GenerationError("个性化输入过长")
    context = 4096 if size <= 3500 else 8192 if size <= 7500 else 16384
    return chat(messages, schema, context=context, predict=512)
