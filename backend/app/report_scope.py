"""报告类问题的证据范围控制。只读当前用户的候选，不改变向量和原文。"""
import re
import unicodedata


class ScopeMismatch(Exception):
    """证据不足以区分所问的报告，或同时存在相反规定。"""


# 只对明确点名的对象收窄范围。“报告要求”本身不能证明它是实验要求。
_REPORT = re.compile(r"(课程设计|实验|实习|实训|开题|调研|毕业设计)的?报告")
_LAB_TITLE = re.compile(r"实验(?:指导|手册|指南|要求|须知|说明|规范|任务书)")
# 这类跨主题问题可另引评分条款，不能把评分条款当成报告本身的证据。
_ASSESSMENT = re.compile(r"迟交|逾期|扣分|总评|评分|成绩")
_COVER = re.compile(r"封面|扉页")
_PAPER = re.compile(r"纸质|纸版|纸本|打印")
_FORMAT = re.compile(r"提交(?:形式|方式|格式)|怎么交|如何提交|如何交|交什么格式")
_MEDIUM = re.compile(r"纸质|纸版|纸本|打印|电子版|电子稿|线上提交|线下提交|pdf|docx?", re.I)


def _compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).replace("课设", "课程设计")


def _types(text):
    return set(_REPORT.findall(_compact(text)))


def _source_types(row):
    title = _compact(row["document_title"])
    kinds = _types(title) | _types(row["content"])
    if _LAB_TITLE.search(title):
        kinds.add("实验")
    return kinds


def summary_comparison(query):
    return ("课程设计" in _types(query) and "中期" in query and "摘要" in query
            and re.search(r"字数|多少字|几百字|多长|篇幅", query))


def _related(query, row, requested):
    kinds = _source_types(row)
    if kinds:
        return kinds <= requested
    text = _compact(row["document_title"] + row["content"])
    if summary_comparison(query) and "中期" in text and "摘要" in row["content"]:
        return True
    if "截止" in query and "截止" in text and any(
            stage in query and stage in text for stage in ("中期", "期末")):
        return True
    # 课设资料可分散在通用的报告要求与交付清单中。
    if "课程设计" in requested and "报告" in text:
        return True
    return bool(_ASSESSMENT.search(query) and _ASSESSMENT.search(text) and "报告" not in text)


def _conflicting_paper_rules(rows):
    required = optional = False
    for row in rows:
        for clause in re.split(r"[，。；\n]", _compact(row["content"])):
            if not _PAPER.search(clause):
                continue
            if re.search(r"无需|不需|不用|不必|不交|免交|不得|禁止|不允许", clause):
                optional = True
            elif re.search(r"提交|上交|交纸|应交|须|需要|必须", clause):
                required = True
    return required and optional


def candidates(query, rows):
    """在分配模型引用编号前筛选。比较问题保留所有点名对象。"""
    text = _compact(query)
    requested = _types(text)
    submission = _PAPER.search(text) or _FORMAT.search(text)
    if not requested:
        if "报告" in text and submission and _conflicting_paper_rules(rows):
            raise ScopeMismatch("资料中的纸质提交要求不同，请指明报告类型后再提问")
        if _COVER.search(text):
            # 通用封面条款和专门的实验封面条款不能默认拼在一起。
            scopes = {frozenset(_source_types(row)) for row in rows
                      if _COVER.search(_compact(row["content"]))}
            if len(scopes) > 1:
                raise ScopeMismatch("不同资料的封面要求可能不同，请注明报告类型后再提问")
        return rows

    eligible = [row for row in rows if _related(text, row, requested)]
    # 单独比较封面时，排除同一报告的交付、截止等无关段落。
    if (len(requested) > 1 and _COVER.search(text) and not submission
            and not re.search(r"提交|截止|摘要|正文|字数|评分|格式|时间", text)):
        eligible = [r for r in eligible if _COVER.search(r["content"])]
    if len(requested) == 1 and submission and _conflicting_paper_rules(eligible):
        raise ScopeMismatch("同类报告存在不同的纸质提交规定，请核对原文和适用范围")
    return eligible


def verify(query, rows):
    """先检查实际装入上下文的段落，再对模型最终选中的引用做同样的检查。"""
    text = _compact(query)
    requested = _types(text)
    if not requested:
        return False
    evidence = {kind: [] for kind in sorted(requested)}
    for row in rows:
        if not _related(text, row, requested):
            raise ScopeMismatch("资料与所问报告不符，请核对原文")
        kinds = _source_types(row)
        # 通用报告的封面条款只补充课设一方，不得用来补齐实验一方。
        if not kinds and "课程设计" in requested and "报告" in row["document_title"] and (
                len(requested) == 1 or (_COVER.search(text) and _COVER.search(row["content"]))):
            kinds.add("课程设计")
        for kind in kinds:
            evidence[kind].append(_compact(row["content"]))
    if not all(evidence.values()):
        raise ScopeMismatch("资料未覆盖所问的报告类型，请补充相应资料或分开提问")
    # 对比时每类都须有对应条款，不能用一份的提交规定和另一份的截止日期凑齐。
    for passages in evidence.values():
        if _COVER.search(text) and not any(_COVER.search(s) for s in passages):
            raise ScopeMismatch("资料未说明所问报告的封面要求，请核对原文")
        if _PAPER.search(text) and not any(_PAPER.search(s) for s in passages):
            raise ScopeMismatch("资料未明确所问报告的纸质提交规定，请核对原文")
        if len(requested) > 1 and _FORMAT.search(text) and not any(_MEDIUM.search(s) for s in passages):
            raise ScopeMismatch("无法核实每类报告的提交形式，请补充相应资料或分开提问")
    return True
