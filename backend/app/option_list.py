"""有明确起止和逐行选项名的语法清单。未检索到某个词不能证明它不在表中。"""
import re


def requested(topic):
    """只处理清单成员关系，不推断版本是否支持、默认值或其它行为。"""
    match = re.fullmatch(
        r"(?:请问)?的?(?:语法|命令)?(?:选项|参数)(?:表|列表|清单)(?:里|中|内)?"
        r"(?:有没有|是否有|是否|有无|有)?(?:列出|包含|包括|列有|列了|写明)?(?:了)?"
        r"[“\x60\"]?([a-z][a-z_0-9]*)[”\x60\"]?(?:这个选项|选项)?(?:吗|么)?[?？]?",
        topic, re.I | re.ASCII)
    return match[1].upper() if match else None


def locate(rows):
    starts = [i for i, r in enumerate(rows) if re.fullmatch(
        r"\s*(?:where\s+)?(?:option|parameter)\s+(?:is|can be)\s+one of\s*:\s*",
        r["content"], re.I)]
    if len(starts) != 1:
        return []
    i = starts[0]
    if i + 2 >= len(rows):
        return []
    heading, listing, end = rows[i:i+3]
    if any(r["document_id"] != heading["document_id"] or
           r["position"] != heading["position"] + offset
           for offset, r in enumerate((listing, end), 1)):
        return []
    if not re.fullmatch(r"Description|Parameters|Notes|Examples", end["content"].strip(), re.I):
        return []
    entries = re.split(r"\s+/\s+|\r?\n", listing["content"].strip())
    names = set()
    for line in entries:
        m = re.fullmatch(r"\s*([A-Z][A-Z_0-9]*)(?:\s+(.+))?", line)
        if not m or m[1] in names:
            return []
        args = m[2] or ""
        # 不把被合并到上一行的另一项误当成参数。
        if re.search(r"\b[A-Z][A-Z_0-9]+\b", re.sub(r"\[[^][]*\]|\{[^{}]*\}", "", args)):
            return []
        if (re.search(r"…|\.\.\.(?!\s*\])|\b(?:etc|or|and)\b|[;/]", args, re.I)
                or any(args.count(a) != args.count(b) for a, b in ("[]", "()", "{}"))
                or re.search(r"\s\|\s", args) and not args.startswith(("[", "{"))):
            return []
        names.add(m[1])
    if len(names) < 2:
        return []
    return [heading, dict(listing, _options=names), end]
