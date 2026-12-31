"""问答专用文档范围。标题只从当前用户的资料库解析，不接受客户端传入的 ID。"""
import re
import unicodedata
from dataclasses import dataclass

from .report_scope import ScopeMismatch

_QUOTED = re.compile(r"《([^《》]+)》")
_PREFIX = re.compile(r"^(?:请)?(?:根据|依据|按照|按|对比|比较|参照|参考)")
_SUFFIX = re.compile(r"(?:任务书|设计文档|说明书|手册|通知|指南|清单|细则|讲义|大纲|规范|计划|须知)$")
_COMPARE = re.compile(r"分别|对比|比较|差异|区别|各自")
_SPLIT = re.compile(r"以及|和|与|、|及")
_LIMIT = re.compile(r"(?:只|仅)(?:根据|依据|按照|参考|查阅|查|看|使用|用|从|读|基于)"
                    r"|仅限于?|限于|限定在|范围为|(?:根据|依据)(?=[^,。:;!?]{1,210}(?:作答|回答|回复)[,。;!?]?$)")
_STYLE = re.compile(r"(?:[一二三四五六七八九十\d]+(?:句|条|点|行|段)|中文|英文|简体中文|列表|表格|分点|编号|简短|简明|结论)")
_END = re.compile(r"(?:来|进行|为准)?(?:作答|回答|回复|解答|说明一下|分析)(?:这个问题|问题)?[吧哦呢]?$")
_UNCLEAR = "无法确定限定范围，请用《完整标题》逐一指定资料"
_AMBIGUOUS = "有多份资料符合这个名称，请用《完整标题》指定资料或区分同名资料"


def compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def _title(value):
    return re.sub(r"\.(?:md|markdown|docx|pdf|txt)$", "", compact(value).replace("《", "").replace("》", ""))


@dataclass(frozen=True)
class Scope:
    ids: tuple[int, ...]
    topic: str
    titles: tuple[str, ...]
    hints: tuple[str, ...] = ()

    def check(self, rows):
        if self.ids and {r["document_id"] for r in rows} != set(self.ids):
            raise ScopeMismatch("证据未覆盖所有指定资料，请核对标题、向量状态或分开提问")


_VERSION = re.compile(r"(?<![\d.])(?:\d{1,3}(?:\.\d+){1,3}|(?:19|20)\d\d)(?![\d.])")
_GENERIC = re.compile(r"^(?:中文|英文|系统|数据|数据库|设计|报告|课设|课程|实验|项目|论文|文档|资料|操作|使用|要求|研究|参考|开发|说明|管理|技术|接口|应用|任务|软件|学习|课程设计|操作系统|毕业设计|毕业论文|实验报告)$")


_AREA = re.compile(r"(?:^|年|全国|其中|关于|那|看|问|[，,])([\u4e00-\u9fff]{2,5}?(?:省|市|自治区|特别行政区))")


_YEAR = re.compile(r"(?<![\d.])(?:19|20)\d\d(?![\d.])|(?<!\d)\d{2}(?=年)")
_PRODUCT_ALIASES = {"postgresql": ("pg",)}
_HOLIDAY = re.compile(r"放假|调休|补班|假期|元旦|春节|清明|端午|国庆|中秋|五一|劳动节|除夕")


