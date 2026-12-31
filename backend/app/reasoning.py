"""有据计算。先限定资料和指标，再由程序计算，模型不提供操作数。"""
import operator
import re
from collections import defaultdict
from dataclasses import dataclass

from . import document_scope, intent
from .quantities import (KINDS, NUMBER, STAMP, UNITS, Quantity, compact, compatible, number,
                         read, show, timestamp)
from .report_scope import ScopeMismatch


_TESTS = {
    operator.le: "不超过|不高于|不多于|不大于|不长于|至多|最多|上限|封顶|控制在|不能超过|不能高于|不得超过|预算|≤|<=",
    operator.lt: "严格小于|严格低于|小于|低于|少于|短于|不到|不足|未满|<",
    operator.ge: "不少于|不低于|不能低于|不小于|不短于|至少|最低|下限|达到|≥|>=",
    operator.gt: "大于|高于|多于|长于|超过|超出|>",
}
_OPERATORS = {word: op for op, words in _TESTS.items() for word in words.split("|")}
_OP = "|".join(sorted(_OPERATORS, key=len, reverse=True))
_LIMIT = re.compile(rf"(?P<op>{_OP})?(?:为|是)?{NUMBER}(?P<suffix>及以下|及以上|以下|以上|以内|之内)?")
_SUM = re.compile(r"合计|总计|合起来|加起来|相加|总共|一共|加在一起|加上|之和|共需|共要|合共|总(?:距离|长度|里程|时长|重量|容量|价|费用)")
_DIFF = re.compile(r"相差|差距|差额|差值|相隔|间隔|隔了|隔多久|差了|差(?:是|为)?(?:几|多少|多久)|之差|"
                   r"(?<![最至时重长增])(?:早|晚|贵|便宜|快|慢|长|短|(?<![查去])重|轻|远|近|节省|节约|省|多|少)(?:拿|花|用|付|走|等)?了?(?:多少|多久|几)|"
                   r"(?:从|之间).{1,65}(?:经过|过去|多久|多少分钟|几小时)")
_RELATIVE = re.compile(r"比.{1,35}(?:提前|推迟|延后|延迟|晚|早)(?:了)?(?:多少|多久|几)")
_EQUAL = re.compile(r"(?:一样|相同|相等|一致|等长|等价|同样多|同样长)")
_CONVERT = re.compile(r"换算|折合|折算|换成|相当于|等于多少|合多少|转成|改用|用.{1,3}表示")
_POINT = re.compile(STAMP)
_KINDS = {
    "时刻": r"截止|开场|闭馆|时刻|开始时间|结束时间|发车|出发|到达|入场时间|开门|关门|离港|签到|开课|开赛|相隔|间隔|早了|晚了|提前|推迟|延后",
    "时长": r"耗时|用时|时长|持续|历时|花费的时间|步行时间|所需时间|需要的时间|花的时间|用的时间|花多久",
    "费用": r"费|价格|钱|票价|售价|定价|押金|补贴|租金|贵|便宜|预算|花销|开销|价差|总价|报价",
    "距离": r"路程|里程|距离|长度|全长|全程(?!用时|耗时|时间|要多久|多长时间)|多远",
    "重量": r"重[量多]|质量|净重|多重|称重",
    "容量": r"容量|容积|体积|水量",
}
_SPECIFIC = re.compile(r"押金|房租|住宿费|报名费|停车费|学费|餐费|租金|补贴|运费|成人票|儿童票|门票|票价|定金|保险费|手续费|材料费")
_EVENTS = re.compile(r"截止|开场|闭馆|发车|出发|到达|开门|关门|离港|签到|开课|开赛|开始|结束")
_CRITERIA = {operator.gt: "大于", operator.lt: "小于", operator.ge: "至少", operator.le: "不超过"}
_TARGET = re.compile(rf"(?:多少|几|换算为|换成|折合|折算成|以|用|按|单位为|单位是|共|差)(?:个)?({UNITS})")


@dataclass(frozen=True)
class Limit:
    test: object
    bound: Quantity


