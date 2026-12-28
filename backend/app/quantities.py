"""把证据中的唯一确定值转成可比较的量。时刻与时长分开，换算全程用有理数。"""
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
import re
from unicodedata import normalize

from .report_scope import ScopeMismatch


SCALES = {
    "时长": {"秒": 1, "分钟": 60, "小时": 3600, "天": 86400},
    "距离": {"毫米": 1, "厘米": 10, "米": 1000, "千米": 1000000, "公里": 1000000},
    "重量": {"克": 1, "千克": 1000, "公斤": 1000, "吨": 1000000},
    "容量": {"毫升": 1, "升": 1000},
    "费用": {"元": 1},
    **{unit: {unit: 1} for unit in ("字", "分", "人", "个", "册", "%", "篇", "件", "页")},
}
KINDS = {unit: kind for kind, table in SCALES.items() for unit in table}
UNITS = "|".join(sorted(KINDS, key=len, reverse=True))
NUMBER = rf"(?P<number>\d+(?:\.\d+)?)(?P<unit>{UNITS})"
STAMP = r"(?P<day>(?P<year>\d{4}年)?\d{1,2}月\d{1,2}日)?(?P<clock>\d{1,2}:\d{2})"
_VALUE = re.compile(rf"(?<![\d.+\-−负约~至—])(?:{STAMP}|{NUMBER})(?!\d|:\d|/|左右|以上|以下|以内|起步)")
_UNCERTAIN = re.compile(r"暂定|取消|改为|调整|例外|不超过|至少|最多|不低于|不得|不少于|低于|超过|约为|预计|上下|或是|原定|更正|延期|(?:早|晚)于")


def compact(text):
    return re.sub(r"\s+", "", normalize("NFKC", text))


@dataclass(frozen=True)
class Quantity:
    kind: str
    unit: str
    value: Fraction
    raw: str


def number(raw, unit):
    if len(raw) > 18:
        raise ScopeMismatch("数值过长，请核对原文")
    kind = KINDS[unit]
    return Quantity(kind, unit, Fraction(raw) * SCALES[kind][unit], raw + unit)


def timestamp(match):
    day, clock = match["day"], match["clock"]
    # 未写年份时用闰年校验月日。只有同一月日（或双方都无日期）才能互相比较。
    scope = "完整日期" if match["year"] else (day or "仅时刻")
    try:
        date = ("" if match["year"] else "2000年") + (day or "1月1日")
        stamp = datetime.strptime(date + clock, "%Y年%m月%d日%H:%M")
    except ValueError as error:
        raise ScopeMismatch("日期或时刻无效，请核对原文") from error
    seconds = stamp.toordinal() * 86400 + stamp.hour * 3600 + stamp.minute * 60
    return Quantity("时刻", scope, Fraction(seconds), (day or "") + clock)


def read(row):
    text = compact(row["content"])
    matches = list(_VALUE.finditer(text))
    if len(matches) != 1 or _UNCERTAIN.search(text) or re.search(r"\d", _VALUE.sub("", text)):
        raise ScopeMismatch("每个计算依据都需要一个明确的数值或时刻，请核对原文")
    match = matches[0]
    return timestamp(match) if match["clock"] else number(match["number"], match["unit"])


def compatible(a, b):
    if a.kind != b.kind or (a.kind == "时刻" and a.unit != b.unit):
        raise ScopeMismatch("单位无法换算，或日期缺少年份，请补充可比的依据")


def show(value, kind, unit):
    if kind == "时刻":
        kind = "时长"
    if unit not in SCALES[kind]:
        raise ScopeMismatch("无法换算为所问单位")
    result = value / SCALES[kind][unit]
    # 不把无限小数截断后当作精确值。
    if result.denominator == 1:
        return f"{result.numerator}{unit}"
    for digits in range(1, 10):
        scaled = result * 10**digits
        if scaled.denominator == 1:
            whole, decimal = divmod(abs(scaled.numerator), 10**digits)
            return f"{'-' if scaled < 0 else ''}{whole}.{decimal:0{digits}d}{unit}"
    return f"{result}{unit}"
