"""仅为已核验的英文摘录提供中文读法。模型无权选择资料、编号或修改原文。"""
import re

from . import intent, reading


_DRAFT = (
    "将英文资料中直接回答问题的内容写成一两句自然简短的中文。只答所问，不复述标题、题目或背景。"
    "每一小问都要答。明确谁能做什么，复合资格逐项用“且”连接。区分必要动作与附带条件，"
    "涉及操作时按先后顺序写明每个动作及其对象，条件性动作单独用“若…则…”说明。"
    "保留否定、限制方向、专名及标识符的原拼写。只写所问的值和单位，用阿拉伯数字，"
    "实际值不能用默认值或其他指标代替。回答必须是有主语和谓语的完整中文句子，不能只写数值或名称。无把握返回空串。")
# 审核独立读取所有原段，不接受生成步骤自报置信度或自行选取的证据。
_AUDIT = (
    "逐项对照英文原文审核中文回答，问题里的猜测不是证据。只有每句话都有原文直接支持，"
    "主客体、比较对象、限定范围、实际和默认值、单位、否定与操作顺序全部正确，才算忠实。"
    "只有答全每一问，且没有遗漏任一资格、并列前提、例外或改变答案的跨段条件，才算完整。"
    "只核对问题所问的事实。无关背景、其他指标和未问的细节可省略，术语允许意译。"
    "任何不确定都判否。")
_LITERAL = re.compile(r"原文|原句|照抄|逐字|全文|照录|英文(?:回答|作答|回复)|用英文|不要翻译")
_KEEP = re.compile(r"详细|详述|展开|逐条|完整|所有|命令|代码|脚本|文件名|路径|语法|参数列表|"
                   r"对比|比较|相差|哪个更|谁更|谁先|高于|低于|区别|差异|换算|计算过程|为什么|原因")
# 无法稳妥转述的例外、改版说明、成段代码和表格直接保留。
_COMPLEX = re.compile(r"\b(?:unless|except|however|may only|only when|irrelevant|ignored|has no effect|superseded|instead|provided that|only if|otherwise)\b|"
                      r"\x60{3}|[|{}]|(?:^|\s)--?\w+\b", re.I)
_WORD = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*")
_UNITS = {"分钟": "minute", "小时": "hour", "秒": "second", "页": "page", "天": "day", "个词": "word"}
_AMOUNT = re.compile(r"(\d+(?:\.\d+)?)\s*(" + "|".join(_UNITS) + ")")
_LIMITS = (
    (r"上限|最多|至多|最长|不(?:得|能)?超过|最大", r"最多|至多|最长|上限|不(?:得|能)?超过|以内"),
    (r"下限|最少|至少|最短|不(?:得|能)?少于|最低", r"最少|至少|最短|下限|不(?:得|能)?少于|不低于"),
)


def literal(query, rows):
    return bool(_LITERAL.search(re.sub(r"《[^》]+》", "", query))) and any(reading.english([r]) for r in rows)


def _quantity_ok(question, body, answer):
    """只允许原文中唯一的所问量，不从示例、阈值或无单位的默认值借数字。"""
    amounts = _AMOUNT.findall(answer)
    if not amounts:
        return not re.search(r"\d", answer) and not re.search(r"多少|几[分钟小时天页个]|多久|上限|下限", question)
    if len(amounts) != 1 or re.search(r"\d|负|[-+~%−]|默认|约|大概|左右", _AMOUNT.sub("", answer)):
        return False
    value, unit = amounts[0]
    if not {u for u in _UNITS if u in question} <= {unit}:
        return False
    pattern = r"(?<![\w.,+~-])(\d+(?:\.\d+)?)\s*" + _UNITS[unit] + r"s?\b"
    numbers = "zero one two three four five six seven eight nine ten eleven twelve".split()
    for i, word in enumerate(numbers):
        body = re.sub(r"\b" + word + r"(?=\s+" + _UNITS[unit] + r"s?\b)", str(i), body, flags=re.I)
    if set(re.findall(pattern, body, re.I)) != {value}:
        return False
    if "默认" in question or re.search(r"\bdefault\w*\b[^,.;]{0,40}" + pattern, body, re.I):
        return False
    # 区间、严格不等式及近似值不能当作精确值，不能把开区间写成闭区间。
    if re.search(r"(?:\b(?:under|over|about|approximately|between|less than|longer than|shorter than)"
                 r"|[<>~−]|\d\s*(?:to|[-–—]))\s*" + pattern, body, re.I):
        return False
    for i, (cue, wording) in enumerate(_LIMITS):
        if re.search(cue, question):
            if not re.search(wording, answer) or re.search(_LIMITS[1-i][1], answer):
                return False
            if not reading.english_bounds(question, [{"content": body}]):
                return False
    return True