def limits(text):
    result = {}
    for match in _LIMIT.finditer(text):
        if not (match["op"] or match["suffix"]):
            continue
        qty = number(match["number"], match["unit"])
        op = _OPERATORS.get(match["op"])
        suffix = operator.ge if match["suffix"] in ("及以上", "以上") else operator.le
        if qty.kind in result or (op and match["suffix"] and op != suffix):
            raise ScopeMismatch("同一指标的条件不唯一，请分别说明上下限")
        result[qty.kind] = Limit(op or suffix, qty)
    if result and (re.search(r"或|任一|至少一个|不满足|不符合|排除|(?<!\d)[-负]\d", text)
                   or re.search(r"\d", _LIMIT.sub(lambda m: "" if m["op"] or m["suffix"] else m[0], text))):
        raise ScopeMismatch("只能核对明确的并列数值条件，请拆分问题")
    return result


def _question(text):
    """书名用于匹配对象，标题中的年份、费用或时刻不能当作计算条件。"""
    return re.sub(r"《[^》]+》", "", text)


def operation(text):
    text = _question(text)
    if _POINT.search(text) and re.search(r"赶上|来得及|截止|过期|迟到|还[能可]|逾期|晚了|超时|错过", text):
        return "时限"
    if any(m["op"] or m["suffix"] for m in _LIMIT.finditer(text)):
        return "筛选"
    if _DIFF.search(text) or _RELATIVE.search(text):
        return "差值"
    if re.search(r"由哪.{1,12}相加|哪.{1,12}之和", text):
        return None
    if _SUM.search(text):
        return "合计"
    if _CONVERT.search(text):
        return "换算"
    if _EQUAL.search(text) and kinds(text) and re.search(r"与|和|跟|、|两者|二者|相比", text):
        return "相等"
    return None


def target(text):
    match = _TARGET.search(text)
    if match:
        return match[1]
    units = set(re.findall(r"分钟|毫米|厘米|千米|公里|毫升|千克|公斤|小时|秒|元|米|克|升", text))
    return next(iter(units)) if len(units) == 1 else None


def kinds(text):
    found = {k for k, pattern in _KINDS.items() if re.search(pattern, text)}
    if unit := target(text):
        dimension = KINDS[unit]
        if dimension != "时长" or "时刻" not in found:
            found.add(dimension)
    return found


def _name(text, row):
    title = row["document_title"]
    for n in range(min(60, len(title)), 1, -1):
        if title[:n] in text:
            return intent.label(title[:n], row)
    return ""


def prioritize(query, rows):
    """在个人检索结果内按对象轮流取证，保留最多五段进入原有范围校验。"""
    text = compact(query)
    question = _question(text)
    wanted = kinds(question)
    try:
        wanted.update(limits(question))
    except ScopeMismatch:
        return rows[:5]
    groups = defaultdict(list)
    for r in rows:
        if _name(text, r):
            groups[r.get("document_id", r["document_title"])].append(r)

    def relevant(r):
        try:
            return read(r).kind in wanted
        except ScopeMismatch:
            return False

    if not groups:
        return rows[:5]
    return document_scope.interleave([sorted(group, key=relevant, reverse=True)
                                      for group in groups.values()], 5)


def _facts(text, rows):
    groups = defaultdict(list)
    for row in rows:
        if _name(text, row):
            groups[row.get("document_id", row["document_title"])].append(row)
    if not groups:
        raise ScopeMismatch("请在问题中指出要核对的资料名称")
    # 同一份资料不同片段与标题的共同前缀可能不同，按文档去重后再确定称呼。
    labels = [(min((_name(text, r) for r in items), key=len), items) for items in groups.values()]
    for index, (name, _) in enumerate(labels):
        if any(name in other for i, (other, _) in enumerate(labels) if index != i):
            raise ScopeMismatch("简称无法区分资料，请使用完整标题")
    return sorted(labels, key=lambda pair: text.find(pair[0]))


def _one(items, kind, text):
    choices = []
    required = {"费用": _SPECIFIC, "时刻": _EVENTS}.get(kind)
    terms = required.findall(text) if required else []
    for row in items:
        if any(term not in row["content"] for term in terms):
            continue
        try:
            qty = read(row)
        except ScopeMismatch:
            if terms and re.search(r"\d", row["content"]):
                raise
            continue
        if qty.kind == kind:
            choices.append((row, qty))
    if len(choices) != 1:
        raise ScopeMismatch("缺少唯一可核实的数值，请核对资料中的指标和条件")
    return choices[0]