def _product_scope(query, names):
    """保留原词边界，区分命令、选项及复合命令的首词。"""
    raw = unicodedata.normalize("NFKC", query).lower()
    found = []
    for key, name in names.items():
        match = re.fullmatch(r"([a-z]+)(\d{1,3})([a-z_]+)", name)
        if not match:
            continue
        product, version, command = match.groups()
        labels = (product, *_PRODUCT_ALIASES.get(product, ()))
        for marker in re.finditer(r"(?<![a-z])(?:" + "|".join(labels) + r")\s*(\d{1,3})(?![\d.])", raw):
            for word in re.finditer(r"(?<![a-z_])" + command + r"(?![a-z_])", raw):
                gap = raw[marker.end():word.start()]
                # 优先绑定紧邻产品版本的命令。允许“命令 in 产品版本”。
                adjacent = word.start() >= marker.end() and not gap.strip(" 的中")
                found.append((word.start(), marker.start(), adjacent, marker[1], version, key))
    if not found:
        return []
    if len({r[1] for r in found}) > 1 and len({r[0] for r in found}) == 1:
        raise ScopeMismatch(_AMBIGUOUS)
    if any(r[2] for r in found):
        # “工具 8 命令 的 选项甲 和 选项乙”不能让同名选项扩充来源。
        # 只有紧接命令的并列词才能引入同版本的另一份手册。
        direct = {r[0] for r in found if r[2]}
        following = set()
        for pos in direct:
            chain = re.match(r"[a-z_]+(?:\s*(?:和|与|、|以及)\s*[a-z_]+)+", raw[pos:])
            if chain:
                following.update(pos+m.start() for m in re.finditer(r"[a-z_]+", chain[0]))
        found = [r for r in found if r[0] in direct | following]
    commands = sorted({r[0] for r in found})
    result = []
    for pos in commands:
        options = [r for r in found if r[0] == pos]
        nearest = min(options, key=lambda r: (not r[2], abs(pos-r[1])))[1]
        keys = {r[5] for r in options if r[1] == nearest and r[3] == r[4]}
        if len(keys) != 1:
            raise ScopeMismatch(_AMBIGUOUS)
        key, = keys
        if key not in result:
            result.append(key)
    return result


def edition_scope(text, names, query=None):
    """版本与主题分别消歧。表号后的年份是列条件，不再当作来源年份。"""
    if _QUOTED.search(text) or re.search(r"比较|对比|差异|区别", text):
        return []
    products = _product_scope(query or text, names)
    if products:
        return products
    lead = re.split(r"表\d+", text, maxsplit=1)[0]
    years = list(dict.fromkeys(m[0] for m in _YEAR.finditer(lead)
                               if not re.match(r"元|人|吨|米|字|次|%|公里|公斤|万", lead[m.end():])))
    if not years or len(years) > 5:
        return []
    if len(years) > 1 and not re.search(r"分别|各|两份|两年|每年", text):
        return []
    families = {}
    for key, name in names.items():
        m = re.search(r"((?:19|20)\d\d)年", name)
        if not m or name[:m.start()] not in text:
            continue
        family = name[:m.start()], name[m.end():]
        families.setdefault(family, []).append((key, m[1]))

    def score(label, suffix):
        hits = sum(suffix[i:i+2] in label for i in range(len(suffix)-1))
        if len(suffix) >= 2 and suffix[:2] in label:
            hits += 1
        if "节假日" in suffix and _HOLIDAY.search(label):
            hits += 2
        return hits

    def choose(label):
        scores = {f: score(label, f[1]) for f in families}
        best = max(scores.values(), default=0)
        if not best:
            return None
        winners = [f for f in scores if scores[f] == best]
        if len(winners) != 1:
            raise ScopeMismatch(_AMBIGUOUS)
        return winners[0]

    # 同年并列主题必须各自命中可区分的标题词，不能按公共的“公告”等后缀猜测。
    selected = []
    if len(years) == 1 and re.search(r"两份|同年|分别|各", text) and not re.search(r"表\d|表里|表中", text):
        first = re.split(r"[,。;?]", text)[0]
        parts = re.split(r"和|与|、|以及", first)
        if len(parts) > 1:
            for part in parts:
                label = re.sub(r"公告|报告|通知|资料|调查|情况|年报|简报", "", part)
                if family := choose(label):
                    if family not in selected:
                        selected.append(family)
            if len(selected) < 2:
                if selected and re.search(r"两份|同年", first):
                    raise ScopeMismatch(_AMBIGUOUS)
                selected.clear()
    if not selected:
        family = choose(text)
        if not family:
            return []
        selected.append(family)
    keys = []
    for year in years:
        for family in selected:
            matches = [k for k, number in families[family] if number.endswith(year)]
            if len(matches) != 1 or matches[0] in keys:
                raise ScopeMismatch(_AMBIGUOUS)
            keys.extend(matches)
    return keys


