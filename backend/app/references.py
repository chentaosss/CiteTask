"""在已核实的历史引用间定位对象。选择结果只用于限定下一轮检索。"""
from dataclasses import dataclass
import re

from . import intent, quantities
from .report_scope import ScopeMismatch


AMBIGUOUS = "请明确要追问的对象或资料名称。"
RETURN = re.compile(r"回到|回过头|回头|重新说|之前|最开始|最早提到|前面提到|最初|一开始|上次|先前|刚才|前面那")
OTHER = re.compile(r"(?:另(?:外)?(?:一|那)?|剩下(?:的)?(?:那|一)?|上一)(?:个|家|队|组|份|场|条|项|种|班|本|位|艘|所)")
ORDINAL = re.compile(r"前者|后者|第([一二三四五1-5])(?:个|家|队|组|份|场|条|项|种|班|本|位|艘|所)|前一个|后一个")
PAIR = re.compile(r"两者|二者|两家|两队|两组|两场|两份|两个|这俩|双方|它们|这两|那两|这二")
RANK = re.compile(
    r"(?:(?:更|较|最|比较|相对)?(便宜|贵|早|晚|长|短|高|低|重|轻)|"
    r"(花钱少|花钱多|花费少|花费多|更省钱|更划算|先出发|先发车|先开课|先开场|后出发|后发车|后开课|后开场))"
    r"(?:的|那)(?:那)?(?:一)?(?:个|家|项|种|组|场|条|份|队|班|本|位|艘|所)"
)
METRIC = re.compile(r"学费|报名费|押金|车费|票价|门票|材料费|住宿费|价格|费用|花费|"
                    r"开课|发车|出发|截止|开场|结束|闭馆|入场|签到|到达|开始|"
                    r"时长|用时|耗时|路程|距离|重量|净重|容量")
KINDS = {"时刻": "早晚", "时长": "长短", "距离": "长短", "重量": "轻重",
         "费用": "便宜贵高低", "容量": "高低"}
NOUNS = {"馆": "馆", "队": "队", "社团": "社", "社": "社", "班": "班", "学堂": "学堂",
         "讲座": "讲座", "活动": "活动", "课程": "课程", "展览": "展", "营": "营", "船": "船"}


@dataclass(frozen=True)
class Subject:
    title: str
    name: str = ""


def _label(question, row):
    """同一文件内的对象须同时出现在用户问句和原文开头。"""
    content = row["content"].lstrip()
    if len(content) >= 2 and content[:2] == row["document_title"][:2]:
        return ""
    for length in range(min(24, len(content)), 1, -1):
        prefix = content[:length].rstrip("的")
        if (len(prefix) >= 2 and prefix in question and prefix not in row["document_title"]
                and (METRIC.match(content[len(prefix):]) or re.match(
                    r"^(?:的|在|是|为|有|需|要|可|每|由|于|借|归还|还到|租|[：:，,\s])", content[len(prefix):]))
                and not re.search(r"的|在|是|为|有|需|要|可以|规定", prefix)):
            return prefix
    return ""


def subjects(turn):
    """由引用重建对象顺序。同一文件的两个设备可以分别成为对象。"""
    question = re.sub(r"《[^》]+》", "", turn.question)
    if len(turn.titles) > 1 and all(f"《{title}》" in turn.question for title in turn.titles):
        return [Subject(title) for title in sorted(turn.titles, key=turn.question.index)]
    result = []
    for row in turn.rows:
        title = row["document_title"]
        name = _label(question, row)
        if not name or any(r is not row and r["document_title"] == title and
                           name in r["content"] and not r["content"].startswith(name) for r in turn.rows):
            name = ""
        obj = Subject(title, name)
        if obj not in result:
            result.append(obj)
    if len(result) > 1 and len(turn.titles) == 1 and any(not obj.name for obj in result):
        return [Subject(turn.titles[0])]

    def order(obj):
        name = obj.name or obj.title
        for length in range(len(name), 1, -1):
            if name[:length] in turn.question:
                return turn.question.index(name[:length])
        return len(turn.question)
    return sorted(result, key=order)


