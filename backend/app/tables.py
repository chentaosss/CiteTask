"""按连续原文识别数值表，列名、单位、分组和数据行共同构成证据。"""
import re

from .document_scope import compact

MAX_ROWS = 2048
_REQUEST = re.compile(r"表(?:格|\d+|里|中)")
_GROUP = re.compile(r"农村居民|城镇居民|全国居民|男性|女性|本地农民工|外出农民工|[\u4e00-\u9fff]{2,4}地区")
_PREFIX = re.compile(r"^(?:\([一二三四五六七八九十\d]+\)|[一二三四五六七八九十\d]+[、.]|其中:)")
_VALUE = re.compile(r"[-+]?\d+(?:\.\d+)?")
_YEAR = re.compile(r"(?:19|20)\d\d年")


def normalize(s):
    return re.sub(r"(?<=\d)[至到—–~](?=\d)", "-", compact(s))


def requested(text):
    return (_REQUEST.search(text) and re.search(r"多少|几元|百分之几|单位|数值|数据是", text)
            and not re.search(r"原因|为什么|含义|解释|合计|比较|相差|最高|最低|换算|是否|怎么算", text))


def locate(query, rows):
    """跳过断行、非数值行和跨表匹配。返回空表示不能唯一确认。"""
    text = normalize(query)
    number = re.search(r"表(\d+)", text)
    wanted = set(_GROUP.findall(text))
    matches = []
    prev = None
    heading = unit = group = None
    headers = []
    for row in rows:
        key = row["document_id"], row["position"]
        if prev != key:
            heading = unit = group = None
            headers = []
        prev = key[0], key[1]+1
        body = normalize(row["content"])
        if "|" not in body:
            if body.startswith("单位:") and not headers:
                unit = row
            else:
                heading = row if re.match(r"表\d+", body) else None
                unit = None
            headers, group = [], None
            continue
        if number and (not heading or not re.match(r"表\s*"+number[1]+r"(?!\d)", heading["content"].strip())):
            continue
        cells = body.split("|")
        name = _PREFIX.sub("", cells[0])
        if not any(cells[1:]):
            if name and (_GROUP.search(name) or cells[0].startswith("(")):
                group = row
            continue
        if not any(_VALUE.fullmatch(v) for v in cells[1:]):
            if any(re.search(r"\d", v) and not _YEAR.fullmatch(v) for v in cells[1:]):
                continue
            if all(re.fullmatch(r"\([^()]+\)", v) for v in cells) and len(headers) == 1:
                headers.append(row)
            else:
                headers, group = [row], None
            continue
        if _PREFIX.match(cells[0]) and cells[0].startswith("("):
            group = row
        if not headers or len(name) < 2 or name not in text:
            continue
        # 带数值的分组行本身也是小计。问句还指定了下一级指标时，
        # 即使明细向量缺失，也绝不以小计代替。
        if row is group:
            tail = text.partition(name)[2]
            if not re.match(r"^的?(?:总量|总计|小计|绝对量|名义增速|实际增速|增速|为多少|是多少|多少)", tail):
                continue
        parent = normalize(group["content"]).split("|")[0] if group else ""
        if not wanted <= set(_GROUP.findall(parent + name)):
            continue
        if group and group != row and not wanted and _GROUP.search(parent):
            continue
        evidence = []
        if unit:
            evidence.append(dict(unit, _table="unit"))
        evidence.extend(dict(h, _table="header") for h in headers)
        if group and group != row:
            evidence.append(dict(group, _table="group"))
        evidence.append(dict(row, _table="data"))
        matches.append(evidence)
    return matches[0] if len(matches) == 1 else []


def answer(query, selected):
    rows = [r for r in selected if r.get("_table")]
    text = normalize(query)
    if not rows or not requested(text):
        return None
    headers = [normalize(r["content"]).split("|") for r in rows[:-1] if r["_table"] in ("header", True)]
    if len(headers) not in (1, 2) or rows[-1]["_table"] not in ("data", True):
        return None
    cells = normalize(rows[-1]["content"]).split("|")
    subject = _PREFIX.sub("", cells[0])
    labels, values = headers[0][1:], cells[1:]
    if not subject or subject not in text or not labels or len(labels) != len(values):
        return None
    if len(headers) == 2:
        if len(headers[1]) != len(labels):
            return None
        labels = [a+b for a,b in zip(labels, headers[1])]
    if len(labels) != len(set(labels)) or not all(_VALUE.fullmatch(v) for v in values):
        return None
    group = next((_PREFIX.sub("", compact(r["content"]).split("|")[0])
                  for r in rows if r["_table"] == "group"), "")
    if group:
        subject = group + "中，" + subject
    units = next((compact(r["content"])[3:].split("、") for r in rows if r["_table"] == "unit"), [])
    facts = []
    if any(_YEAR.fullmatch(label) for label in labels):
        if not all(_YEAR.fullmatch(label) or label in ("增速", "增长率") for label in labels):
            return None
        years = re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", re.split(r"表\d+", text)[-1])
        if not years or not units or any(not u for u in units) or not set(y+"年" for y in years) <= set(labels):
            return None
        if len(units) > 1 and not (len(units) == 2 and units[1] == "%" and labels[-1] in ("增速", "增长率")):
            return None
        for label, value in zip(labels, values):
            if label[:-1] in years and _YEAR.fullmatch(label):
                facts.append(label+"为"+value+units[0])
            elif label in ("增速", "增长率") and label in text and units[-1] == "%":
                facts.append(label+"为"+value+"%")
    else:
        if units:
            return None
        for label, value in zip(labels, values):
            field = re.fullmatch(r"([^()]+)\(([^()]+)\)", label)
            if not field:
                return None
            name, unit = field.groups()
            if (name in text or ("绝对量" == name and unit in text)
                    or ("增长" in name and re.search(r"增速|增长", text))):
                facts.append(name + "为" + value + unit)
    asked = set(re.findall(r"(?:多少|几)(万元|元|万人|人|万吨|吨|公里|千米|米|千公顷|公顷|公斤|千克|户|万户)", text))
    if any(not any(fact.endswith(u) and fact[-len(u)-1].isdigit() for fact in facts) for u in asked):
        return None
    if ("百分之" in text or "增速" in text) and not any(f.endswith("%") for f in facts):
        return None
    if not facts or any(word in text and word not in "".join(facts)
                        for word in ("名义", "实际", "万元", "万人", "公斤", "百分点")):
        return None
    connector = "，" if _YEAR.fullmatch(labels[0]) else "的"
    return subject + connector + "，".join(facts) + "。", rows, "derived"
