"""仅在已核验的引用内排除重复说明。保留出处、编号顺序、限制和跨段依据。"""
import re

from . import generation, intent, reading
from .report_scope import ScopeMismatch


_CHOOSE = (
    "从同一文档中选出能独立答全问题的最少段落编号。若有现成回答，必须能直接证明它的全部事实。"
    "按每一小问匹配主体、条件、例外、数值和单位。优先定义和直接说明，"
    "不要把仅列出名称的语法、重复释义、背景、不同用途、无关示例算作必要依据。"
    "问例子优先保留例子本身。若有矛盾或不确定则返回空数组。")
_CHECK = (
    "只看拟保留的原文能否独立、无歧义地答全问题并证明给出的回答？"
    "逐项核实所有对象、限制、单位、例外和顺序。不能借用问题或待删段来补缺。"
    "如果待删段改变结论、提供必需前提或缺任何一项，判否。")


def _chinese(topic, refs):
    """相同数据的纯数字行不重复引。调查定义与方法、通用原则与日程分开核对。"""
    prose = [r for r in refs if "|" not in r["content"]]
    if len(prose) == 1 and not re.search(r"表\d|表头|列名|原表", topic):
        body = prose[0]["content"]
        for r in refs:
            if r is prose[0]:
                continue
            name, *cells = r["content"].split("|")
            name = re.sub(r"^[（(][一二三四五六七八九十]+[）)]", "", re.sub(r"\s", "", name))
            if any(re.search(r"[^\d.()（）%\s+-]", cell) for cell in cells):
                return refs
            if not name or name not in body or name not in topic and not any(c.strip() for c in cells):
                return refs
            if (not set(re.findall(r"\d+(?:\.\d+)?", " ".join(cells))) <=
                    set(re.findall(r"\d+(?:\.\d+)?", body))):
                return refs
        return prose
    if re.search(r"对象(?:是|有|包括|都)", topic) and "方法" not in topic:
        choices = [r for r in refs if re.search(r"对象(?:是|为|包括|有)", r["content"])]
        if len(choices) == 1 and all("对象" not in r["content"] and "调查" in r["content"]
                                     for r in refs if r not in choices):
            return choices
    if "原则" in topic and not re.search(r"哪天|几月|日期|哪几天", topic):
        rules = [r for r in refs if "原则" in r["content"] and re.search("若|如遇|逢|遇到", r["content"])]
        if len(rules) == 1 and all(r in rules or re.search(r"\d+月\d+日", r["content"]) for r in refs):
            return rules
    return refs


def _definition(question, refs):
    """有正文释义时优先它，语法本身、示例与实参说明分开。所有提议仍须复核。"""
    if re.search(r"语法|写法|参数列表|有哪些选项|用法格式", question):
        return refs
    if "示例" in question:
        numbers = re.findall(r"\d+", question)
        menu = [r for r in refs if numbers and all(
            re.search(r"(?<!\d)" + n + r":\s+\w", r["content"]) for n in numbers)]
        if len(menu) == 1:
            return menu
        return refs
    settings = set(re.findall(r"\b[a-zA-Z]+\.[a-zA-Z]+\b", question, re.ASCII))
    if len(settings) > 1:
        invariant = [r for r in refs if re.search(r"\balways\b", r["content"], re.I)]
        if all(any(t in r["content"] for r in invariant) for t in settings):
            return invariant
    direct = []
    for r in refs:
        s = r["content"]
        if (s.count("[") >= 3 and "\n" in s and ". " not in s
                or re.fullmatch(r"[A-Z_]+ \[.+\]", s)):
            continue
        direct.append(r)
    if not direct:
        return refs
    flags = set(re.findall(r"(?<![\w-])--?[a-zA-Z][\w-]*", question, re.ASCII))
    if len(flags) == 1 and not re.search(r"不写|未给|不同|分别|不指定|单独|未用|限制|例外", question):
        flag = flags.pop()
        definitions = [r for r in direct if re.match(re.escape(flag) + r"\s+\w", r["content"])]
        if len(definitions) == 1 and len(definitions[0]["content"]) >= 45:
            return definitions
    if "默认" in question:
        defaults = [r for r in direct if re.match(r"[A-Z_]{2,}\s", r["content"])
                    and re.search(r"\bdefaults?\b", r["content"], re.I)]
        if defaults and all(r in defaults or r["content"].startswith("By default,") for r in direct):
            return defaults
    return direct


