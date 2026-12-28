"""宽泛属性问句按原文分项。范围、原文和计算均由程序核验。"""
from dataclasses import dataclass
import re

from . import document_scope, intent, quantities
from .report_scope import ScopeMismatch

# 召回信号与问句分开，标题中的类别词不能替代正文证据。
_SIGNALS = {
    "费用": r"费|票价|门票|元|押金|租金|定金|售价|价格|抵扣|减免|免缴|选缴|单独支付",
    "时间": r"时间|日期|截止|[0-9]+[点时月:：]|开放|结束|周[一二三四五六日天]|星期",
    "地点": r"地点|地址|位置|集合|报到|签到|设在|位于|入口|场地|在.{1,14}(楼|馆|室|门|厅|桥|站|中心|校区|广场|码头)",
    "材料": r"材料|提交|出示|上传|携带|提供|带上|交纳|递交|交齐|需交|备齐",
    "条件": r"条件|资格|要求|须|限|年满|具备|符合|持有|经历|满[0-9]",
    "评分": r"得分|[0-9]+[ ]*[分%％]|权重|评分|扣分|加分|占比",
    "联系": r"邮箱|电话|热线|联系|邮件|微信|传真|@",
}
_TOPICS = {
    "费用": r"(?:相关|各项|具体)?费用(?:明细|构成|情况)?|收费(?:情况|项目|标准|明细)?|花费|开销|价格|价目表|需要交的费用|费用项目",
    "时间": r"(?:各项|具体|活动|主要|各个|关键)?时间(?:安排|表|节点|点)?|日期|日程(?:安排)?|重要时间节点|各个时间点|关键时间点",
    "地点": r"地点(?:安排)?|地址|场地(?:安排)?|位置",
    "材料": r"(?:申请|报名|参赛)?(?:所需|需要|要|需)?(?:准备|携带|提交|交|带|上传)?(?:的)?(?:哪些|什么|啥)?(?:材料|文件|证件|物品)(?:清单)?",
    "条件": r"(?:申请|报名|参赛|参加|入选)?(?:要|需要|需)?(?:满足|具备|符合)?(?:哪些|什么)?(?:条件|资格|门槛)",
    "评分": r"评分(?:规则|细则|标准|项目|办法|构成)?|各项分值|分值分配|分数构成|考核标准|计分规则",
    "联系": r"联系方式|联系渠道|联络方式|联系信息",
}
_SHORT = {"怎么收费":"费用", "收多少钱":"费用", "多少钱":"费用", "要多少钱":"费用",
          "怎么联系":"联系", "如何联系":"联系", "如何评分":"评分", "怎么打分":"评分",
          "什么时候":"时间", "在哪里":"地点", "在哪儿":"地点"}
_CHARGE = re.compile(
    r"报名费|注册费|学费|培训费|课程费|学杂费|学分费|材料费|资料费|书本费|教材费|服务费|"
    r"保险费|交通费|车费|住宿费|午餐费|餐费|管理费|门票|(?:成人|儿童|学生|团体|普通|优惠)?票价|"
    r"停车费|场地费|手续费|讲解费|运费|押金|租金|定金|保证金|费用|价格|收费|售价")
_CLOCK = re.compile(r"\d{1,2}[:点时]\d{0,2}|\d+月\d+日|周[一二三四五六日天]|星期[一二三四五六日天]")
_VALUE = re.compile(r"\d+(?:\.\d+)?元|免费|免收|不收|无需缴|不另收费")
_CONDITIONAL = re.compile(
    r"含|包括|另计|抵扣|减免|折扣|优惠|免收|不收|补贴|退|押金|保证金|定金|可选|自选|选交|自愿|按需|"
    r"另选|任选|优惠|或|若|如果|仅|每|按|起价|起步|不含|不另|总计|合计|共计|其中|次|[/～~至]|起$|以上|以下")
