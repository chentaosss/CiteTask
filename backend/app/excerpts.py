"""对核验后的摘录做保守选句。只展示已引用的连续原文，不改写引用载荷。"""
import re

from . import generation, intent, reading
from .document_scope import compact, keywords
from .report_scope import ScopeMismatch

# 多条件、例外、更新和跨段依赖都可能改变局部句子的含义。
_KEEP = re.compile(
    r"完整|全文摘|逐字|原句|原文照|详细|逐条|列出所有|还有|以及|分别列|区别|差异|例外|注意事项|"
    r"如何计算|为什么|原因|步骤|流程|各阶段|不同阶段|变化|前后对比|优缺点"
)
_EXCEPTION = re.compile(
    r"分区域|分地区|分城乡|分组看|但|不过|例外|除非|另有|特殊情况|另行规定|不适用|补充规定|调整为|分别适用|"
    r"仅适用|限于|如遇|另计|例外|无需|不必|不包括|不计入|严禁|禁止|不得|尚需|须另|只限|"
    r"更正|修订|废止|作废|改为|延期|原定|[其这该]项规定|上述|前述|"
    r"\b(?:unless|except|however|irrelevant|ignored|has no effect|instead|superseded)\b", re.I
)
_ASK = re.compile(r"什么|多少|哪|多久|怎样|如何|怎么|几|是否|何时|能否|有何")
# 按所问属性和正文中的实际单位定位。匹配不到时不据此推断值。
_FIELDS = (
    (r"几页|多少页", r"\d+\s*(?:页|pages?\b)"),
    (r"端口", r"(?:端口|port)\D{0,10}\d{2,5}\b|:\d{2,5}\b"),
    (r"状态码", r"\b[1-5]\d\d\b"),
    (r"字数|题名长度|多少字|几个字", r"\d+\s*(?:个)?(?:汉)?字"),
    (r"几次|几回|多少次", r"[一二三四五六七八九十两\d]+\s*次"),
    (r"几条|多少条|最多保留", r"[一二三四五六七八九十两\d]+\s*条"),
    (r"几份|多少份", r"[一二三四五六七八九十两\d]+\s*份"),
    (r"几分钟|多少分钟|时长|多久", r"[一二三四五六七八九十两\d]+\s*(?:分钟|小时|周|日内|天|minutes?|hours?|days?)"),
    (r"占几分|值几分|占多少分", r"\d+\s*分"),
    (r"比例|百分比", r"\d+(?:\.\d+)?\s*%"),
    (r"导入格式|文件格式", r"\b(?:docx?|txt|pdf|xlsx?|csv|markdown|md|html?|json|png|jpe?g|zip|pptx?)\b"),
)


def _field(topic):
    return next((re.compile(pattern, re.I | re.ASCII) for cue, pattern in _FIELDS if re.search(cue, topic)), None)


def _units(body):
    # 不按逗号截取，避免丢掉同一句里的限定或例外。表格保留完整行。
    if "|" in body:
        lines = body.splitlines()
        if not all(row.strip().startswith("|") and row.strip().endswith("|") for row in lines):
            return []
        return [line for line in lines if not re.fullmatch(r"[|:\s-]+", line)]
    if re.search(r"~{3}|\x60{3}|[?？]", body):
        return []
    # 英文的标识符、小数与版本号内部不分句。
    return [s.strip() for s in re.split(r"(?<=[。！？])|(?<=[a-zA-Z)\x60]\.)\s+(?=[A-Z])", body) if s.strip()]