def _filter(text, groups):
    conditions = limits(text)
    if not conditions or len(groups) * len(conditions) > 5 or kinds(text) - conditions.keys():
        raise ScopeMismatch("无法逐项核对所有条件，请写明每项指标和单位")
    if len(groups) == 1 and re.search(r"两[个者家条组项种份]|二者|哪|谁", text):
        raise ScopeMismatch("没有找到所有备选对象，请分别写出名称")
    passed, reasons, refs = [], [], []
    by_kind = defaultdict(list)
    for name, items in groups:
        ok = True
        facts = []
        for kind, limit in conditions.items():
            row, qty = _one(items, kind, text)
            refs.append(row)
            by_kind[kind].append(row)
            meets = limit.test(qty.value, limit.bound.value)
            ok &= meets
            facts.append(qty.raw + ("" if meets else f"（要求{_CRITERIA[limit.test]}{limit.bound.raw}）"))
        if ok:
            passed.append(name)
        reasons.append(name + "为" + "、".join(facts))
    for kind, rows in by_kind.items():
        _same_metric(kind, rows)
    if len(groups) == 1:
        result = groups[0][0] + ("符合条件" if passed else "不符合条件")
    elif not passed or len(passed) == len(groups):
        result = ("两者" if len(groups) == 2 else "这些方案") + ("都符合条件" if passed else "都不符合条件")
    else:
        result = "只有" + "、".join(passed) + "符合条件"
    return result + "。" + "，".join(reasons) + "。", refs


def _deadline(text, groups):
    moments = list(_POINT.finditer(text))
    if len(moments) != 1 or len(groups) != 1:
        raise ScopeMismatch("请指定一个时间点和一份截止规定")
    name, items = groups[0]
    row, end = _one(items, "时刻", "截止")
    point = timestamp(moments[0])
    compatible(point, end)
    diff = end.value - point.value
    if not diff:
        state = "正好是截止时刻，能否受理需核对边界规定"
    else:
        gap = show(abs(diff), "时长", "分钟")
        state = f"尚未截止，还剩{gap}" if diff > 0 else f"已过截止时间，晚了{gap}"
    return f"{state}。{name}的截止时间是{end.raw}。", [row]


def _operands(query, text, groups, op):
    wanted = kinds(text)
    if len(wanted) > 1:
        raise ScopeMismatch("不同指标不能直接相加或相减")
    if len(groups) == 2 and wanted:
        kind = next(iter(wanted))
        pair = [(name, *_one(items, kind, text)) for name, items in groups]
        _same_metric(kind, [row for _, row, _ in pair])
        return pair
    if len(groups) == 1 and op == "换算" and wanted:
        name, items = groups[0]
        return [(name, *_one(items, next(iter(wanted)), text))]
    # 同一文档的两个事件、口语省略指标等情况，让本地模型选择原句，再逐字核对身份。
    rows = [row for _, items in groups for row in items]
    chosen = intent.operands(query, rows)
    values = [(name, row, read(row)) for name, row in chosen]
    if wanted and values[0][2].kind not in wanted:
        raise ScopeMismatch("依据与所问指标不符")
    return values


def _same_metric(kind, rows):
    pattern = {"费用": _SPECIFIC, "时刻": _EVENTS}.get(kind)
    if pattern and len({frozenset(pattern.findall(r["content"])) for r in rows}) > 1:
        raise ScopeMismatch("两项依据描述的事件或费用不同，请明确比较指标")


