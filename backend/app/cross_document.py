"""只在服务器已确认的资料范围内拆问、分配候选和核对分项引用。"""
import re
from os.path import commonprefix

from .document_scope import compact, interleave, _title
from .report_scope import ScopeMismatch


_ASK = re.compile(r"什么|谁|哪|几|多少|多久|怎样|如何|怎么|是否|何时|能否|有何")
_JOINT = re.compile(r"合计|总共|相加|加起来|相差|差多少|差几|相隔|之和|换算|折合|差异|区别|"
                    r"比.{0,16}(?:高|低|多|少|早|晚)|(?:谁|哪).{0,5}(?:更|先)|是否相同|一样吗")
_BOOK = re.compile(r"《([^》]+)》")


def _plain_parts(text, titles):
    """无书名号时，要求各分句开头都能唯一对应到已绑定资料。"""
    clauses = re.split(r"[,;。?!]+", text.strip(",;。?!"))
    if len(clauses) != len(titles):
        return ()
    result = {}
    for clause in clauses:
        matches = []
        for title in titles:
            if clause.startswith(title):
                matches.append((title, len(title)))
            elif len(title) >= 4 and clause.startswith(title[:4]):
                matches.append((title, len(commonprefix([clause, title]))))
            elif (m := re.match(r"(.{2,12}?)笔记[里中的]", clause)) and m[1] in title:
                matches.append((title, len(m[1])+2))
        if len(matches) != 1:
            return ()
        title, size = matches[0]
        result[title] = clause[size:]
    return tuple(result[t] for t in titles) if len(result) == len(titles) else ()


def _edition_parts(text, titles):
    """无书名号的并列来源。共同年份和共同谓语均保留，去掉另一份资料的限定。"""
    if not re.search(r"各|分别", text):
        return ()
    years = [re.match(r"((?:19|20)\d\d)年(.+)", t) for t in titles]
    if all(years) and len({m[2] for m in years}) == 1:
        dates = r"(?:19|20)\d\d年?"
        phrase = dates + r"(?:(?:与|和|、|及)" + dates + r")+"
        pair = re.search(phrase, text)
        if pair and re.findall(r"(?:19|20)\d\d", pair[0]) == [m[1] for m in years]:
            shared = re.sub(r"两年|两份|分别查|分别|各(?=是|为|有|占|放|多少|几)", "", text)
            return tuple(re.sub(phrase, m[1]+"年", shared) for m in years)
    if all(years) and len({m[1] for m in years}) == 1:
        names = [m[2][:2] for m in years]
        if len(set(names)) != len(names) or not all(n in text for n in names):
            return ()
        lead, sep, rest = text.partition(",")
        if not sep:
            ask = re.search(r"各|分别", lead)
            if not ask:
                return ()
            lead, rest = lead[:ask.start()], lead[ask.end():]
        labels = re.split(r"和|与|、|以及", lead)
        if len(labels) == len(names) and all(n in p for n,p in zip(names, labels)):
            common = re.sub(r"分别|各(?=是|为|有|占|多少|几)", "", rest)
            return tuple(re.sub(r"按?\d{4}年|同年|的?两份", "", label) + "，" +
                         re.sub(r"[、和与]".join(map(re.escape, names)), name, common)
                         for label, name in zip(labels, names))
    if all(t.isascii() for t in titles):
        clauses = re.split(r"[,;。?!]+", text.strip(",;。?!"))
        if len(clauses) == len(titles)+1 and all(_ASK.search(p) for p in clauses[1:]):
            return tuple(clauses[1:])
    return ()


def subquestions(query, scope):
    """返回与 scope.ids 同序的局部问题。共用谓语、联合计算和不明对应关系沿用原问。"""
    count = len(scope.ids)
    if not 2 <= count <= 5 or len(scope.titles) != count:
        return ()
    text = compact(query)
    matches = list(_BOOK.finditer(text))
    if _JOINT.search(_BOOK.sub("", text)):
        return ()
    titles = [_title(t) for t in scope.titles]
    if not matches:
        pieces = _edition_parts(text, titles) or _plain_parts(text, titles)
    elif len(matches) == count:
        # 范围限定可能改变绑定顺序。书名必须和本轮已确认的标题一一对应。
        pieces = []
        for index, (title, match) in enumerate(zip(titles, matches, strict=True)):
            end = matches[index+1].start() if index+1 < count else len(text)
            piece = text[match.end():end]
            label = _title(match[1])
            if not title.endswith(label):
                if not title.startswith(label) or not piece.startswith(title[len(label):]):
                    return ()
                piece = piece[len(title)-len(label):]
            pieces.append(re.sub(r"(?<=[?。;])按$", "", piece))
        if not re.fullmatch(r"(?:请|请问|根据|依据|对照|综合|参考|按照|按|分别|,)*", text[:matches[0].start()]):
            return ()
        if all(not s.strip("和与跟、及,以及") for s in pieces[:-1]):
            # 共同列出资料后，只有逐一提问的并列分句才按位置分配。
            if re.search(r"各自|都|分别|每份|两份", pieces[-1]):
                return ()
            pieces = re.split(r"[,;。?!]+", pieces[-1].strip(",;。?!"))
            if len(pieces) != count or not all(_ASK.search(s) for s in pieces):
                return ()
    else:
        return ()
    parts = tuple(re.sub(r"^(?:中的|里的|里|的|中(?!(?:文|国|间|期)))", "", p.strip(",;。?!和与、"))
                  for p in pieces)
    if len(parts) != count or any(len(p) < 3 for p in parts):
        return ()
    if not all(_ASK.search(p) for p in parts) and not re.search(r"各是|分别|各为|各有", parts[-1]):
        return ()
    return tuple(p if _ASK.search(p) else p + "是什么" for p in parts)