def _rank_word(ref):
    if ref[1]:
        return ref[1]
    word = ref[2]
    if word.startswith("先"):
        return "早"
    if word.startswith("后"):
        return "晚"
    return "便宜" if word.endswith(("少", "省钱", "划算")) else "贵"


def _rank_rows(turn, word, metric):
    """要求同一指标、不同对象、可比单位。平局由上层请求澄清。"""
    objects = subjects(turn)
    if len(objects) < 2:
        return None
    values = []
    for obj in objects:
        rows = [r for r in turn.rows if r["document_title"] == obj.title and
                (not obj.name or r["content"].startswith(obj.name))]
        if metric:
            rows = [r for r in rows if metric in r["content"]]
        if len(rows) != 1:
            return None
        try:
            quantity = quantities.read(rows[0])
        except ScopeMismatch:
            return None
        if word not in KINDS.get(quantity.kind, "高低"):
            return None
        if values:
            quantities.compatible(values[0][1], quantity)
        values.append((obj, quantity))
    return values


def _ranked(text, history, match):
    word = _rank_word(match)
    metric = METRIC.search(text[:match.start()])
    if not metric and match[2] and match[2].startswith(("先", "后")):
        metric = METRIC.search(match[2])
    key = metric[0] if metric else ""
    for turn in reversed(history):
        candidates = _rank_rows(turn, word, key)
        if candidates:
            if not key:
                properties = {term for row in turn.rows for term in METRIC.findall(row["content"])}
                if len(properties) > 1:
                    raise ScopeMismatch(AMBIGUOUS)
            return candidates, word, turn
    # 两次单独提问也可构成比较，前提是两份来源明确记录了同一个属性。
    if len(history) >= 2:
        a, b = history[-2:]
        if len(a.rows) == len(b.rows) == 1 and a.titles != b.titles:
            shared = set(METRIC.findall(a.rows[0]["content"])) & set(METRIC.findall(b.rows[0]["content"]))
            if len(shared) == 1 and (not key or key in shared):
                pair = type(a)(a.question + "和" + b.question, a.rows + b.rows)
                candidates = _rank_rows(pair, word, key)
                if candidates:
                    return candidates, word, pair
    raise ScopeMismatch(AMBIGUOUS)


def _pick(text, history, match):
    values, word, turn = _ranked(text, history, match)
    ordered = sorted(values, key=lambda item: item[1].value)
    if word not in ("早", "短", "低", "轻", "便宜"):
        ordered.reverse()
    if ordered[0][1].value == ordered[1][1].value:
        raise ScopeMismatch("两项数值相同，请明确要追问的对象。")
    head = text[:match.start()]
    head = re.sub(r"^(?:之前|先前|刚才|上次|前面|最开始|最初|一开始|回到|回头看)(?:的)?", "", head)
    if (metric := METRIC.search(head)) and metric[0] in turn.question:
        head = head[:metric.start()]
    return [ordered[0][0]], head + text[match.end():]


def _previous_group(history):
    for turn in reversed(history):
        choices = subjects(turn)
        if len(choices) >= 2:
            return choices
    return []


def _other(history):
    recent = subjects(history[-1])
    if len(recent) != 1:
        raise ScopeMismatch(AMBIGUOUS)
    current = recent[0]
    for turn in reversed(history[:-1]):
        choices = subjects(turn)
        if len(choices) > 1 and current in choices:
            if len(choices) != 2:
                raise ScopeMismatch(AMBIGUOUS)
            return [obj for obj in choices if obj != current]
    for turn in reversed(history[:-1]):
        choices = subjects(turn)
        if len(choices) == 1 and choices[0] != current:
            prior = choices[0]
            if prior.title != current.title:
                same_type = any(noun in prior.title and noun in current.title for noun in NOUNS.values())
                if not same_type:
                    raise ScopeMismatch(AMBIGUOUS)
            return choices
    raise ScopeMismatch(AMBIGUOUS)