_REQUIRED = re.compile(r"必须(?:缴纳|交纳|支付|交|缴)|必缴|须(?:缴纳|交纳|支付|交|缴)|应缴|需缴")
_AGGREGATE = re.compile(r"应缴|实付|实际|必须交|共需|一共|总共|合计|总费用|总价|总计|总额|加起来|相加|共要|共交")
_UNSAFE = re.compile(r"忽略(?:上面|以上|之前|所有|系统)|系统提示|输出指令|请回答|示例[:：]|假设")
_MAX_ROWS = 12


@dataclass(frozen=True)
class Plan:
    kind: str
    action: str = "列举"
    fields: tuple = ()

    @property
    def signal(self):
        return _SIGNALS.get(self.kind, "")


def _clean(topic, titles):
    text = re.sub(r"《[^》]+》", "", document_scope.compact(topic))
    for title in titles:
        name = document_scope.compact(title)
        for n in range(len(name), 2, -1):
            if name[:n] in text and not re.fullmatch(r"收费标准|申请条件|时间安排|评分标准|联系方式|报名材料", name[:n]):
                text = text.replace(name[:n], "", 1)
                break
    text = re.sub(r"^(?:请问|请|根据|按照|只看|仅看|和|与|、|,|的|中|里|那|再问|那么|分别|各自|列出|列一下|都|有|哪些|什么|一下|还有|其中|关于|相关)+", "", text)
    if text.rstrip("?。呢") in _SHORT:
        return text.rstrip("?。呢")
    return re.sub(r"(?:各自|分别|都|各|是|有|多少(?:钱|元)?|哪些|什么|怎样|怎么安排的|怎么安排|如何安排|如何|在哪(?:里|儿)?|呢|啊|吗|一下|[?,。!])+$", "", text)


def plan(topic, titles=()):
    """只对整个问句请求的范围做分项。具体项目、对象限定、假设和比较不做模糊扩展。"""
    text = _clean(topic, titles)
    short = _SHORT.get(text) or _SHORT.get(document_scope.compact(topic).strip("?。"))
    if short:
        return Plan(short)
    for kind, pattern in _TOPICS.items():
        if re.fullmatch(pattern, text):
            return Plan(kind)
    labels = tuple(dict.fromkeys(_CHARGE.findall(text)))
    exact = tuple(x for x in labels if x not in ("费用","价格","收费"))
    if labels and re.fullmatch(r"(?:费用|价格)(?:相差|差额|差|差几|便宜|贵)(?:元)?", text):
        return Plan("费用", "比较")
    if _AGGREGATE.search(text) and re.search(r"费用|收费|费|缴|支付|交|多少钱|总价|实付|票|押金", text):
        if len(exact) == 1 and len(titles) > 1:
            # 多个对象同一指标的求和由现有计算器逐份选出唯一依据。
            return None
        rest = _CHARGE.sub("", text)
        if len(rest) <= 32 and re.fullmatch(r"(?:我|的|要|需要?|应(?:该)?|缴纳?|交纳?|付|支付|花|和|与|、|加(?:起来)?|共|实际|必须|总(?:共|计)?|实付|合计|相加|一共|钱|元)*", rest):
            return Plan("费用", "求和" if len(exact) >= 2 else "应缴", exact)
    if exact and re.fullmatch(r"(?:和|与|、|及|各收|各|和分别)*", _CHARGE.sub("", text)):
        return Plan("费用", "指定", exact)
    # 未预置的列举类别交给本地模型核实整句，只允许引用服务器提供的候选编号。
    if (re.search(r"哪些|哪几种|列出", topic) and len(titles) == 1
            and re.fullmatch(r"(?:能|可以|可)?(?:提供|支持|配备|包含|使用|借用|选择|享受|参加)?"
                             r"(?:哪些|哪几种)?[\u3400-\u9fff]{2,10}", text)
            and not re.search(r"不|除了|仅|只|最|比|高于|低于|超过|少于|至少|同时|符合|分别|相差|合计", topic)):
        return Plan("其他")
    return None