def _faithful(question, rows, text):
    body = " ".join(" ".join(r["content"].split()) for r in rows)
    if (not isinstance(text, str) or not 3 <= len(text) <= 150 or not text.isprintable()
            or not re.search(r"[\u3400-\u9fff]", text) or re.search(r"[\[\]【】《》<>]|未说明|无法确定", text)
            or not set(_WORD.findall(text)) <= set(_WORD.findall(body))
            or not _quantity_ok(question, body, text)):
        return False
    if re.search(r"显式|明确(?:设置|指定|传入)", text) and not re.search(r"\bexplicit(?:ly)?\b", body, re.I):
        return False
    if re.search(r"\bif\b[^,.;]*\band\b[^,.;]*,", body, re.I) and "且" not in re.split("[，,。]", text)[0]:
        return False
    # 区分祈使句中的禁令与叙述中的条件从句。
    forbidden = r"\b(?:must not|cannot|never|prohibited|may not|should not)\b|(?:^|[.!?;,:]\s+)(?:please )?do not\b"
    if re.search(forbidden, body, re.I) and not re.search("不|禁止|严禁", text):
        return False
    if len(rows) > 1 and re.search(r"\b(?:before|after|until)\b", body, re.I):
        if not re.search("先|之前|之后|前|后", text) or not re.search("若|如果|当|如为", text):
            return False
        # 多段操作说明中的方法名不能被翻译、替换或合并。
        symbols = set(re.findall(r"\b[a-z]+[A-Z]\w*\b", re.sub(r"<[^>]+>\w+</[^>]+>", "", body), re.ASCII))
        if not symbols <= set(_WORD.findall(text)):
            return False
    return True


def _quantity_candidate(question, rows):
    """单一实际值或含端点的数量限制可以直接组织成候选句，仍要审核对象与适用条件。"""
    if len(rows) != 1:
        return None
    if not reading.english_bounds(question, rows):
        if not re.search(r"多少|几", question) or re.search(r"和|及|、|还|分别|上限|下限|默认|至少|最多|最少|不|若|如果", question):
            return None
        for unit, word in _UNITS.items():
            if re.search(r"(?:几|多少)" + unit, question):
                values = set(re.findall(r"(?<![\w.,+~-])(\d+(?:\.\d+)?)\s*" + word + r"s?\b",
                                        rows[0]["content"], re.I))
                if len(values) == 1:
                    return f"{values.pop()} {unit}。"
        return None
    body = " ".join(rows[0]["content"].lower().split())
    if re.search(r"\b(?:if|when|only|unless|except|under|over|less than|longer than|shorter than)\b", body):
        return None
    for unit, word in _UNITS.items():
        if unit in question:
            for pattern, phrase in (
                (r"not (?:to )?exceed|at most|up to|maximum(?: of)?|no more than", "不超过"),
                (r"at least|minimum(?: of)?|no fewer than", "至少"),
            ):
                match = re.search(r"\b(?:" + pattern + r")\s+(\d+(?:\.\d+)?)\s*" + word + r"s?\b", body)
                if match:
                    return f"{phrase} {match[1]} {unit}。"


def _translate(question, rows, titles=()):
    question = re.sub("各(?=是什么)", "", question)
    # 只调整阅读顺序，API 返回顺序及引用身份始终由服务器保留。
    data = {"问题": question, "原文": [r["content"] for r in sorted(rows, key=lambda r: r["position"])]}
    if (sum(len(s.encode()) for s in data["原文"]) + len(question.encode()) > 2400
            or any(_COMPLEX.search(s) for s in data["原文"])):
        return None
    limit = _quantity_candidate(question, rows)
    prompt = _DRAFT
    if len(rows) > 1:
        prompt += ("把多段中互补的规定合起来，保留操作的英文方法名。用“先…；若…则…”的句式，不复述问题的假设。"
                   "一个动作只用一个动词，对原文没有明说的实现细节不要猜测。")
    else:
        prompt += "只写直接结论，禁止扩展讲解原理。"
        if "是什么" in question:
            prompt += "直接写出所问名称或类型，控制在25字以内，不解释。"
    draft = {"回答": limit} if limit else intent._infer(prompt, [], data, {"回答": {"type": "string"}})
    if not draft or not isinstance(draft["回答"], str):
        return None
    draft["回答"] = draft["回答"].replace("，且若", "；若")
    if not _faithful(question, rows, draft["回答"]):
        return None
    checks = {"忠实": {"type": "boolean"}, "完整": {"type": "boolean"}}
    check_data = {**data, **draft}
    if titles:
        check_data["原文"] = [[t, rows[0]["content"]] for t in titles]
        check_data["回答"] = "\n".join(f"《{t}》{draft['回答']}" for t in titles)
    if len(rows) > 1:
        checks["每个动作的对象、顺序和触发条件都正确"] = {"type": "boolean"}
    audit = intent._infer(_AUDIT, [], check_data, checks)
    if audit and all(audit.get(k) is True for k in checks):
        return draft["回答"]