def _review(question, refs, answer):
    data = {"问题": question, "原文": [[i, r["content"]] for i, r in enumerate(refs, 1)]}
    if answer:
        data["回答"] = answer
    choice = intent._infer(_CHOOSE, [], data, {"编号": {"type": "array", "items": {
        "type": "integer", "minimum": 1, "maximum": len(refs)}}})
    ids = choice and choice.get("编号")
    if (not isinstance(ids, list) or not 0 < len(ids) < len(refs)
            or not all(type(i) is int and 1 <= i <= len(refs) for i in ids) or len(set(ids)) != len(ids)):
        return refs
    return [r for i, r in enumerate(refs, 1) if i in ids]


def _reduce(question, refs, answer):
    if not 2 <= len(refs) <= 5 or sum(len(r["content"].encode()) for r in refs) > 4600:
        return refs
    if re.search(r"这个|这种|这么|上述|此前|刚才|那项", question):
        return refs
    if reading.english(refs):
        # 代码片段和紧邻的执行前提共同构成安全说明。
        if any(re.search(r";\s*$", r["content"]) for r in refs):
            return refs
        kept = _definition(question, refs)
        if "示例" not in question and (len(kept) == len(refs) or len(refs) >= 5):
            kept = _review(question, refs, answer)
    else:
        kept = _chinese(question, refs)
    if len(kept) == len(refs):
        return refs
    removed = [r["content"] for r in refs if r not in kept]
    body = "\n".join(r["content"] for r in kept)
    if re.search(r"不写|未给|未用|不指定", question) and re.search(r"只写|单独|只给", question):
        return refs
    if any(re.search(r"但|除非|例外|更正|不得|须另|\b(?:unless|except|however|must not)\b", s, re.I)
           or (re.search(r"\botherwise\b", s, re.I) and "|" not in s)
           for s in removed):
        return refs
    # 原文中的专名、开关或配置项被问题或答案点名时，不得丢失唯一的出处。
    flags = re.compile(r"(?<![\w-])--?[a-zA-Z][\w-]*", re.ASCII)
    needed = set(flags.findall(question + " " + answer)) & set(flags.findall("\n".join(removed)))
    if not needed <= set(flags.findall(body)):
        return refs
    tokens = set(re.findall(r"[a-z][\w.]+", question + " " + answer, re.I | re.ASCII))
    source = (body + " " + kept[0]["document_title"]).lower()
    if any(t.lower() in s.lower() and t.lower() not in source for s in removed for t in tokens):
        return refs
    if not generation._numbers(answer) <= generation._numbers(source):
        return refs
    data = {"问题": question, "保留": [r["content"] for r in kept], "待删": removed}
    if answer:
        data["回答"] = answer
    audit = intent._infer(_CHECK, [], data, {"独立充分": {"type": "boolean"}})
    if not audit or audit.get("独立充分") is not True:
        return refs
    try:
        generation.checked_answer(question, answer, kept, rechecked=not answer)
    except (ScopeMismatch, generation.UnsupportedAnswer):
        return refs
    return kept


def simplify(query, questions, scope, answer, mode, refs):
    if len(refs) < 2 or re.search(r"全文|原文|逐字|详细|所有依据|逐条|对照原句", query):
        return answer, refs
    excerpt = mode == "excerpt"
    if excerpt and answer != "\n".join(f"《{r['document_title']}》{r['content']}" for r in refs):
        return answer, refs
    groups = {}
    for row in refs:
        groups.setdefault(row["document_id"], []).append(row)
    topics = dict(zip(scope.ids, questions))
    if len(groups) > 1 and (not topics or not excerpt):
        # 未拆分的多文档回答，只有逐项明确标注了唯一标题才能分组核对。
        pieces = re.split("[；;\\n]", answer)
        if (excerpt or len(pieces) != len(groups) or len(groups) != len(scope.ids)
                or any(not s.startswith(g[0]["document_title"]) for s, g in zip(pieces, groups.values()))):
            return answer, refs
    else:
        pieces = [answer] * len(groups)
    kept = []
    for (key, group), piece in zip(groups.items(), pieces, strict=True):
        kept.extend(_reduce(topics.get(key, query), group, "" if excerpt else piece))
    if len(kept) == len(refs):
        return answer, refs
    kept = [r for r in refs if r in kept]
    if excerpt:
        answer = "\n".join(f"《{r['document_title']}》{r['content']}" for r in kept)
    return answer, kept
