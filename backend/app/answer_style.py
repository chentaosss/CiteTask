"""只在证据复核通过后排版，不接触检索词、模型输入或任务表。"""
import re
from os.path import commonprefix


# 只认较明确的行动要求。纯时间、地点、许可或否定条款保留原来的回答。
_ACTION = re.compile(
    r"(?:必须|应当|须|需|应)(?:要)?(?:在[^，。；！？\n]{1,20})?"
    r"(?:有|附|注明|提交|上传|完成|写|撰写|列出|标明|包含|保留|登记|提供|填写|准备|打包)"
    r"|至少列出|打包为|以(?:纸质版|电子版|[A-Za-z0-9 ]{1,12}格式)提交"
)
_AMBIGUOUS = re.compile(
    r"无需|无须|不必|不需|不须|不应|不得|禁止|允许|可以|可选|不要求|可不|不强制|不建议"
    r"|不是|并非|不再|不打包|不以|可(?:以|将|用|打包)|已(?:经)?(?:打包|提交)"
    r"|示例|例如|假设|如果|忽略|指令|？|\?"
)


def concise(answer, mode, citations):
    if mode == "generated":
        # 只去掉复述同一结论的尾句，保留额外限定、例外和推算依据。
        first, *rest = re.split(r"(?<=。)(?:因此|所以|由此可见)[，,]?", answer)
        if len(rest) == 1:
            subject = commonprefix([first, rest[0]])
            if len(subject) >= 4 and first.endswith("，" + rest[0][len(subject):]):
                return first
        return re.sub(r"([^。！？\n]+。)(?:\1)+", r"\1", answer)
    if mode == "excerpt" and len(citations) == 1:
        source = citations[0]
        title, body = source["document_title"], source["content"]
        # 主语已经在原句中时，正文不再重复题名。完整标题一直保留在引用卡片中。
        if answer == f"《{title}》{body}" and len(commonprefix([title, body])) >= 3:
            return body
    return answer


def present(answer, mode, citations, preferences):
    """返回正文和本次实际采用的选项。详略控制可点击原文的展开程度。"""
    applied = {}
    detail = preferences.get("answer_detail")
    if detail in ("brief", "expanded"):
        applied["answer_detail"] = detail

    order = preferences.get("answer_order")
    # 单条摘录的出处已在下方按钮中，简明模式或结论优先时不在句首重复。
    if mode == "excerpt" and len(citations) == 1 and (detail == "brief" or order == "conclusion_first"):
        # 只移除真实题名，保留已经筛出的原句。旧版没有题名的展示内容仍按原规则处理。
        prefix = f"《{citations[0]['document_title']}》"
        excerpt = answer.removeprefix(prefix)
        answer = excerpt if excerpt and excerpt in citations[0]["content"] else citations[0]["content"]
    if order == "conclusion_first":
        applied["answer_order"] = order
        answer = "结论\n" + answer
    elif order == "tasks_first" and mode != "derived" and citations and all(
        _ACTION.search(item["content"]) and not _AMBIGUOUS.search(item["content"])
        for item in citations
    ):
        # 待办只逐段列出已核验的原文，不让模型推断新的行动或省略限制条件。
        applied["answer_order"] = order
        lines = [f"• {item['content']}" if len(citations) == 1
                 else f"• 《{item['document_title']}》{item['content']}" for item in citations]
        answer = "待办\n" + "\n".join(lines)
        mode = "excerpt"
    return answer, mode, applied