# 识别所问属性需要的值形态，仅用于局部候选排序。不给未命中词表的问题制造限制。
_SHAPES = (
    (r"几页|多少页", r"\d+\s*(?:页|pages?\b)"),
    (r"端口", r"(?:端口|port)\D{0,12}\d{2,5}\b|:\d{2,5}\b"),
    (r"状态码", r"(?<!\d)[1-5]\d\d(?!\d)"),
    (r"怎么交|如何提交|提交形式|交什么格式", r"纸质|打印|电子版|电子稿|线上提交|线下提交|pdf|docx?|word|上传至|提交到"),
    (r"(?:文件|导入|导出|上传|支持).{0,8}格式", r"\b(?:docx?|txt|pdf|xlsx?|csv|markdown|md|html?|json|png|jpe?g|zip|pptx?)\b"),
    (r"(?:函数|方法).{0,4}(?:命名|名称|叫什么)", r"\b[a-z_]\w*\s*\("),
    (r"几次|多少次", r"[一二三四五六七八九十两\d]+\s*次"),
    (r"多久|几分钟|多少分钟", r"[一二三四五六七八九十两\d]+\s*(?:分钟|小时|天|日|周|个月|年|minutes?|hours?|days?)"),
)


def prioritize(topic, group):
    """把有具体值的证据送入模型重排窗口，避免只有标题、参数名的片段占满窗口。"""
    if "默认" in topic and re.search(r"对象|行为|处理", topic):
        # 单独的章节名、索引词不能说明默认行为。
        group = [r for r in group if not re.fullmatch(r"[a-zA-Z_-]+", r["content"].strip())]
        group.sort(key=lambda r: not re.search(r"默认|通常|\b(?:normally|by default)\b", r["content"], re.I))
    for question, value in _SHAPES:
        if re.search(question, topic):
            pattern = re.compile(value, re.I | re.ASCII)
            hits = [row for row in group if pattern.search(row['content'])]
            if hits:
                # 匹配本身不能证明是该问题的答案，仍要经过后续核验。
                chosen = hits[:3]
                return chosen + [row for row in group if row not in chosen]
    # 英文资料的术语定义和规范条文可能没有任何中文词法重叠。
    if "是什么" in topic:
        identifiers = re.findall(r"[a-z_][a-z_0-9]+", topic)
        patterns = [re.compile(r"\b" + re.escape(name) + r"(?:\([^)]*\))?[^\w]{0,5}(?:is|means|denotes)\b",
                               re.I | re.ASCII) for name in identifiers]
        definitions = [row for row in group if any(p.search(row["content"]) for p in patterns)]
        if not identifiers:
            definitions = [row for row in group if re.search(
                r"\b(?:we (?:\w+ )?require|required to|must implement|is defined as)\b", row["content"], re.I)]
        return definitions[:2] + [row for row in group if row not in definitions[:2]]
    return group


def allocate(groups, topics, limit):
    """每份文档先得一席，再优先给复合问题分配其余席位，未用额度由其他资料共享。"""
    if not topics:
        return interleave(groups, limit)
    heads = [group[0] for group in groups if group]
    remaining = []
    for topic, group in zip(topics, groups, strict=True):
        weight = min(2, max(1, len(_ASK.findall(topic))))
        remaining.extend((rank / weight, row) for rank, row in enumerate(group[1:], 1))
    return (heads + [row for _, row in sorted(remaining, key=lambda pair: pair[0])])[:limit]


def check_leads(scope, eligible, selected):
    """字节预算不足时不可悄悄把某份资料的首选依据换成该文件里的短干扰段。"""
    kept = {r["chunk_id"] for r in selected}
    for key in scope.ids:
        first = next((r for r in eligible if r["document_id"] == key), None)
        if not first or first["chunk_id"] not in kept:
            raise ScopeMismatch("部分资料的首选依据未进入上下文，请分开提问或缩小范围")