def _sentence(topic, body):
    field = _field(topic)
    if len(body) < 52 or _EXCEPTION.search(body) or re.search(r"怎么做|步骤|条件|是否|能否", topic):
        return body
    if not field and re.search(r"哪几|哪些", topic):
        return body
    units = _units(body)
    if len(units) < 2:
        return body
    terms = keywords(compact(topic))
    normalized = [compact(s) for s in units]
    hits = [{t for t in terms if t in s} for s in normalized]
    values = [i for i, s in enumerate(units) if field and field.search(s)]
    # 多个句子均有同类数值时不猜哪个是最终规则。
    if len(values) > 1:
        return body
    index = values[0] if values else max(range(len(units)), key=lambda i: len(hits[i]))
    chosen = units[index]
    others = [i for i in range(len(units)) if i != index]
    if not values:
        if field:
            return body
        if not hits[index] or any(hits[i] == hits[index] or hits[i] - hits[index] for i in others):
            # 双列表里的动作与对象可能分别在其他行出现，要求它们只在同一行共同出现一次。
            if ("|" not in body or len(hits[index]) < 2
                    or any(len(hits[i]) >= len(hits[index]) for i in others)):
                return body
    elif not hits[index] and (any(hits) or not re.search(r"[a-z]{3,}", chosen, re.I)):
        return body
    elif any(len(hits[i] - hits[index]) >= 2 and len(hits[i]) >= len(hits[index]) for i in others):
        if not ("状态码" in topic and "返回" in chosen):
            return body
    # 不割断先决条件、追加限制、依赖上文的指代或尚未结束的句子。
    if re.match(r"^(?:这|其|上述|该|此|另|因此|若|否则|同时|其中|if\b|it\b|they\b|these\b)", chosen, re.I):
        return body
    if "|" in body:
        if any(s.count("|") != 3 for s in units) or index == 0 or len(units[0]) > 45:
            return body
        # 只摘键值行，跨列比较和有单位的列头需要连同表头展示。
        if re.search(r"\d|[（(%％]|单位", units[0]) or not re.search(r"参数|字段|操作|选项|属性|名称", units[0]):
            return body
        return chosen.strip().strip("|").strip()
    if any(re.search(r"必须|不允许|仅限|除外|否则|不能|不可|只允许|^\s*(?:如果|若|但|仅|另|需|应|也|还|该|不含|同时|其中|且)|"
                     r"\b(?:only if|must not|provided that)\b", units[i], re.I) for i in others):
        return body
    if not re.search(r"[。！？.]$", chosen):
        return body
    return chosen


def generated_refs(topic, answer, refs):
    """仅对同一英文来源的简短生成回答检查冗余。证据不足、核验失败都保留全部。"""
    if (not 2 <= len(refs) <= 4 or len({r["document_id"] for r in refs}) != 1
            or not reading.english(refs) or len(answer) > 180 or _KEEP.search(topic)
            or re.search(r"\d|分别|[；;]|如果|不得|除非|不允许|不能|仅限|条件", answer + topic)
            or any(_EXCEPTION.search(r["content"]) or re.search(
                r"\d|\b(?:if|unless|only|except|not|neither|before|after)\b", r["content"], re.I)
                   for r in refs)):
        return refs
    tokens = set(re.findall(r"[a-z][a-z_]{2,}", answer.lower()))
    if not tokens or sum(len(r["content"].encode()) for r in refs) > 2600:
        return refs
    match = intent.covering_source(topic, answer, refs)
    if not any(match is row for row in refs):
        return refs
    if not tokens <= set(re.findall(r"[a-z][a-z_]{2,}", match["content"].lower())):
        return refs
    try:
        checked, mode = generation.checked_answer(topic, answer, [match])
        if mode != "generated" or checked != answer:
            return refs
    except (generation.UnsupportedAnswer, ScopeMismatch):
        return refs
    return [match]