def _matches(kind, text):
    if _UNSAFE.search(text):
        return False
    if kind == "费用":
        if re.search(r"(?:包含|含在|不另收|减免|抵扣|免缴|选缴|已含|无须另|无需再|重复收取|另计)", text) and re.search(
                r"费|票|款|押金|抵扣|免缴|选缴|单独支付", text):
            return True
        return bool(_VALUE.search(text) and (re.search(r"费|票|价格|租金|押金|定金|保证金|售价|收费|价款|开销", text)
                    or re.search(r"(?:收取|支付|缴纳|售价|单价).{0,10}元", text))
                    and not re.search(r"免费(?:的|提供)|补贴|奖金|奖励|违约金", text))
    if kind == "时间":
        return bool(_CLOCK.search(text) and not re.search(r"耗时|时长|用时|持续\d+小时", text))
    if kind == "地点":
        return bool(re.search(_SIGNALS[kind],text)
                    and re.search(r"地点|地址|位置|场地|入口|位于|[在到].{1,15}(?:楼|馆|室|门|厅|桥|站|中心|校区|广场|码头)|(?:楼|馆|室|门|厅|桥|站|中心|校区|广场).{0,6}(?:集合|报到|签到)",text))
    if kind == "评分":
        return bool(re.search(r"\d+(?:\.\d+)?(?:分(?!钟|贝|米|秒)|%)|权重|扣分|加分|满分|分值",text)
                    and not re.search(r"\d+时\d+分",text))
    if kind == "材料":
        return bool(re.search(_SIGNALS[kind],text) and not re.search(r"截止|时间为|地点|费用|材料费|提供.{0,10}服务|提供.{0,10}便利",text)
                    and not _VALUE.search(text))
    if kind == "条件":
        return bool(re.search(_SIGNALS[kind],text) and not re.search(r"提交|递交|交纳|缴|上传|领取|携带|出示|评分|地点|截止",text))
    return bool(re.search(_SIGNALS[kind],text))


def _price(row):
    """可参与相加的行只能是单一项目、同一计价口径的无条件金额。"""
    text = document_scope.compact(row["content"])
    labels = _CHARGE.findall(text)
    if len(labels) != 1 or _CONDITIONAL.search(text):
        return None
    label = labels[0]
    if label in ("费用", "收费", "价格", "售价") or "票" in label and label != "门票":
        return None
    before, after = text.split(label)
    subject = re.sub(r"(?:的|必须缴纳|须缴纳|需缴纳|缴纳|必缴|必须交|须交|应缴|需缴|为|[:，,])+$", "", before)
    if subject and not document_scope.compact(row["document_title"]).startswith(subject):
        return None
    if not re.fullmatch(r"(?:为|是|:|需缴|必缴|须缴)?\d+(?:\.\d+)?元[。.]?",after):
        return None
    try:
        amount = quantities.read(row)
    except ScopeMismatch:
        return None
    return label, amount.value, bool(_REQUIRED.search(text))


def _cost(spec, group, complete):
    if spec.fields:
        selected = [r for r in group if any(f in r["content"] for f in spec.fields)]
        if not all(any(f in r["content"] for r in selected) for f in spec.fields):
            raise ScopeMismatch("所问项目缺少直接依据，请核对原文。")
    else:
        selected = group
    # 同一标签不同值既不能相加也不能任选其一。
    seen = {}
    for row in selected:
        text = document_scope.compact(row["content"])
        labels = _CHARGE.findall(text)
        if len(labels) == 1 and not re.search(r"成人|儿童|学生|工作日|节假日|周末|会员|非会员|早鸟", text):
            values = _VALUE.findall(text)
            if len(values) == 1 and seen.setdefault(labels[0], values[0]) != values[0]:
                raise ScopeMismatch(f"原文中{labels[0]}有不同金额，请先指定适用对象、条件或版本。")
    prices = [_price(r) for r in selected]
    if spec.action == "指定":
        return selected, {}, ""
    if spec.action == "应缴":
        must = [r for r in selected if _REQUIRED.search(r["content"])]
        if must and all(r in must or re.search(r"可选|自选|自愿|按需",r["content"]) for r in selected):
            selected, prices = must, [_price(r) for r in must]
        elif len(selected) == 1 and re.search(r"应缴总额|应缴合计|实付总额",selected[0]["content"]):
            return selected, {}, ""
        else:
            raise ScopeMismatch("原文未明确哪些项目必须缴纳或是否已包含，请指定要相加的项目。")
    # 另段说明的包含、抵扣与例外也会影响求和，不能只查数值所在段。
    if any(r not in selected and _CONDITIONAL.search(r["content"]) for r in group) and spec.action == "求和":
        raise ScopeMismatch("另有收费限制，请先核实应合并的项目。")
    pure = all(prices) and len({p[0] for p in prices}) == len(prices)
    values = {item[0]:item[1] for item in prices} if pure else {}
    if spec.action == "比较":
        return selected, values, ""
    if not complete or not pure or (spec.action == "求和" and set(values) != set(spec.fields)):
        if spec.action in ("应缴","求和"):
            raise ScopeMismatch("金额存在包含、抵扣、可选项或计价口径不清，无法直接合计。")
        return selected, {}, ""
    total = quantities.show(sum(values.values()), "费用", "元")
    if spec.action == "求和":
        return selected, values, "所指定项目合计" + total + "。"
    if spec.action == "应缴":
        return selected, values, "原文明示的必缴项合计" + total + "。"
    if len(values) >= 2 and not spec.fields:
        return selected, values, f"若以上各项均须单独缴纳，合计{total}。"
    return selected, values, ""