def versions(text, names):
    """版本限定只在来源位置生效。小数、原文中的修订年份和引用标题分开解析。"""
    result = []
    for match in _VERSION.finditer(text):
        value = match[0]
        head, tail = text[:match.start()], text[match.end():]
        if not (re.match(r"年?版|补丁", tail) or re.search(r"版本|(?:只|仅)(?:看|按|引|查|用)|[a-z]v?$", head)):
            continue
        if re.match(r"分钟|小时|元|米|kg|%|分|倍", tail):
            continue
        possible = [k for k, name in names.items() if value in _VERSION.findall(name)]
        # 补丁说明可以在对应主次版本手册中；若要求精确版本则不可借用。
        if not possible and value.count(".") >= 2 and not re.search(r"只|仅|限定", head):
            possible = [k for k, name in names.items() if value.rsplit(".", 1)[0] in _VERSION.findall(name)]
        named = [k for k in possible if names[k] in text]
        if named:
            possible = named
        if len(possible) != 1:
            raise ScopeMismatch("未找到唯一对应版本，请用《完整标题》指定资料")
        if possible[0] not in result:
            result.append(possible[0])
    return result


def aliases(text, titles):
    """短词须有独立称呼的边界。完整题名、机构名优先于偶然重合的前缀。"""
    found = []
    for title in titles:
        name = _title(title)
        for size in range(len(name), 1, -1):
            label = name[:size]
            if label not in text or (size < len(name) and _GENERIC.fullmatch(label)):
                continue
            if size < len(name) and size <= 3 and not (
                    re.search(r"队|馆|营|社|班|组|站|展|号|路|船|院|坊|堂|团|店|场|厅|厂", label)
                    or re.search(re.escape(label) + r"(?:和|与|跟|还是|、|以及|的|呢|哪个|谁|哪家|各|分别)", text)
                    or re.search(r"(?:和|与|跟|还是|、|以及)" + re.escape(label), text)):
                continue
            found.append((text.index(label), -size, title))
            break
    chosen = []
    end = -1
    for index, length, title in sorted(found):
        if index < end:
            if chosen and (index, length) == chosen[-1][:2]:
                raise ScopeMismatch(_AMBIGUOUS)
            continue
        chosen.append((index, length, title))
        end = index - length
    return [t for _, _, t in chosen]