def _return_definition(topic, refs):
    """指名函数某个分支的返回值，排除只拿它作对比的说明。不同取值不合并。"""
    names = re.findall(r"[a-z_][a-z_0-9]+", topic)
    if len(names) != 1 or "返回" not in topic or re.search(r"失败|异常|错误|所有|哪些|各种|不同", topic):
        return refs
    symbol = re.compile(r"(?<!\w)" + re.escape(names[0]) + r"\s*\(", re.I | re.ASCII)
    related = re.compile(r"(?:与|同|和)\s*" + re.escape(names[0]) + r"\s*\([^)]*\).{0,10}(?:一样|相同|一致)", re.I)
    primary = [r for r in refs if symbol.search(r["content"]) and not related.search(r["content"])]
    if len(primary) != 1:
        return refs
    # 要求分支名称、返回动作和数值在同一短句；无名重复段必须能核对相同分支和值。
    markers = [t for t in keywords(topic) if not t.isascii() and t not in ("返回", "回值")]

    def facts(body):
        return {(term, value) for part in re.split("[。；，,]", body) for term in markers if term in part
                for value in re.findall(r"返回(?:值)?(?:是|为|的是)?\s*(-?\d+)(?![\d.]|\s*(?:或|至|到|~))", part)}

    proof = facts(primary[0]["content"])
    if not proof or len({value for _, value in proof}) != 1:
        return refs
    for row in refs:
        body = row["content"]
        values = facts(body)
        if not values <= proof or not (values or related.search(body)):
            return refs
        if row is not primary[0] and re.search(r"[a-z_]\w*\(", body, re.I | re.ASCII) and not related.search(body):
            return refs
        if re.search(r"如果|若|仅当|否则仅|特殊|注意|不能|不可|不再|改为|此时|条件|当.+时", body):
            return refs
    return primary


def _dominant(topic, refs):
    """仅在单一属性下合并重复证据，任何被保留的段落仍是检索返回的原始对象。"""
    if len(refs) < 2:
        return refs
    bodies = [r["content"] for r in refs]
    if any(_EXCEPTION.search(b) or re.search(r"不得|禁止|除外|不适用|不允许|但须|仅限", b) for b in bodies):
        return refs
    if len(set(bodies)) == 1:
        return refs[:1]
    if any(re.search(r"若|例外|除非|不含|仅限|另行|特殊|(?:\d|不得|同时应|以及|或者|必须|不低于|不少于|并)\s*$", b)
           for b in bodies):
        return refs
    if "返回" in topic:
        direct = _return_definition(topic, refs)
        if len(direct) == 1:
            return direct
    # 返回值说明可能混入调用示例或其他函数的说明。只在失败码一致时保留明示失败分支的定义。
    if re.search(r"失败.{0,8}返回|返回.{0,8}失败", topic):
        direct = [r for r in refs if re.search(r"失败[^。；\n]{0,18}返回[^。；\n]{0,14}-\d+", r["content"])]
        codes = {n for body in bodies for n in re.findall(r"-\d+", body)}
        if len(direct) == 1 and len(codes) == 1 and all(
                re.search(r"(?:失败|错误|否则)[^。；\n]{0,24}-\d+|^\s*if\s*\(.*<\s*0\)", body, re.I)
                for body in bodies):
            return direct
    if len(refs) != 2:
        return refs
    # 问工具名称时，带有相同专名的安装、开户等操作指引不必与定义重复展示。
    if re.search(r"用什么|用哪种|叫什么", topic) and not re.search(r"如何|怎么|命令|步骤|配置", topic):
        for i, body in enumerate(bodies):
            heading = re.match(r"^([A-Z][A-Za-z -]{5,60}):\s+\S", body)
            other = bodies[1-i]
            if (heading and len(heading[1].split()) >= 2 and re.match(
                    r"^To (?:create|install|configure|set up|enable|access|use)\b", other, re.I)
                    and not re.search(r"\d|\b(?:if|only|must|not|without)\b", other, re.I)):
                name = heading[1].lower().strip()
                description = re.sub(r"['’]s\b", "", other.lower())
                if re.search(r"\b" + re.escape(name) + r"(?=\s*[,.:;]|$)", description):
                    return [refs[i]]
    # 评分表中点名的单行已经包含分值，整份评分总览只是背景。
    if re.search(r"(?:值|占)(?:几|多少)分", topic):
        for i, body in enumerate(bodies):
            match = re.match(r"^\s*\|?\s*([^|\n]+?)\s*\|\s*\d+分\s*\|", body)
            if match and compact(match[1]) in topic and re.search(r"总分|合计|总计", bodies[1-i]):
                return [refs[i]]
    field = _field(topic)
    if field:
        values = [field.findall(b) for b in bodies]
        if all(len(v) == 1 for v in values):
            norm = [compact(v[0]).replace("个汉字", "字").replace("汉字", "字") for v in values]
            if norm[0] == norm[1]:
                # 例如“中文题名”与一般题名都说同一上限，保留明确写出所问范围的段落。
                for label in ("中文", "英文", "本科", "硕士", "中期", "期末"):
                    if label in topic and sum(label in b for b in bodies) == 1:
                        return [refs[next(i for i, b in enumerate(bodies) if label in b)]]
    # 同一技术对象既有操作说明也有概览时，要求直接说明命中问题中的动作，
    # 而且两段有共同的工具名或命令行选项。含不同数值或限制的条款不合并。
    unnumbered = [re.sub(r"^\s*[（(]\d+[）)]", "", b) for b in bodies]
    if not any(re.search(r"(?<![a-z])\d|必须|仅|只可|不应|如果|需要|不能|不支持|不建议|不推荐|不可",
                         re.sub(r"表\s*\d+-\d+", "", b), re.I) for b in unnumbered):
        names = [set(re.findall(r"(?<!\w)-[a-z]\b|[a-z]+-[a-z]+", b, re.I | re.ASCII)) for b in bodies]
        if names[0] & names[1]:
            for term in ("生成", "调试信息", "安装", "导出", "导入", "上传"):
                if term in topic and sum(term in b for b in bodies) == 1:
                    i = next(i for i, b in enumerate(bodies) if term in b)
                    if names[1-i] <= names[i]:
                        return [refs[i]]
    # 问的是度量，泛泛介绍同一流程的段落不能证明使用了哪种度量。
    if re.search(r"什么距离|哪种距离|距离度量", topic):
        metrics = [r for r in refs if re.search(r"距离|相似度|内积|distance|similarity", r["content"], re.I)]
        if len(metrics) == 1 and all("向量" in b for b in bodies):
            return metrics
    return refs


