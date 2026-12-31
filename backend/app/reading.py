"""单份资料内的变更记录、数量口径和英文上下限。仅处理已检索的原文。"""
import re
import unicodedata

from . import intent
from .report_scope import ScopeMismatch


_VERSION = re.compile(r"(?<![\d.])\d+(?:\.\d+){1,3}(?![\d.])")
_CHANGE = re.compile(r"变更|变化|改为|改成|改动|调整|补丁|更新|修订|新增|恢复|改了|变了")
_HEADER = re.compile(
    r"^[\s#*\x60-]*(?:在|自|版本|补丁|changed in version|added in version|deprecated since version)?"
    r"\s*v?(\d+(?:\.\d+){1,3})(?![\d.])\s*(?:版本|版|补丁|中|起|:|[-—])", re.I)
_SYMBOL = re.compile(r"(?<![a-z0-9_])([a-z_][a-z0-9_]*)(?:\s*=\s*([+-]?\d+(?:\.\d+)?|[a-z_][a-z0-9_]*))?",
                     re.I | re.ASCII)


def release_matches(topic, rows):
    """版本只认行首发布标识，不能把行内提到的兼容版本当成发布版本。"""
    text = unicodedata.normalize("NFKC", topic)
    versions = list(dict.fromkeys(_VERSION.findall(re.sub(r"=\s*[+-]?\d+\.\d+", "", text))))
    if not versions or not _CHANGE.search(text) or re.search(r"为什么|原因|如何配置|换算|相差|哪个更", text):
        return None
    symbols = {(s.lower(), v.lower()) for s, v in _SYMBOL.findall(text)
               if (v or len(s) >= 2) and s.lower() not in {"version", "patch"}}
    if len(symbols) != 1:
        return None
    name, value = symbols.pop()
    expr = r"(?<![a-z0-9_])" + re.escape(name) + r"(?![a-z0-9_])"
    if value:
        expr += r"\s*=\s*" + re.escape(value) + r"(?![a-z0-9_]|\.\d)"
    pattern = re.compile(expr, re.I | re.ASCII)
    anchors = []
    for row in rows:
        body = unicodedata.normalize("NFKC", row["content"])
        header = _HEADER.match(body)
        if header and not any(_HEADER.match(line) for line in body.strip().splitlines()[1:]):
            anchors.append((header[1], body, row))
    if not anchors:
        return None
    result = []
    for version in versions:
        matches = [r for v, b, r in anchors if v == version and pattern.search(b)]
        if len(matches) != 1:
            raise ScopeMismatch("无法唯一核对所问版本与参数的变更，请检查对应版本说明")
        result.extend(matches)
    return result


_NUM = r"[\d一二三四五六七八九十百千万两]+"
_COUNT = re.compile(r"(?:几|多少)([条项次回份本张件台个])")
_OTHER_QUANTITY = re.compile(
    r"不限|无限|无上限|不设|任意|不允许|禁止|不得|不能|数量|次数|配额|额度|"
    r"(?:至多|最多|上限|限额|限)[为是有：:\s]*" + _NUM + r"(?=\s|[，。；,;|]|$)")
_INCLUDE = re.compile(r"计入|算不算|算在|占.{0,3}(?:名额|额度|配额)|也算|还算|算吗|算么|算进去")
_ALIASES = (
    ("第一版|初版|刚开始那版|最初那版", "首版"),
    ("关掉|停掉|关闭了|禁用", "停用"),
    ("顶多|至多", "最多"),
    ("每位用户|(?<!第)一人", "每人"),
    ("算不算(?:在里头|在内|进去)?|算在内(?:么|吗)?|还占名额吗|也算吗", "是否计入"),
)


def quota(topic):
    """同时问数量和计入口径时做同义归一。原问保留在来源解析与最终核验中。"""
    match = _COUNT.search(topic)
    if not match or not _INCLUDE.search(topic):
        return None
    for pattern, word in _ALIASES:
        topic = re.sub(pattern, word, topic)
    unit = "[次回]" if match[1] in "次回" else match[1]
    return topic, re.compile(_NUM + r"\s*" + unit)