def table_result(text, rows, op):
    """只认同一张表的单值分数列，规则必须逐字列出维度。"""
    table = {}
    for row in rows:
        cells = compact(row["content"]).strip("|").split("|")
        if len(cells) < 2 or not re.fullmatch(r"\d{1,6}分", cells[1]):
            continue
        name = cells[0]
        if len(name) < 2 or name in table:
            return None
        table[name] = (int(cells[1][:-1]), row)
    if not table or len({r["document_id"] for _, r in table.values()}) != 1:
        return None
    positions = [r.get("position") for _, r in table.values()]
    if all(positions) and max(positions)-min(positions)>14:
        return None
    if re.search(r"扣|损失|清零|计零分", text):
        found = []
        for rule in rows:
            clause = compact(rule["content"])
            if "|" in clause or rule["document_id"] != next(iter(table.values()))[1]["document_id"]:
                continue
            names = [n for n in table if n in clause]
            anchors = [t for t in document_scope.keywords(text) if len(t) >= 2 and t not in
                       ("分值","扣分","最多","至少","满分","合计","评分","维度","清零","处罚")]
            if not names or not any(t.casefold() in clause.casefold() for t in anchors):
                continue
            value, row = table[names[0]]
            if len(names) == 2 and "清零" in text and "满分" in text and "均计0分" in clause:
                found.append((f"两项满分合计{sum(table[n][0] for n in names)}分。", [rule, row, table[names[1]][1]]))
            if len(names) != 1:
                continue
            if "最多" in text and "最多扣完该项分值" in clause:
                found.append((f"{names[0]}最多扣{value}分。", [rule,row]))
            rate = re.search(re.escape(names[0]) + r"扣除不低于(\d{1,3})%", clause)
            if rate and "至少" in text and int(rate[1]) <= 100:
                amount = value * int(rate[1])
                found.append((f"{names[0]}至少扣{value}×{rate[1]}%＝{amount/100:g}分。", [rule,row]))
        if len(found) == 1:
            return found[0]
        return None
    if op not in ("合计","差值") or re.search(r"\d", text):
        return None
    matches = []
    for name in table:
        words = [w for w in re.split(r"与|和|及|、", name) if len(w) >= 2]
        distinctive = [t for t in document_scope.keywords(name)
                       if t in text and sum(t in n for n in table) == 1]
        if name in text or words and all(w in text for w in words) or len(distinctive) >= 2:
            matches.append(name)
    if len(matches) != 2:
        return None
    a,b = matches
    x,r1 = table[a]
    y,r2 = table[b]
    lead = f"合计{x+y}分" if op == "合计" else f"相差{abs(x-y)}分"
    return f"{lead}。{a}为{x}分，{b}为{y}分。", [r1,r2]


def solve(query, rows):
    full = compact(query)
    text = _question(full)
    op = operation(text)
    if result := table_result(text, rows, op):
        return result
    if not op:
        return None
    groups = _facts(full, rows)
    if op == "筛选":
        return _filter(text, groups)
    if op == "时限":
        return _deadline(text, groups)
    if re.search(r"\d", text) or (re.search(r"合计|之和|总计", text) and _DIFF.search(text)):
        raise ScopeMismatch("请分别提问，并区分假设值和资料中的数值")
    operands = _operands(query, text, groups, op)
    unit = target(text)
    name, source, a = operands[0]
    if op == "换算" and len(operands) == 1 and a.kind != "时刻":
        value = show(a.value, a.kind, unit)
        return f"{name}的{a.raw}相当于{value}。", [source]
    if len(operands) != 2:
        raise ScopeMismatch("计算需要两项明确的依据")
    other, second, b = operands[1]
    compatible(a, b)
    if (a.kind == "时刻" and op not in ("差值", "相等")) or a.kind == "%":
        raise ScopeMismatch("不能直接相加，请核对所问指标")
    if not unit:
        unit = "分钟" if a.kind == "时刻" else a.unit
    difference = abs(a.value - b.value)
    detail = f"{name}为{a.raw}，{other}为{b.raw}。"
    if op == "相等":
        if a.value == b.value:
            lead = "两者相同"
        else:
            lead = "两者不同，相差" + show(difference, a.kind, unit)
    elif op == "合计":
        lead = "合计" + show(a.value + b.value, a.kind, unit)
    elif op == "差值":
        value = show(difference, a.kind, unit)
        if a.value == b.value:
            lead = f"两者相同，相差{value}"
        else:
            low, high = (name, other) if a.value < b.value else (other, name)
            predicate = text.replace(name, "").replace(other, "")
            larger = bool(re.search(r"更晚|晚了|迟了|推迟|延后|更长|更久|长了|更贵|贵了|更重|重了|更大|更多|更高|多拿|多花", predicate))
            direction = {"时刻": ("早", "晚"), "时长": ("短", "长"), "重量": ("轻", "重"),
                         "费用": ("低", "高"), "距离": ("短", "长"), "容量": ("少", "多")}
            word = direction.get(a.kind, ("小", "大"))[larger]
            subject, compared = (high, low) if larger else (low, high)
            if a.kind == "费用":
                subject += "的费用"
            elif a.kind == "时刻" and (event := _EVENTS.search(predicate)):
                subject += event[0] + "时间"
            elif a.kind == "容量" and "拿" in predicate:
                word += "拿"
            lead = f"{subject}比{compared}{word}{value}"
    else:
        raise ScopeMismatch("请分别指定换算对象")
    return lead + "。" + detail, [source, second]