def focus(query, questions, scope, answer, citations):
    """只处理逐段拼接的纯摘录。保留核验顺序和真实出处，不影响推算、生成或个性化内容。"""
    original = "\n".join(f"《{r['document_title']}》{r['content']}" for r in citations)
    if answer != original or _KEEP.search(query):
        return answer, citations
    groups = {}
    for row in citations:
        groups.setdefault(row["document_id"], []).append(row)
    topics = dict(zip(scope.ids, questions)) if questions else {}
    kept, lines, visible = [], [], []
    for key, group in groups.items():
        topic = compact(topics.get(key, scope.topic if scope.ids else query))
        # 一个小问可能仍要求多个事实。未拆开的多条件题保持原样。
        if len(_ASK.findall(topic)) > 1 or re.search(r"各不|同时|和.{0,12}(?:上限|下限|数量|期限|比例)|对比|相差", topic):
            return answer, citations
        if re.search(r"和|与|及|、", topic) and not (
                re.search(r"(?:值|占)(?:几|多少)分|向量.{0,6}什么距离", topic)
                or len(groups) > 1 and not topics and _field(topic)):
            return answer, citations
        refs = _dominant(topic, group) if len(groups) == 1 or key in topics else group
        for row in refs:
            text = row["content"]
            if len(refs) == 1 and (scope.ids or len(groups) == 1 or _field(topic)):
                text = _sentence(topic, text)
            kept.append(row)
            visible.append(dict(row, content=text))
            lines.append(f"《{row['document_title']}》{text}")
    if len(kept) == len(citations) and sum(map(len, lines)) + len(lines) - 1 >= len(answer):
        return answer, citations
    if len(lines) > 1:
        lines = [f"[{i}] {line}" for i, line in enumerate(lines, 1)]
    result = "\n".join(lines)
    if len(result) >= len(answer):
        return answer, citations
    # 在显示的原句上重新检查报告类型、阶段、极值等。核验失败直接恢复完整答案和全部引用。
    try:
        scope.check(kept)
        if topics:
            for key, topic in topics.items():
                group = [r for r in visible if r["document_id"] == key]
                generation.checked_answer(topic, "", group, rechecked=True)
        else:
            generation.checked_answer(scope.topic if scope.ids else query, "", visible, rechecked=True)
    except (ScopeMismatch, generation.UnsupportedAnswer):
        return answer, citations
    return result, kept