_TECH = re.compile(r"(?<!\w)--?(?:[a-z]\w*|<\w+>)|[a-z]+\.[a-z]+|\b[A-Z_]{3,}\b|\b\w+_\w+\b", re.ASCII)
_CODE = re.compile(r"(?:^|\n)\s*(?:[$>]\s|\x60{3})|;\s*$|\n\s*[-=]{4}|[|{}]")
_NUMBER = re.compile(r"(?<![a-zA-Z0-9_])[-+]?\d+(?:\.\d+)?")
_FLAG = re.compile(r"(?<![\w-])--?[a-zA-Z][\w-]*", re.ASCII)


def _label_value(question, body, text):
    """给孤立的标识符或数值补上所问属性。默认值和区间端点不能互换。"""
    if not re.fullmatch(r"[-+]?\d+|[a-zA-Z][\w.-]*", text, re.ASCII):
        return text
    if re.search(r"默认|缺省", question):
        match = re.search(r"\bdefaults? (?:is|to) ([-+]?\w+(?:-\w+)*)", body, re.I)
        if match and match[1] == text:
            value = {"double-quote": "双引号", "single-quote": "单引号", "comma": "逗号",
                     "tab": "制表符"}.get(text, text)
            return f"默认值为 {value}。"
    if re.fullmatch(r"\w+_\w+", text) and text in body:
        for term, name in (("目录", "catalog"), ("视图", "view"), ("表", "table")):
            if term in question and re.search(re.escape(text) + r" (?:system )?" + name + r"\b", body):
                return f"对应的{term}是 {text}。"
    if re.fullmatch(r"[-+]?\d+", text) and re.search(r"哪一级|哪个等级|哪档", question):
        if re.search(r"(?<![\d+-])" + re.escape(text) + r" \([-\w ]+\)", body):
            return f"对应的级别为 {text}。"
    return text


def _format_default(question, rows):
    """解析完整、并列的格式默认值，不能把同段其它格式的取值套到目标上。"""
    if len(rows) != 1 or not re.search(r"(?:默认|缺省)分隔符(?:各|分别)?(?:是|为)?(?:什么|哪个|哪种)[?？]?$", question):
        return None
    if re.search("以及|是否|条件|可以|能否|为什么|怎么", question):
        return None
    body = rows[0]["content"]
    values = {"comma": "逗号", "tab character": "制表符", "space": "空格", "semicolon": "分号"}
    statements = re.findall(r"\bthe default is ([^.]+)\.", body, re.I)
    if len(statements) != 1 or re.search(r"\b(?:except|unless|override|instead)\b", body, re.I):
        return None
    pairs = {}
    for clause in statements[0].split(", "):
        m = re.fullmatch(r"a ([a-z ]+) in ([a-z0-9]+) format", clause, re.I)
        if not m or m[1].lower() not in values or m[2].lower() in pairs:
            return None
        pairs[m[2].lower()] = values[m[1].lower()]
    names = [n for n in pairs if re.search(r"\b" + n + r"\b", question, re.I | re.ASCII)]
    if len(names) == 1 and len(pairs) > 1:
        return f"默认分隔符是{pairs[names[0]]}。"