def quota_rows(topic, rows):
    request = quota(topic)
    if not request:
        return []
    normalized, count = request
    conditions = [s for s in ("停用", "删除", "取消", "过期", "撤回", "作废") if s in normalized]
    return [r for r in rows if count.search(r["content"])
            and re.search(r"计入|计数|计算在|占用|包含在|算在|不算|不计|不占", r["content"])
            and all(s in r["content"] for s in conditions)]


def english(rows):
    sample = " ".join(r["content"][:250] for r in rows[:5])
    return len(re.findall("[a-zA-Z]", sample)) >= 35 and sum(c.isascii() for c in sample) > .90*len(sample)


_BOUND = (
    (r"最长|最多|至多|上限|不超过|不能超过|不得超过|最高|最大",
     r"not (?:to )?exceed|(?:no|not|not be) (?:more|longer) than|at most|maximum|up to|limited to|"
     r"(?<!no )(?<!not )(?<!not be )(?:(?:shorter|less) than|under)"),
    (r"最短|最少|至少|下限|不少于|不低于|最低|最小",
     r"at least|minimum|not (?:be )?under|(?:no|not|not be) (?:less|shorter|fewer) than|"
     r"(?<!no )(?<!not )(?<!not be )longer than"),
)
_UNITS = {"分钟":"minute", "小时":"hour", "秒":"second", "页":"page", "个词":"word"}


def bound_request(topic):
    directions = [p for cue, p in _BOUND if re.search(cue, topic)]
    units = [en for zh, en in _UNITS.items() if zh in topic]
    if len(units) == len(directions) == 1:
        return directions[0], units[0]
    return None


def english_bounds(topic, rows):
    """检查同一句中的上下限方向、介质和单位，不能拿最大值回答最小值。"""
    request = bound_request(topic)
    if not request or not english(rows):
        return None
    direction, unit = request
    quantity = r"(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
    amount = quantity + r"\s*(?:-\s*)?" + unit + r"s?\b"
    limit = re.compile(r"\b(?:" + direction + r")\b(?:\s+[a-z]+){0,4}:?\s*" + amount)
    suffix = "maximum|at most" if direction == _BOUND[0][1] else "minimum|at least"
    trailing = re.compile(r"\b" + amount + r"\s+(?:" + suffix + r")\b")
    found = []
    for row in rows:
        for sentence in re.split(r"[.!?;]\s+", " ".join(row["content"].lower().split())):
            if re.search(r"音频|录音", topic) and not re.search(r"audio|sound|voice", sentence):
                continue
            if re.search(r"视频|录像|录屏", topic) and not re.search(r"video|screen[ -]?(?:cast|recording)", sentence):
                continue
            if limit.search(sentence) or trailing.search(sentence):
                found.append(row)
                break
    return found


def statistic(topic, rows):
    """配对同口径的人均指标与中位数。占比要求原句同时明确分子、分母与数值。"""
    text = re.sub(r"\s+", "", topic.strip(",，。?？"))
    pair = re.fullmatch(r"(全国|城镇|农村)?(人均[^，,、和与]{2,14}?)平均数[、和与]中位数各(?:是|为)?多少(元|人|吨|件)", text)
    if pair:
        population, metric, unit = pair.groups()
        prefix = re.escape(population or "") + "(?:居民)?" + re.escape(metric)
        sources = []
        for suffix in ("", "中位数"):
            pattern = prefix + suffix + r"(?:为|是)?\d+(?:\.\d+)?" + unit
            found = [r for r in rows if re.search(pattern, r["content"])]
            if len(found) != 1:
                return None
            if found[0] not in sources:
                sources.extend(found)
        return "\n".join(r["content"] for r in sources), sources
    ratio = re.fullmatch(r"([^,，、和与]{2,12})中([^,，、和与]{2,14})(?:占比|比例|比重)"
                         r"(多少|比(上年|去年|上月|上期).{0,8}个百分点)", text)
    if not ratio:
        return None
    matches = []
    for row in rows:
        for sentence in re.findall(r"[^。！？]+[。！？]?", row["content"]):
            body = re.sub(r"\s+", "", sentence)
            if not all(term in body for term in ratio.group(1, 2)):
                continue
            if re.search(r"地区|区域|分省|分市", body) and not re.search(r"地区|区域|分省|分市", text):
                continue
            if not re.search(re.escape(ratio[2]) + r"(?:规模|人数|数量)?占" + re.escape(ratio[1])
                             + r"(?:的)?(?:比重|比例)?(?:为|是)?\d+(?:\.\d+)?[%％]", body):
                continue
            if ratio[4] and not re.search(r"比"+ratio[4]+r"[^，。；]{0,14}个百分点", body):
                continue
            matches.append((sentence, row))
    if len(matches) != 1:
        raise ScopeMismatch("无法唯一核对所问总体、分组及比例，请补充统计口径。")
    sentence, row = matches[0]
    return sentence, [row]