def resolve(query, titles, hints=()):
    """优先完整标题。只在指明资料的位置识别简称，避免误绑问题中的普通名词。"""
    text = compact(query)
    originals = dict(titles)
    names = {key: _title(title) for key, title in originals.items()}
    ids = []
    topic = text

    def bind(label, *, required=True):
        nonlocal topic
        name = _title(label)
        exact = [k for k, v in names.items() if name and v == name]
        # “课程任务书”可指带课程名的任务书。简称存在多种解释时不猜。
        alias = name.removeprefix("课程") if name.startswith("课程") and _SUFFIX.fullmatch(name[2:]) else name
        matches = exact or [k for k, v in names.items() if len(alias) >= 2 and v.endswith(alias)]
        if len(matches) > 1:
            raise ScopeMismatch(_AMBIGUOUS)
        if not matches:
            if not required:
                return None
            raise ScopeMismatch("未找到指定资料，请核对资料库中的标题")
        if matches[0] not in ids:
            ids.append(matches[0])
        topic = topic.replace(label, "", 1)
        return matches[0]

    requested = edition_scope(text, names, query) or versions(_QUOTED.sub(" ", text), names)
    if requested and re.search(r"之外|排除|以外|不要用|(?<!分)别查|不用|不看|不要引", text):
        raise ScopeMismatch(_UNCLEAR)
    if requested and not _QUOTED.search(text):
        if re.search(r"只|仅|限定",text) and len(requested)>1 and not re.search(r"和|与|、",text):
            raise ScopeMismatch(_UNCLEAR)
        if any(v in text and key not in requested for key,v in names.items()):
            raise ScopeMismatch(_UNCLEAR)
        for key in requested:
            bind(names[key])
        if len(ids) > 5:
            raise ScopeMismatch(_UNCLEAR)
        return Scope(tuple(ids), topic, tuple(originals[i] for i in ids), hints)

    # 限定词可以在问句之后。完整名称优先于连接词拆分，不把未知名称缩成已知前缀。
    limits = []
    masked = _QUOTED.sub(lambda m: " " * len(m[0]), text)
    for match in _LIMIT.finditer(masked):
        if re.search(r"(?:不要|不能|不应|并非|不|别)$", text[:match.start()]):
            raise ScopeMismatch(_UNCLEAR)
        start = match.end()
        if masked[start:start+1] == ":":
            start += 1
        boundary = re.search(r"[,。:;!?]", masked[start:])
        label = text[start:start + boundary.start()] if boundary else text[start:]
        if match[0].endswith("用") and re.search(r"(?:若|假如|如果|假设)$", text[:match.start()]):
            continue
        if (match[0].endswith(("用", "看")) and _STYLE.match(label)
                and _title(_END.sub("", label)) not in names.values() and not _SUFFIX.search(_END.sub("", label))):
            continue
        if re.search(r"以外|之外|除外|排除", label):
            raise ScopeMismatch(_UNCLEAR)
        if _title(label) not in names.values():
            label = _END.sub("", label)
        if not label:
            raise ScopeMismatch(_UNCLEAR)
        keys = []
        while label:
            # 书名带“和”“与”时从最长的完整名称开始匹配。
            if len(keys) >= 5:
                raise ScopeMismatch("一次最多比较五份资料，请分组提问")
            cuts = [m.start() for m in _SPLIT.finditer(_QUOTED.sub(lambda m: " " * len(m[0]), label))]
            for cut in [len(label), *reversed(cuts)]:
                key = bind(label[:cut], required=False)
                if key is not None:
                    keys.append(key)
                    label = _SPLIT.sub("", label[cut:], count=1)
                    if cut in cuts and not label:
                        raise ScopeMismatch(_UNCLEAR)
                    break
            else:
                # “只看实验手册里的提交要求”仍允许标题后接属性。
                plain = _title(label)
                options = [v for v in names.values() if v and plain.startswith(v)
                           and re.match(r"(?:中|里|上|的|规定|提到|指出)", plain[len(v):])]
                if not options or cuts:
                    raise ScopeMismatch(_UNCLEAR)
                keys.append(bind(max(options, key=len)))
                break
        limits.append(set(keys))

    # 保留《课名》任务书这类完整文件名，忽略《文档》的进度计划等属性描述。
    for match in _QUOTED.finditer(text):
        label = match.group()
        tail = text[match.end():]
        title = _title(label)
        suffixes = [v[len(title):] for v in names.values()
                    if v.startswith(title) and tail.startswith(v[len(title):])]
        bind(label + max(suffixes, key=len, default=""))

    lead = re.split(r"[,。:;!?]", text, maxsplit=1)[0]
    if limits:
        if any(set(ids) != keys for keys in limits):
            raise ScopeMismatch(_UNCLEAR)
        # 已解析的显式范围不再与开头作为提问对象的资料合并。
        lead = ""
    prefix = _PREFIX.match(lead)
    head = _PREFIX.sub("", lead)
    # 书名内的“与”不参与分割；“任务书和《报告要求》”保留没有书名号的一方。
    marked = _QUOTED.sub("《》", head)
    parts = _SPLIT.split(marked) if _COMPARE.search(text) and marked not in names.values() else [marked]
    for part in parts:
        if not part or "《" in part:
            continue
        if prefix or len(parts) > 1 or re.search(r"中的|里|规定|提到|指出", part):
            if part in names.values() or _SUFFIX.search(part):
                bind(part)
                continue
            options = [v for v in names.values() if len(v) >= 2 and part.startswith(v)]
            if options:
                bind(max(options, key=len))
                continue
        label = re.match(r"^(.{2,40}?)(?:中|里|上|的|规定|要求|提到|指出)", part)
        if label and _SUFFIX.search(label[1]) and (prefix or label[1] in names.values()
                                                  or "规定" in part or "提到" in part):
            bind(label[1])
    if requested and set(requested) - set(ids):
        raise ScopeMismatch(_UNCLEAR)
    if not ids and not hints:
        # 唯一机构前缀或相同前后缀的两份资料。不能用公共短词锁定普通问题。
        institutions = [k for k,v in names.items() if len(v) >= 4 and v[:4] in text
                        and re.search(r"大学|学院|学校|研究所", v[:12])]
        if institutions and len({names[k][:4] for k in institutions}) == len(institutions):
            ids.extend(sorted(institutions, key=lambda k: text.index(names[k][:4])))
        if not ids and (m := re.search(r"两份(.{2,12}?)(.{2,10}?(?:要求|规定|通知|手册|指南|办法|说明))", text)):
            group = [k for k,v in names.items() if v.startswith(m[1]) and v.endswith(m[2])]
            if len(group) == 2:
                ids.extend(group)
    if not limits and not hints and not _QUOTED.search(text) and not (ids and prefix):
        # 文档后缀和被省略的中间修饰语，至少有两个独立锚点或四字以上唯一后缀。
        labels = []
        for key, name in names.items():
            for size in range(len(name), 3, -1):
                suffix = name[-size:]
                if suffix in text and _SUFFIX.search(suffix) and not _GENERIC.fullmatch(suffix):
                    if sum(v.endswith(suffix) for v in names.values()) == 1:
                        labels.append((text.index(suffix), key))
                    break
            if _SUFFIX.search(name) and len(name) > 5:
                suffix = _SUFFIX.search(name)[0]
                alias = name[:3] + suffix
                if alias in text and len([v for v in names.values() if v.startswith(name[:3]) and v.endswith(suffix)]) == 1:
                    labels.append((text.index(alias), key))
        for _, key in sorted(labels):
            if key not in ids:
                ids.append(key)
        if len(ids) == 1 and re.search(r"各是|各自|分别", text):
            # 两个子问题只有一个弱机构提示时，保留全库候选，不能误锁一方。
            if not labels and not any(v in text for v in names.values()) and re.search(r"[与和,][a-z]{2,}", text):
                ids.clear()
    if not ids and not hints and not limits and re.search(r"和|与|都|各|分别|笔记.+笔记", text):
        # “部署笔记”一类非正式称呼，仅当多个独立文档线索均有唯一映射时使用。
        references = []
        for m in re.finditer(r"([\u3400-\u9fff]{2,8}?)(笔记|文档|分析|指南|手册)", text):
            phrase = m[1].split("和")[-1].split("与")[-1]
            if len(phrase) < 2:
                continue
            options = [k for k,v in names.items() if phrase + m[2] in v]
            if not options and m[2] in ("笔记","文档") and not _GENERIC.fullmatch(phrase):
                options = [k for k,v in names.items() if phrase in v and (m[2]=="笔记" or m[2] in v)]
            if len(options) == 1 and options[0] not in references:
                references.append(options[0])
        if len(references) == 2:
            ids.extend(references)
    # “资料简称 + 版次”须为本人文档唯一的标题前缀，不能用通用词锁定来源。
    if not ids and not hints and not limits and not _QUOTED.search(text) and not _COMPARE.search(text):
        edition = re.match(r"^([\u3400-\u9fff]{4,24}?)(?:的)?(?=第[一二三四五六七八九十\d]+版|首版|初版|最初那版|刚开始那版)", text)
        if edition and not _GENERIC.fullmatch(edition[1]):
            matches = [k for k, name in names.items() if name.startswith(edition[1])]
            if len(matches) > 1:
                raise ScopeMismatch(_AMBIGUOUS)
            if matches:
                ids.append(matches[0])
                topic = text[edition.end():]
    if hints:
        if ids:
            raise ScopeMismatch(_UNCLEAR)
        for hint in hints:
            if compact(hint) not in text:
                raise ScopeMismatch(_UNCLEAR)
            bind(compact(hint))
    if len(ids) > 5:
        raise ScopeMismatch("一次最多比较五份资料，请分组提问")
    return Scope(tuple(ids), topic.strip("，,。?"), tuple(originals[i] for i in ids), hints)