def _technical(question, rows):
    """仅补译技术手册中的说明文字。选项、符号、带符号数值必须能在原文中逐字回查。"""
    ordered = sorted(rows, key=lambda r: r["position"])
    body = "\n".join(r["content"] for r in ordered)
    if (not _TECH.search(body) or len(body.encode()) > 2600 or _CODE.search(body)
            or re.search(r"\b(?:must be|must remain)\s+(?:shorter|longer) than\s+\d+", body, re.I)
            or re.search(r"示例|原文|换算|命令行|逐字|脚本|代码|推导|这个|这种|这么|上述|此前", question)
            or re.search(r"\b(?:except|unless|otherwise|superseded)\b", body, re.I)
            and not re.search(r"默认|缺省", question)):
        return None
    question = re.sub(r"《[^》]+》", "", question).strip("的，, ")
    data = {"原文": [r["content"] for r in ordered], "学生提问": question}
    prompt = (
        "只按英文原文回答学生提问。直接写中文结论，每一问用一句话，不要翻译整段。"
        "保留英文选项拼写、大小写、数字前导零、负号和单位。按问题区分省略选项、默认值和显式设置。"
        "若某开关无关，不能由此推断动作不执行。区分可选与必须，保留适用条件、顺序、否定和例外。"
        "不要重复产品名和版本，不补充例子或推测，无法答全返回空串。")
    draft = intent._infer(prompt, [], data, {"简短回答": {"type": "string"}})
    text = draft and draft.get("简短回答")
    if isinstance(text, str):
        title = rows[0].get("document_title", "")
        text = text.strip()
        if title and text.startswith(title + " "):
            text = text[len(title):].lstrip()
        text = _label_value(question, body, text)
    if (not isinstance(text, str) or not 4 <= len(text) <= 180 or not text.isprintable()
            or not re.search(r"[\u3400-\u9fff]", text)
            or re.search(r"[\[\]【】《》<>]|未说明|无法确定|资料不足|显式|必须明确|负[一二三四五六七八九\d]", text)
            or not set(_WORD.findall(text)) <= set(_WORD.findall(body))
            or not set(_NUMBER.findall(text)) <= set(_NUMBER.findall(body))
            or not set(_FLAG.findall(text)) <= set(_FLAG.findall(body))):
        return None
    if re.search(r"\b(?:never|must not|cannot|prohibited)\b", body, re.I) and not re.search("不|禁止|不得", text):
        return None
    if any(u in text and not re.search(r"\b" + word + r"s?\b", body, re.I) for u, word in _UNITS.items()):
        return None
    if re.search(r"\birrelevant\b", body, re.I) and not re.search(r"无关|不起作用|不影响|没有影响", text):
        return None
    if re.search(r"\bfirst match\b", body, re.I) and not re.search(r"首次|首个|第一次|第一个", text):
        return None
    for cue, wording in ((r"less than|shorter than|under", r"少于|小于|低于|不足"),
                         (r"more than|longer than|over", r"大于|高于|超过|多于")):
        for value in re.findall(r"\b(?:" + cue + r")\s+(\d+(?:\.\d+)?)", body, re.I):
            if value in text and not re.search(r"(?<!不)(?:" + wording + r")\s*" + re.escape(value), text):
                return None
    checks = {k: {"type": "boolean"} for k in ("逐项答全", "适用条件和否定正确", "术语数值与操作顺序正确")}
    audit = intent._infer(_AUDIT + "严格区别无影响与不执行、必需条件与推荐做法，不接受额外推断。",
                          [], {**data, "简短回答": text}, checks)
    if audit and all(audit.get(k) is True for k in checks):
        return text


def present(query, original, questions, scope, answer, mode, citations, preferences, plan):
    """只能替换正文；跨资料按已绑定的小问分组，任一项无法验证则整题沿用旧版。"""
    fallback = answer, mode
    if (mode != "excerpt" or not re.search(r"[\u3400-\u9fff]", re.sub(r"《[^》]+》", "", original))
            or literal(original, citations) or _KEEP.search(original)
            or preferences.get("answer_detail", plan.get("detail")) == "expanded"
            or preferences.get("answer_order", plan.get("order")) == "tasks_first"):
        return fallback
    groups = {}
    for i, row in enumerate(citations, 1):
        groups.setdefault(row["document_id"], []).append((i, row))
    topics = dict(zip(scope.ids, questions)) if questions else {}
    if len(groups) > 1 and not topics:
        # 共享谓语时，只接受每份资料都逐字给出同一依据的情形。
        if len(groups) != len(citations) or len({r["content"] for r in citations}) != 1:
            return fallback
    if len(groups) > 3:
        return fallback
    lines, translated = [], {}
    for key, group in groups.items():
        rows = [r for _, r in group]
        if not all(reading.english([r]) and not re.search(r"[\u3400-\u9fff]", r["content"]) for r in rows):
            if any(reading.english([r]) or r["content"] not in answer for r in rows):
                return fallback
            lines.extend(f"[{i}] 《{r['document_title']}》{r['content']}" for i, r in group)
            continue
        question = topics.get(key, scope.topic if scope.ids else query)
        titles = [r["document_title"] for r in citations] if len(groups) > 1 and not topics else ()
        cache_key = (question, tuple(r["content"] for r in rows))
        if cache_key not in translated:
            translated[cache_key] = _format_default(question, rows) or _translate(question, rows, titles)
            if not translated[cache_key] and not titles:
                translated[cache_key] = _technical(question if key in topics else query, rows)
        text = translated[cache_key]
        if not text:
            return fallback
        if len(groups) > 1:
            numbers = "".join(f"[{i}]" for i, _ in group)
            text = f"{numbers} 《{rows[0]['document_title']}》{text}"
        lines.append(text)
    result = "\n".join(lines)
    return (result, "generated") if translated and len(result) < len(answer) else fallback
