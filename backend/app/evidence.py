"""从本轮已限定范围的完整片段核对特定事实。不能独立检索或生成引用。"""
from datetime import datetime
import re

from . import report_scope
from .document_scope import compact
from .report_scope import ScopeMismatch


def _one(rows, field):
    if len(rows) != 1:
        raise ScopeMismatch(f"未找到唯一明确的{field}，请核对原文或限定资料")
    return rows[0]


def _pair(rows, left, right):
    first = _one([r for r in rows if left(r)], "第一项依据")
    second = _one([r for r in rows if right(r)], "第二项依据")
    if first == second:
        raise ScopeMismatch("无法区分两个对象的规定，请核对原文")
    return [first, second]


def _text(row):
    return compact(row["document_title"] + " " + row["content"])


def _stages(rows, pattern):
    facts = [r for r in rows if re.search(pattern, compact(r["content"]))]
    return _pair(facts, lambda r: "中期" in _text(r), lambda r: "期末" in _text(r))


_DIGITS = "零一二三四五六七八九"
_COUNT = r"(?:[0-9]{1,4}|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九两])"
_LATE = re.compile(rf"(?:迟交|逾期|晚交)(?P<days>{_COUNT})天")
_RULE = re.compile(rf"(?:迟交|逾期|晚交)(?:一|1|每一|每)天扣({_COUNT})分[,;。](?:累计)?(?:最多|最高|上限)(?:扣|为)?({_COUNT})分[。.]?")


def _count(text):
    if text.isascii():
        return int(text)
    if "十" in text:
        tens, ones = text.split("十")
        return (_DIGITS.index(tens) if tens else 1) * 10 + (_DIGITS.index(ones) if ones else 0)
    return _DIGITS.index(text.replace("两", "二"))


def _penalty(text, rows):
    # 仅使用一条完整且无附加条件的规则。不能将不同来源的上限、费率拼接。
    candidates = [r for r in rows if re.search(r"迟交|逾期|晚交", r["content"]) and "扣" in r["content"]]
    row = _one(candidates, "扣分规定")
    rule = _RULE.fullmatch(compact(row["content"]))
    days = _LATE.findall(text)
    if not rule or len(days) != 1 or re.search(r"半天|小时|工作日|宽限|请假|豁免|免扣|不算|除外", text):
        raise ScopeMismatch("无法按单一的每日扣分和上限规则推算，请核对原文")
    n = _count(days[0])
    rate, cap = map(_count, rule.groups())
    total = min(n * rate, cap)
    return f"迟交{n}天扣{total}分。按每天扣{rate}分计算，{n}×{rate}＝{n * rate}分，累计最多扣{cap}分。", [row]


_TIME = re.compile(r"截止(?:时间)?(?:为|是|:)?(\d{1,2}月\d{1,2}日\d{1,2}:\d{2})[。.]?$")


def _earlier(rows, pairs):
    facts = [r for r in rows if "截止" in r["content"]]
    first, second = pairs
    refs = _pair(facts, lambda r: first in _text(r), lambda r: second in _text(r))
    times = []
    for row in refs:
        raw = compact(row["content"])
        stamp = _TIME.search(raw)
        if not stamp or raw.count("截止") != 1 or re.search(r"延期|暂定|原定|取消|更改|调整|例外", raw):
            raise ScopeMismatch("截止条件不完整，无法直接比较")
        try:
            times.append(datetime.strptime("2000年" + stamp[1], "%Y年%m月%d日%H:%M"))
        except ValueError as error:
            raise ScopeMismatch("日期格式无法核实，请核对原文") from error
    # 无年份时仅比较同一天，避免跨年误判。
    if times[0].date() != times[1].date():
        raise ScopeMismatch("两个日期缺少年份，请核对原文后比较")
    lead = "两项同时截止。" if times[0] == times[1] else f"{pairs[int(times[1] < times[0])]}先截止。"
    return lead, refs


def definition(query, rows):
    """函数返回值由唯一签名和紧接的返回语句共同证明，禁止部分标识符匹配。"""
    text = compact(query)
    if not re.search(r"返回|元组|分量", text) or re.search(
            r"异常|错误|非法|无效|不合法|递归|再次|线程|为什么|是否|如果|如何配置|指定|传入|参数|负数|哪天", text):
        return None
    if not re.search(r"(?:返回(?:的)?(?:值|分量|对象|列表|元组|什么|哪些|几个)|元组内容|返回$)",text.strip("?。")):
        return None
    refs = []
    for row in rows:
        match = re.fullmatch(r"(?:[\w.]+\.)?([a-z_]\w*)\([^()]*\)", compact(row["content"]))
        if not match or not re.search(r"(?<![a-z0-9_])"+re.escape(match[1])+r"(?![a-z0-9_])",text):
            continue
        for other in rows:
            if (other.get("document_id") == row.get("document_id") and row.get("position")
                    and other["position"] == row["position"] + 1 and "返回" in other["content"]):
                refs.extend([row, other])
    if refs and len(refs) == len({r["document_id"] for r in refs})*2:
        return "",refs
    return None


def resolve(query, rows):
    """返回（推算结论或空串，核实来源）。未适用时交给原问答流程。"""
    text = compact(query).replace("课设", "课程设计")
    if _LATE.search(text) and re.search(r"扣.{0,5}分", text):
        return _penalty(text, rows)

    if "截止" in text and re.search(r"哪个先|哪一?个更早|谁先|谁更早|先截止", text):
        subjects = [s for s in ("实验报告", "期末答辩", "中期检查", "课程设计报告") if s in text]
        if len(subjects) == 2:
            return _earlier(rows, subjects)

    if report_scope.summary_comparison(text):
        facts = [r for r in rows if "摘要" in r["content"] and re.search(r"\d+\s*字", r["content"])]
        return "", _pair(facts, lambda r: "中期" in _text(r),
                         lambda r: "报告" in _text(r) and "中期" not in _text(r))

    stages = [s for s in ("中期", "期末") if s in text]
    if len(stages) == 2 and "录屏" in text and not re.search(r"教室|时间|地点|分钟", text):
        return "", _stages(rows, r"允许.*录屏|录屏.*允许|可.*录屏|禁止.*录屏")
    # 猜测的房间号不能充当依据，只从对应阶段的地点条款中取值。
    if len(stages) == 1 and re.search(r"(?:楼|教室|地点|室).{0,6}\d{2,4}|\d{2,4}室", text):
        rooms = [r for r in rows if stages[0] in _text(r)
                 and re.search(r"(?:地点|教室|会场).{0,30}\d{2,4}室", compact(r["content"]))]
        if rooms:
            return "", [_one(rooms, "地点规定")]
    # 用原文回答介质问题，不从“纸质版”额外推断“禁止提供电子副本”。
    if (re.search(r"pdf|电子版|电子稿", text) and re.search(r"提交|上交|交付", text)
            and "报告" in text and not re.search(r"时间|截止|封面|字数|几份|页数|大小", text)):
        formats = [r for r in rows if "报告" in _text(r)
                   and re.search(r"提交|上交|交付", r["content"])
                   and re.search(r"纸质|纸版|打印|电子版|电子稿|pdf", compact(r["content"]))]
        if formats:
            return "", [_one(formats, "提交形式")]
    return None