def _semantic_reference(text, history):
    """用本地模型识别历史话题的同义称呼，只允许选择已核验的对象编号。"""
    match = re.search(r"(?:之前|刚才|先前|上次|前面|最初|一开始)(?:提到|问过|说过|说|问)?(?:的)?"
                      r"(?:那个|那家|那场|那项|那份|那次|那两|那本|那位)([\u3400-\u9fff]{2,10}?)"
                      r"(?=的|是|在|有|谁|哪|几|怎么|多少|能|可以|[?,。]|$)", text)
    if not match or len(history) < 2:
        return None
    objects = list(dict.fromkeys(obj for turn in history for obj in subjects(turn)))
    if len(objects) < 2:
        return None
    labels = [[i, obj.title, obj.name] for i, obj in enumerate(objects, 1)]
    prompt = ("用户回到之前的某个对象。仅按称呼和题名的含义选择对象编号。"
              "只选同类对象，多个可能或没有把握就返回0。不要把问题的后半句当成对象。")
    examples = [
        ({"称呼":"培训","对象":[[1,"木工班开课通知",""],[2,"图书借阅须知",""]]}, {"编号":1}),
        ({"称呼":"比赛","对象":[[1,"跳远比赛",""],[2,"长跑比赛",""]]}, {"编号":0}),
    ]
    result = intent._infer(prompt, examples, {"称呼": match[1], "对象": labels},
                           {"编号": {"type": "integer", "minimum": 0, "maximum": len(objects)}})
    key = result and result["编号"]
    if type(key) is not int or not 1 <= key <= len(objects):
        raise ScopeMismatch(AMBIGUOUS)
    return [objects[key - 1]], text[match.end():]


def _refer_back(text, history):
    """跨话题回指时只选符合用户所指类别的历史对象。"""
    if not RETURN.search(text):
        return None
    if PAIR.search(text) and re.search(r"(?:那|这)两(?:家|个|份|场|队|项|条|组)", text):
        group = _previous_group(history)
        if len(group) == 2:
            return group
    if re.search(r"(?:之前|先前|前面|上次|刚才)(?:的)?那(?:一)?(?:家|个|场|项|组|队)(?:的|呢|在哪里|在哪|是谁|入口|负责人|几点|什么时候)", text):
        current = subjects(history[-1])
        for turn in reversed(history[:-1]):
            previous = subjects(turn)
            if previous != current and len(previous) == 1:
                return previous
        raise ScopeMismatch(AMBIGUOUS)
    noun = next((value for key, value in NOUNS.items() if re.search(r"(?:那|这|个|两|一|家|场|次)" + key, text)), None)
    if not noun:
        return None
    for turn in reversed(history):
        choices = [obj for obj in subjects(turn) if noun in obj.title]
        if not choices:
            continue
        if PAIR.search(text):
            if len(choices) == 2:
                return choices
        elif len(choices) == 1:
            return choices
        else:
            raise ScopeMismatch(AMBIGUOUS)
    raise ScopeMismatch(AMBIGUOUS)


def resolve(text, history):
    """返回明确的对象列表和去除指代词后的问句，未识别时交由普通追问逻辑。"""
    if not history:
        return None
    rank = RANK.search(text)
    if rank:
        return _pick(text, history, rank)
    if match := ORDINAL.search(text):
        group = _previous_group(history)
        if not group:
            return None
        index = "一二三四五".index(match[1]) if match[1] in ("一","二","三","四","五") else (
            int(match[1]) - 1 if match[1] else int(match[0].startswith("后")))
        if index >= len(group) or (len(group) > 2 and not match[1]):
            raise ScopeMismatch(AMBIGUOUS)
        return [group[index]], text[match.end():]
    if match := OTHER.search(text):
        return _other(history), text[match.end():]
    group = _refer_back(text, history)
    if group:
        topic = re.sub(r"^.*?(?:那|这)(?:两|一)?(?:个|家|场|份|队|组|项|条)(?:馆|社团|社|课程|班|学堂|展览|活动|营|船)?(?:的)?", "", text)
        return group, topic
    if RETURN.search(text) and (semantic := _semantic_reference(text, history)):
        return semantic
    if PAIR.search(text) and len(subjects(history[-1])) == 1:
        group = _previous_group(history)
        if len(group) == 2 and subjects(history[-1])[0] in group:
            return group, text
    return None