def keywords(text):
    """取题干中的字词。限制 SQL 每次打分的项数，不把相似度改写成混合分。"""
    text = re.sub(r"根据|按照|分别|对比|资料|请问|什么|多少|要求|应该|需要|哪个|哪些|如何|是否", " ", text)
    terms = []
    for word in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text):
        if word.isascii():
            terms.append(word)
        else:
            terms.extend(word[i:i+2] for i in range(len(word)-1))
    return list(dict.fromkeys(terms))[:18]


def interleave(groups, limit):
    """按文档轮流分配上下文，避免一份资料独占前 K 项。"""
    rows = []
    for pos in range(limit):
        for group in groups:
            if pos < len(group):
                rows.append(group[pos])
                if len(rows) == limit:
                    return rows
    return rows


def _media(text):
    return {kind for kind, pattern in (("audio", "录音|音频"), ("video", "录像|视频"))
            if re.search(pattern, text)}


def guard(query, rows, *, scoped=False, compare=False):
    """先保留限定条件，再判断不同文档是否给出了互不相同的数值。"""
    text = compact(query)
    regions = {m[1] for m in _AREA.finditer(text) if not m[1].endswith(("城市", "跨省", "跨市", "全省", "全市"))}
    # 无行政后缀的地名也可能直接修饰统计对象。不能拿全国值代替。
    if match := re.match(r"^(?:\d{2,4}年)?([\u4e00-\u9fff]{2,4}?)居民人均", text):
        if match[1] not in {"全国", "全体", "城乡", "农村", "城镇", "全国农村", "全国城镇"}:
            regions.add(match[1])
    if rows and all(r.get("_table") for r in rows):
        # 标题、分组与数值行须整体留存。具体地区须能在行名或分组中复核。
        labels = [compact(r["content"]).split("|")[0] for r in rows if r["_table"] in ("data", "group")]
        if not all(any(area.rstrip("省市") in label for label in labels) for area in regions):
            return []
        return rows
    if len(regions) == 1 and re.search(r"多少|占比|几[万人吨元户]|产量|面积|里程|收入", text):
        region = next(iter(regions))
        rows = [r for r in rows if region.rstrip("省市") in compact(r["content"])]
    if re.search(r"多少|占比|几成|平均", text) and not re.search(r"以及|和|与|、|分别|表", text):
        for pair in (("城镇居民", "农村居民"), ("本地农民工", "外出农民工"), ("男性", "女性")):
            target = [word for word in pair if word in text]
            if len(target) == 1:
                rows = [r for r in rows if target[0] in compact(r["content"]) or
                        ("|" in r["content"] and not re.search(r"\d", r["content"]))]
    # 光有数字行不能证明列义或单位。未指明表格时优先带完整口径的叙述。
    if not re.search(r"表|列|行", text) and re.search(r"占比|增速|增长多少|中位数|多少(?:元|万人|万吨|千公顷)", text):
        rows = [r for r in rows if not (re.search(r"\|\s*[-+]?\d+(?:\.\d+)?\s*(?:\||$)", r["content"])
                                      and not r.get("_table"))]
    # 即使同时问金额和增速，也不能用未标明分组的统计段落。
    population = {term for term in ("农村居民", "城镇居民", "全国居民") if term in text}
    if len(population) == 1 and re.search(r"多少元|名义增速|实际增速", text):
        target, = population
        rows = [r for r in rows if target in compact(r["content"])]
    if "中位数" in text and not re.search(r"平均|均值|分别|以及|和|与|、", text):
        rows = [r for r in rows if "中位数" in r["content"]]
    # 单一媒体只允许其对应条款。
    wanted = _media(text)
    if len(wanted) == 1:
        def relevant(row):
            media = _media(row["content"]) or _media(row.get("document_title", ""))
            return not media or bool(media & wanted)
        rows = [row for row in rows if relevant(row)]
    # 限定到某份资料后，不能用另一阶段的相似数字回答。正文直接提及所问阶段时仍可核对。
    if scoped:
        stages = {stage for stage in ("中期", "期末") if stage in text}
        if len(stages) == 1:
            wanted = next(iter(stages))
            other = "期末" if wanted == "中期" else "中期"
            rows = [r for r in rows if other not in r["document_title"] + r["content"]
                    or wanted in r["document_title"] + r["content"]]
    multi_count = re.search(r"分别|各自|各需|各要", text)
    if not multi_count and re.search(r"外文|外语|英文", text) and "文献" in text and re.search(r"几篇|多少|数量|篇数", text):
        rows = [r for r in rows if re.search(r"(?:外文|外语|英文)[^。；\n]{0,20}\d+\s*篇", r["content"])]
    if scoped and not multi_count and "参考文献" in text and re.search(r"几篇|多少|数量", text):
        rows = [r for r in rows if "文献" in r["content"] and re.search(r"\d+\s*篇", r["content"])]
    if scoped and re.search(r"提交|上传", text) and re.search(r"平台|仓库", text):
        # 平台网址、工具名列表本身不能证明在哪里提交，要有提交或上传条款。
        rows = [r for r in rows if re.search(r"提交|上传|推送", r["content"])]
    if not scoped and not _COMPARE.search(text):
        # 口语问题可能没有标题用词。只有全部候选均属同一年度系列时，
        # 才可在候选内按显式年份缩小范围，缺失或同年重名仍要求澄清。
        year = re.match(r"^((?:19|20)?\d\d)年", text)
        if year and len(_YEAR.findall(text)) == 1 and rows:
            titles = [compact(r.get("document_title", "")) for r in rows]
            if (all(re.match(r"^(?:19|20)\d\d年", t) for t in titles)
                    and len({t[4:] for t in titles}) == 1):
                rows = [r for r, t in zip(rows, titles) if t[:4].endswith(year[1])]
                if len({r.get("document_id") for r in rows}) != 1:
                    raise ScopeMismatch(_AMBIGUOUS)
        families = {}
        for row in rows:
            title = compact(row.get("document_title", ""))
            if _VERSION.search(title):
                family = _VERSION.sub("#",title)
                if families.setdefault(family,title) != title:
                    raise ScopeMismatch("同时找到同名资料的多个版本，请指定年份或版本号")
    if scoped or compare or _COMPARE.search(text):
        return rows
    if "截止" in text and not re.search(r"中期|期末|答辩|实验|报告", text):
        _conflicts(rows, r"(?:材料|上传)[^。；\n]{0,12}截止[^。；\n]{0,8}?(\d+月\d+日(?:\d+:\d+)?)", "截止时间")
    if "参考文献" in text and re.search(r"几篇|多少|数量", text):
        _conflicts(rows, r"参考文献[^\d。；\n]{0,12}(\d+篇)", "参考文献数量")
    return rows


def _conflicts(rows, pattern, subject):
    values = {value for row in rows for value in re.findall(pattern, compact(row["content"]))}
    if len(values) > 1:
        raise ScopeMismatch(f"候选原文中的{subject}不同，请指定资料标题或阶段后再提问")