def example_lines(topic):
    example = re.search(r"(?<!\d)([一二三四五六七八九1-9])行(?:示例|代码|命令)", topic)
    if example:
        return int(example[1]) if example[1].isdigit() else "零一二三四五六七八九".index(example[1])


def statement_block(body, count):
    lines = body.splitlines()
    return len(lines) == count and all(line.strip().endswith(";") for line in lines)


def verified(topic, rows):
    if (not rows or len({r.get("document_id") for r in rows}) != 1
            or re.search(r"合计|总共|相差|之差|换算|为什么|原因|分别.{0,16}(?:多少|几)", topic)):
        return None
    if "顺序" in topic and english(rows):
        # 排除只说明语法书写顺序的说明，保留实际投递、处理的先后关系。
        sequencing = [r for r in rows if re.search(
            r"\b(?:in the order|and then|followed by|in sequence)\b", r["content"], re.I)]
        if len(sequencing) == 1:
            row, = sequencing
            operations = re.findall(r"\b[A-Z][A-Z_]+\b", re.sub(r"《[^》]+》", "", topic), re.ASCII)
            if (len(operations) == 2 and re.search(r"每个|每张|每一", topic)
                    and re.search(r"\b" + operations[0] + r"\s+and then (?:an? )?" + operations[1]
                                  + r"\s+for each\b", row["content"])):
                return "", sequencing
            if intent.direct_sources(topic, sequencing):
                return "", sequencing
    if count := example_lines(topic):
        pairs = [(lead, code) for code in rows if statement_block(code["content"], count)
                 for lead in rows if lead.get("position") and lead["position"]+1 == code.get("position")
                 and lead["content"].rstrip().endswith((":", "："))]
        if len(pairs) == 1:
            lead, code = pairs[0]
            if code in intent.direct_sources(topic, [lead, code]):
                return "", [lead, code]
    changes = release_matches(topic, rows)
    if changes:
        return "", changes
    request = quota(topic)
    if request and not english(rows):
        normalized, count = request
        counted = quota_rows(topic, rows)
        if counted:
            refs = intent.direct_sources(normalized, counted)
            if not refs:
                raise ScopeMismatch("缺少同时支持所问数量和计入口径的原文")
            return "", refs
        # 未找到同段证据时仍允许分段、表格、无上限或省略量词的规定走原流程。
        # 没有任何对应数量依据时，不让模型拿其他单位的数字补全。
        body = "\n".join(r["content"] for r in rows)
        if not count.search(body) and not _OTHER_QUANTITY.search(body):
            raise ScopeMismatch("候选原文缺少对应数量的依据，无法同时核对数量和计入口径")
    bounds = english_bounds(topic, rows)
    if bounds is not None:
        if not bounds:
            raise ScopeMismatch("缺少与所问对象、单位及上下限方向一致的英文原文")
        refs = intent.direct_sources(topic.replace("录屏", "视频录制"), bounds)
        if refs:
            return "", refs
        raise ScopeMismatch("英文原文未能确认所问对象的限制")
    return None