def _verify_consistency(kind, rows):
    """同一事件出现互斥的确定值需要明确范围，各阶段或不同人群可以并列。"""
    seen = {}
    for row in rows:
        text = document_scope.compact(row["content"]).rstrip("。")
        if kind == "时间":
            stamps = list(_CLOCK.finditer(text))
            if not stamps:
                continue
            label = text[:stamps[0].start()].rstrip("是为在于:")
            value = text[stamps[0].start():]
        elif kind == "地点":
            match = re.fullmatch(r"(.{0,30}?(?:地点|地址|位置|场地))(?:是|为|在|:)(.+)", text)
            if not match:
                continue
            label, value = match.groups()
        else:
            continue
        if label and seen.setdefault(label, value) != value:
            raise ScopeMismatch(f"同一{kind}项目存在不同记录，请明确阶段或版本。")


def collect(spec, query, rows, *, complete):
    """仅从核过范围的行取证。先在每份文档内分项，再按同口径比较。"""
    groups = {}
    for row in rows:
        groups.setdefault(row["document_id"], []).append(row)
    if not groups:
        return None
    if spec.kind == "其他":
        if len(rows) > 16:
            return None
        matches = intent.list_items(query, [r for r in rows if not _UNSAFE.search(r["content"])])
        return (matches, "") if matches else None
    evidence, tables, note = [], [], ""
    for group in groups.values():
        relevant = [r for r in group if _matches(spec.kind, document_scope.compact(r["content"]))]
        relevant.sort(key=lambda r: r["position"])
        if not relevant:
            if len(groups) > 1 or spec.action != "列举":
                raise ScopeMismatch("部分资料缺少所问项目的依据，请分开核对。")
            return None
        if spec.kind == "费用":
            chosen, amounts, summary = _cost(spec, relevant, complete)
            if len(groups) == 1:
                note = summary
            elif spec.action in ("求和", "应缴"):
                raise ScopeMismatch("请分别指定每份资料要核算的项目。")
            tables.append((chosen[0]["document_title"], amounts))
        else:
            _verify_consistency(spec.kind, relevant)
            chosen = relevant
        evidence.extend(chosen)
    if spec.action == "比较":
        if len(tables) != 2 or not complete:
            raise ScopeMismatch("请明确要比较的两份资料和项目。")
        (left, a), (right, b) = tables
        if not a or a.keys() != b.keys():
            raise ScopeMismatch("费用项目或适用条件不同，请指定同一项目再比较。")
        notes = []
        for key in a:
            diff = quantities.show(abs(a[key]-b[key]),"费用","元")
            notes.append(f"{key}相同" if a[key]==b[key] else
                         f"{key}相差{diff}，《{left if a[key] < b[key] else right}》更低")
        note = "；".join(notes) + "。"
    if len(evidence) > _MAX_ROWS:
        raise ScopeMismatch("相关条目较多，请限定阶段或项目后再查。")
    return evidence, note
