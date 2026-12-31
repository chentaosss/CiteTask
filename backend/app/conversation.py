"""临时对话只记录提问和来源定位信息。每轮重新读取当前账号的原文。"""
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from flask import current_app
from itsdangerous import BadData, URLSafeTimedSerializer

from . import db, document_scope, facets, intent, quantities, references
from .models import Chunk, Document
from .report_scope import ScopeMismatch


WINDOW = 6
LIFETIME = 1800
INVALID = "对话已失效，请点击新问题或重新指定资料。"
AMBIGUOUS = "请明确要追问的对象或资料名称。"


class Changed(ScopeMismatch):
    """历史证据已被更改、删除，或不再属于当前用户。"""


@dataclass(frozen=True)
class Turn:
    question: str
    rows: list
    original: str = ""

    @property
    def titles(self):
        return list(dict.fromkeys(r["document_title"] for r in self.rows))


def _serializer(user_id):
    return URLSafeTimedSerializer(current_app.config["JWT_SECRET_KEY"], salt=f"qa-context-v1:{user_id}")


def _fingerprint(row):
    fields = [row[k] for k in ("document_id", "document_title", "chunk_id", "content", "position")]
    return sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def issue(user_id, history, question=None, citations=None, original="", pending=""):
    turns = []
    recent = [*history, Turn(question, citations, original)] if question else history
    for turn in recent[-WINDOW:]:
        refs = [[r["chunk_id"], _fingerprint(r)] for r in turn.rows]
        turns.append([turn.question, refs, turn.original if turn.original != turn.question else ""])
    # 长问题时优先保留最近轮次，避免超过请求体的凭据长度上限。
    payload = {"turns": turns, "pending": pending}
    while len(token := _serializer(user_id).dumps(payload)) > 16384 and len(turns) > 1:
        turns.pop(0)
    return token


def restore(user_id, token):
    if not token:
        return [], ""
    try:
        payload = _serializer(user_id).loads(token, max_age=LIFETIME)
    except BadData as error:
        raise ScopeMismatch(INVALID) from error
    # 兼容上一轮签发的历史列表。
    turns = payload if isinstance(payload, list) else payload["turns"]
    pending = "" if isinstance(payload, list) else payload["pending"]
    keys = {key for turn in turns for key, _ in turn[1]}
    stmt = (db.select(Chunk.id.label("chunk_id"), Chunk.document_id,
                      Document.title.label("document_title"), Chunk.position, Chunk.content)
            .join(Document, Document.id == Chunk.document_id)
            .where(Document.user_id == user_id, Chunk.id.in_(keys)))
    rows = {r["chunk_id"]: dict(r) for r in db.session.execute(stmt).mappings()}
    history = []
    for question, refs, *original in turns:
        if any(key not in rows or _fingerprint(rows[key]) != digest for key, digest in refs):
            raise Changed("对话引用的资料有变化，请重新提问。")
        history.append(Turn(question, [rows[key] for key, _ in refs], original[0] if original else ""))
    check_focus(user_id, pending)
    return history, pending


def check_focus(user_id, pending):
    if not pending or "focus" not in pending:
        return
    for key, title, stamp in pending["focus"]:
        doc = db.session.get(Document, key, populate_existing=True)
        if not doc or doc.user_id != user_id or (doc.title, doc.updated_at.isoformat()) != (title, stamp):
            raise Changed("待核对的资料有变化，请重新提问。")


def focus(user_id, scope):
    """仅保存用户指定的文档身份和修订时间，不写入答案、数值或候选正文。"""
    if not scope.ids:
        return ""
    rows = db.session.execute(db.select(Document.id, Document.title, Document.updated_at)
                              .where(Document.user_id == user_id, Document.id.in_(scope.ids)))
    stamps = {k: (name, stamp.isoformat()) for k, name, stamp in rows}
    if any(k not in stamps or stamps[k][0] != t for k, t in zip(scope.ids, scope.titles)):
        raise Changed("待核对的资料有变化，请重新提问。")
    return {"focus": [[k, *stamps[k]] for k in scope.ids]}


def _ordered(turn):
    """按用户提及顺序排列，模型返回的引用顺序可能相反。"""
    def position(title):
        for size in range(len(title), 1, -1):
            if title[:size] in turn.question:
                return turn.question.index(title[:size])
        return len(turn.question)
    return sorted(turn.titles, key=position)


_FIRST = re.compile(r"前者|第一(?:个|家|份|项|种|组|场|条)|最先提到|最开始|最初提到")
_LAST = re.compile(r"后者|第二(?:个|家|份|项|种|组|场|条)|后一(?:个|家|份|项|种|组|场|条)")
_BOTH = re.compile(r"两者|二者|这两|这俩|它们|双方|分别|各自|两个|两家|两份|两场|两组|两队|两项|都|哪个|哪家|谁更|相差|相隔|加起来|合计|总共|差多少|差几|一样|哪边|哪一个|哪一项")
_SINGLE = re.compile(r"^(?:那|那么|请问|还有|再问|刚才)*(?:它(?!们)|这[份个家场项条种队]|该[份个家场项条种队]|同一份|这份资料|刚才那份|那里)")
_RESET = re.compile(r"^(?:重新开始|新问题|忘掉上面|清空对话)")
_SWITCH = re.compile(r"^(?:换个话题|另一个问题|另外问|换个问题|不谈这个|换个方向|再问个别的|说点别的)")
_LIMITED = re.compile(r"这份资料|同一份|刚才那份|原文里|只看这|仅看这|那里面|这里面|上面那份|这份文件|那份文件|"
                      r"(?:上一|刚才的|前面那|上面这|那|这)(?:份|篇|个)(?:资料|文件|通知|手册|文档|规定|说明|公告)")
_FILLER = re.compile(r"^(?:那|那么|还有|再问|请问|换成|说说|至于|我指的是|请看|再看|改看|关于|对比|如果是)?(?:的|呢|怎么样|如何|也是吗|也一样吗|又如何|又怎样|又是多少|是多少|又呢)?[?。!]*$")
_COMPUTE = re.compile(r"相差|差多少|差几|相隔|间隔|差距|加起来|合计|总共|相加|一共|之和|换算|折合|换成|谁更|哪个更|哪家更|谁先|哪个先|哪边更|一样|相同")
_CLEAN = re.compile(r"^(?:那(?:么)?|还有|再问|请问|刚才(?:提到的)?)?"
                    r"(?:这份资料里|同一份资料里|它们|它|这两(?:家|个|项|份|场|组|队|条)|"
                    r"两者|二者|前者|后者|这(?:份|个|场|家|项|条|种|队)(?:资料|展览|活动)?|"
                    r"该(?:份|个|场|家|项|条|种|队))?的?")
_IMPLICIT = re.compile(r"^(?:谁|在哪|哪里|什么时候|几点|多久|多少|能否|可不可以|是否|怎么|如何|要不要|需不需要)")
_FIELD = re.compile(r"报名费|学费|车费|门票|票价|住宿费|费用|押金|材料费|价格|补贴|运费|"
                    r"发车时间|入场时间|截止时间|提交时间|结束时间|开始时间|上课时间|"
                    r"课程时长|时长|用时|耗时|净重|重量|容量|距离|路程|里程|"
                    r"集合地点|上课地点|归还地点|地点|地址|入口|负责人|主讲人|授课老师|指导老师|带队老师|"
                    r"领队|老师|主持人|联系人|报名方式|提交方式|入场方式|票种")
_TIMING = re.compile(r"截止|发车|开场|开始|结束|入场|出发|到达|开课|签到|闭馆|开门|关门")


def _named_switch(text, titles, previous):
    """问题以完整的组织名起头时，唯一的新标题线索足以取消上轮范围，不强制绑定新标题。"""
    name = re.match(r"^(?:请问)?([^，,。?《》]{2,16}?)(?:小组|组|队|班|社团|学院|学堂|协会|公司)(?:的|在|要|去|何时|怎么|几点|是否)", text)
    if not name or re.match(r"那|这|上|前|另|同一|刚才|之前|最初|第|两|它|该", name[1]):
        return False
    matches = [title for _, title in titles if document_scope.compact(title).startswith(name[1])]
    return len(matches) == 1 and matches[0] not in previous


def _independent_listing(text):
    """完整主语下并列询问多个属性时，不能把“分别”当作对上轮文件的指代。"""
    if not re.search(r"分别|各自", text):
        return False
    if any(pattern.search(text) for pattern in (
            references.PAIR, references.RETURN, references.ORDINAL, references.OTHER,
            _SINGLE, _LIMITED, _FIRST, _LAST)):
        return False
    return bool(re.match(r"^(?!这|那|该|上面|刚才|前面|其中|上述|之前|同一|它|其)[^,。?]{2,}的[^,。?]+[、和与及][^,。?]+", text))


def _attribute_only(text):
    """只有指标和疑问词的问句没有独立对象。缺失该属性时仍在原资料内查找。"""
    stripped = re.sub(r"^(?:请问|那么|还有|那|再问一下|我想知道)", "", text)
    field = _FIELD.match(stripped)
    return bool(field and re.fullmatch(
        r"(?:是|有|要|需要|有没有|具体|大约|大概|一共|为|有多|要交|要付|收费|要花|多少|几|多|什么|谁|哪里|在哪|"
        r"怎么样|如何|怎么说|多少钱|多长时间|多久|什么时候|几点|元|分钟|小时|吗|呢|[?。!])*",
        stripped[field.end():]))


def _attribute(turn):
    """只继承能被上一轮引用支撑的指标，排除用户猜测和模型回答中的数字。"""
    if len(turn.rows) > 1:
        spec = facets.plan(turn.question, turn.titles)
        if spec and spec.action == "列举":
            return _prior_topic(turn)
    common = set(_FIELD.findall(turn.question))
    for row in turn.rows:
        common &= set(_FIELD.findall(row["content"]))
    if len(common) == 1:
        return next(iter(common))
    try:
        values = [quantities.read(row) for row in turn.rows]
    except ScopeMismatch:
        values = []
    if values and len({v.kind for v in values}) == 1:
        if values[0].kind == "时刻":
            events = set(_TIMING.findall(turn.question))
            for row in turn.rows:
                events &= set(_TIMING.findall(row["content"]))
            if len(events) == 1:
                return next(iter(events)) + "时间"
        else:
            return values[0].kind
    return ""


def _prior_topic(turn):
    text = re.sub(r"《[^》]+》", "", turn.question)
    for title in turn.titles:
        for size in range(len(title), 1, -1):
            if title[:size] in text:
                text = text.replace(title[:size], "")
                break
    return re.sub(r"^(?:只看|根据|按照|仅查|请问)?(?:里|中|里面|中的|里的|的|规定|提到|说的|,)*", "", text)


def _choose(query, last):
    """开放式追问交给本地模型判断关系。输出只能选择已有对象和可核对的属性。"""
    prompt = ("判断当前问题是否承接上轮的对象。独立新话题填新问，继续问同一对象填追问，"
              "只问上一项是否也适用或重复同一属性填沿用，无法区分多个对象填澄清。"
              "追问时从当前问题提取属性，沿用时从上轮问题或原句摘录属性。"
              "只摘录连续原词，不写答案，不补数字。无需补全时属性为空。")
    examples = [
        ({"上轮":"《设备清单》打印机在哪里？","原文":["打印机在二楼。"],"本轮":"谁管这个？"},
         {"关系":"追问","属性":"谁管"}),
        ({"上轮":"A组几点集合？","原文":["A组08:00集合。"],"本轮":"什么时候交实习报告？"},
         {"关系":"新问","属性":""}),
        ({"上轮":"甲乙两家分别多少钱？","原文":["甲12元。","乙20元。"],"本轮":"它在哪里？"},
         {"关系":"澄清","属性":""}),
    ]
    result = intent._infer(prompt, examples,
        {"上轮": last.question, "原文": [r["content"][:180] for r in last.rows], "本轮": query},
        {"关系": {"type": "string", "enum": ["新问", "追问", "沿用", "澄清"]}, "属性": {"type": "string"}})
    if not result or result["关系"] not in ("新问", "追问", "沿用", "澄清"):
        raise ScopeMismatch(AMBIGUOUS)
    # 新问会按用户原句重新检索，不使用模型附带的属性或推断值。
    if result["关系"] == "新问":
        return "新问", ""
    field = result["属性"]
    if not isinstance(field, str) or len(field) > 24 or re.search(r"\d|《|》", field):
        raise ScopeMismatch(AMBIGUOUS)
    if field and not any(field in s for s in [query, last.question, *(r["content"] for r in last.rows)]):
        raise ScopeMismatch(AMBIGUOUS)
    return result["关系"], field


def _subjects(text, history, named):
    last = history[-1]
    if _LIMITED.search(text):
        if named and not set(named) <= set(last.titles):
            raise ScopeMismatch("所问对象不在上一轮资料中，请指定其他资料。")
        return last.titles, last
    if named:
        return named, last
    if _FIRST.search(text) or _LAST.search(text):
        pair = next((turn for turn in reversed(history) if len(turn.titles) == 2), None)
        if pair:
            return [_ordered(pair)[int(bool(_LAST.search(text)))]], last
        if _FIRST.search(text) and len(history) >= 2 and len(history[0].titles) == 1:
            return history[0].titles, history[0]
        raise ScopeMismatch(AMBIGUOUS)
    if _BOTH.search(text):
        if len(last.titles) == 2:
            return _ordered(last), last
        if len(history) > 1 and len(history[-2].titles) == 1 and last.titles != history[-2].titles and re.search(
                r"这两|两者|二者|它们|双方|两家|两份|两场|两组|两队|两项|相差|相隔|加起来|合计", text):
            return [*history[-2].titles, *last.titles], last
    if len(last.titles) > 1 and _SINGLE.search(text):
        raise ScopeMismatch(AMBIGUOUS)
    return _ordered(last), last


def requires_context(query):
    """新会话中的孤立指代不能靠相似度猜出对象。"""
    text = document_scope.compact(query)
    if re.search(r"两份.{2,20}(?:要求|规定|通知|手册|指南|办法|说明)", text):
        return False
    return bool(re.match(r"^(?:那|请问|再问)?(?:前者|后者|它们?|两者|二者|这份资料|同一份资料|刚才那份)", text)
                or references.RANK.match(text) or references.RETURN.search(text) and re.search(
                    r"那[个家场队份]|另一|前者|后者|那两|这两", text))


def _bind_titles(query, names):
    """多对象并列查询先锁定资料，防止相似度最高的一份文档占满候选。"""
    if len(names) < 2 or "《" in query or re.search(r"只看|只查|限定|为准|仅从|仅看", query):
        return query
    if len(names) > 5 or any("《" in title or "》" in title for title in names):
        raise ScopeMismatch(AMBIGUOUS)
    return "和".join(f"《{name}》" for name in names) + "，" + query


def _local_object(text, last):
    """当前文件内切换到另一个对象时，继承上轮所问属性。"""
    if len(last.titles) != 1:
        return None
    match = re.fullmatch(r"(?:那|那么|还有|再问|换成|至于)?([\u3400-\u9fff]{2,12})(?:呢|怎么样|如何)\??", text)
    if not match or _FIELD.search(text) or _SINGLE.search(text) or _IMPLICIT.search(text):
        return None
    name = match[1]
    if any("|" in row["content"] for row in last.rows):
        return None
    if re.search(r"学堂|学院|队|馆|社|班|讲座|课程|报告|学校|活动|工坊|营|公司|文件|资料|规定", name):
        raise ScopeMismatch("找不到该对象对应的资料，请核对名称。")
    if not any(obj.name for obj in references.subjects(last)):
        return None
    return references.Subject(last.titles[0], name)


def _follow_topic(text, last, objects, pending=""):
    text = re.sub(r"^那里(?:面的?)?", "", text)
    topic = _CLEAN.sub("", text).strip("，,。?！!")
    if _FILLER.fullmatch(topic):
        topic = pending or _attribute(last) or _prior_topic(last)
        if len(objects) > 1:
            topic += "分别是多少？"
    elif _COMPUTE.search(topic) and not (_FIELD.search(topic) or references.METRIC.search(topic)):
        if field := _attribute(last):
            topic = field + topic
    if not topic or len(topic) > 500:
        raise ScopeMismatch(AMBIGUOUS)
    if len(objects) > 1 and not re.search(r"谁|哪|相差|相隔|差多少|差几|相加|合计|加起来|总共|同样|相同|一样|分别|各自", topic):
        topic = "分别" + topic
    if (re.search(r"几点|什么时候", topic) and (event := _TIMING.search(topic))
            and not re.search(r"和|与|、|还|地点|哪里|在哪|什么地方|多少|几分|谁|哪些|之前|之后", topic)):
        topic = event[0] + "时间是什么时候？"
    elif re.search(r"哪种票|什么票", topic) and not re.search(r"退|换|买|购|报销|保留", topic):
        topic = "分别需要什么票才能入场？" if len(objects) == 2 else "需要什么票才能入场？"
    titles = list(dict.fromkeys(obj.title for obj in objects))
    if any("《" in title or "》" in title for title in titles):
        raise ScopeMismatch(AMBIGUOUS)
    names = "和".join(obj.name for obj in objects if obj.name)
    question = "根据" + "和".join(f"《{title}》" for title in titles) + "，" + names + topic.lstrip("，,")
    if len(question) > 1000:
        raise ScopeMismatch(AMBIGUOUS)
    return question


_PRESENTATION_PREFIX = re.compile(
    r"^我(?:一直|通常|更|比较)?(?:喜欢|习惯|希望)(?:"
    r"(?:大家|别人|你|同学)?(?:叫我|称呼?我为?)[\w·]{1,16}"
    r"|先[听读看说写给](?:重点|要点|结论|结果|摘要)(?:再[听读看说写给](?:细节|展开|理由|解释|原因|过程))?)"
    r"\s*[，,。；;！!]\s*(?=.{2,}[?？])")
_MEMORY_VETO_SUFFIX = re.compile(
    r"(?<=[?？])\s*(?:(?:这段|这次|本次)(?:到此为止)?[，,]?)?"
    r"(?:请)?(?:(?:不要|不用|不必|不|勿)(?:记住|记忆|记录|留档|保存)(?:这条|这次|这段话)?"
    r"|(?:把|将)(?:这条|它|本条)排除在(?:记忆|记录)之外"
    r"|(?:不要|别|勿)(?:将|把)(?:它|这条|这段话)(?:写进|写入|存入)(?:记忆|个人资料))[。！!]?$")


def factual_question(query):
    """只在完整问句之外移除独立的展示要求。记忆建议仍单独接收未经改写的原话。"""
    return _MEMORY_VETO_SUFFIX.sub("", _PRESENTATION_PREFIX.sub("", query))


def resolve(query, history, titles, pending=""):
    """生成用于检索的独立问题。显式范围保留，省略成分只从已核验的对话恢复。"""
    query = factual_question(query)
    if _RESET.match(query):
        return query, []
    text = document_scope.compact(query)
    explicit = document_scope.resolve(query, titles)
    names = list(explicit.titles) or document_scope.aliases(text, [title for _, title in titles])
    if pending and "focus" in pending:
        # 待确认范围只能限制新检索，不参与指标继承、排序或数值推导。
        focus_titles = [row[1] for row in pending["focus"]]
        if not names and not _SWITCH.match(text):
            if match := references.ORDINAL.search(text):
                if len(focus_titles) == 2 and match[0] in ("前者", "后者"):
                    chosen = focus_titles[int(match[0] == "后者")]
                    return _follow_topic(text, Turn("", []), [references.Subject(chosen)]), history
            if _SINGLE.search(text) or _LIMITED.search(text) or _attribute_only(text) or facets.plan(text) or text.startswith("那"):
                if len(focus_titles) != 1:
                    raise ScopeMismatch(AMBIGUOUS)
                return _follow_topic(text, Turn("", []), [references.Subject(focus_titles[0])]), history
        pending = ""
    if not history or _SWITCH.match(text) or (not names and _independent_listing(text)):
        return _bind_titles(query, names), history
    last = history[-1]
    if not names and not pending and len(last.titles) == 1:
        prior = re.sub(r"^.*?》[，,]?", "", last.question)
        # 仅在上轮有明确计量单位和单一指标时继承。
        count = re.fullmatch(r"(?:全国)?([\u4e00-\u9fff]{2,8}?)(总量|人数|数量)(?:是|为)?多少(万?人|万?户|万?件)[?？]?", prior)
        group = re.fullmatch(r"(?:其中|那)?([\u4e00-\u9fff]{2,8}?)的?呢\??", text)
        ratio = re.fullmatch(r"(?:这批(.{1,8}?)的?人里|其中|这部分人中)([^，,、和与?]{2,14})(占比|比例|比重)(?:是|为)?多少\??", text)
        if count and ratio:
            if ratio[1] and ratio[1] not in count[1]:
                raise ScopeMismatch(AMBIGUOUS)
            return f"《{last.titles[0]}》，{count[1]}中{ratio[2]}{ratio[3]}多少？", history
        level = re.fullmatch(r"([^，,、和与?？]{2,12}级别)(?:从几到几|范围是多少)[?？]?", prior)
        if level and re.fullmatch(r"其中.{2,16}哪一?级\??", text):
            return f"《{last.titles[0]}》，{level[1]}中{text[2:]}", history
        delta = re.fullmatch(r"(?:这|那)(?:个|一)?(?:比例|比重|占比)(比(?:上年|去年|上月|上期).{0,8}个百分点)\??", text)
        if delta:
            metric = re.fullmatch(r"([^，,、和与?？]{2,32}(?:占比|比例|比重))(?:是|为)?多少[?？]?", prior)
            if not metric:
                raise ScopeMismatch(AMBIGUOUS)
            return f"《{last.titles[0]}》，{metric[1]}{delta[1]}？", history
        if re.fullmatch(r"那?(?:前后|假期前后)?各?哪(?:几|两)?天(?:补班|上班)\??", text):
            events = re.findall(r"[\u4e00-\u9fff]{2,5}节|元旦", prior)
            if len(events) == 1 and any(events[0] in r["content"] for r in last.rows):
                return f"《{last.titles[0]}》，{events[0]}前后哪天上班？", history
        if count and group and not re.search(r"多少|哪个|什么|怎么|时间|地点", group[1]):
            noun = re.sub(r"^(?:本地|外出|城镇|农村)", "", count[1])
            name = group[1] if group[1].endswith(noun) else group[1] + noun
            return f"《{last.titles[0]}》，{name}{count[2]}是多少{count[3]}？", history
        field = re.fullmatch(r"(?:那)?([^，,、和与？?]{2,24}?)(?:是|为)?多少(?:元|万人|户|吨|公斤)[?？]?", prior)
        follow = re.fullmatch(r"(?:这|那)(?:一?项|个指标)(增长|下降|占.+?)(?:了)?多少\??", text)
        if field and follow:
            return f"《{last.titles[0]}》，{field[1]}{follow[1]}多少？", history
    # 单一行政区替换，只有上一问明确给出指标时才沿用其单位。
    switch = re.fullmatch(r"(?:那|换成|那么)?([\u4e00-\u9fff]{2,5}(?:省|市|自治区))呢[?。]?", text)
    if switch and not names and not pending and len(last.titles) == 1:
        prior = document_scope.compact(last.question)
        areas = list(document_scope._AREA.finditer(prior))
        if len(areas) == 1 and re.search("多少|几[万亿]|占比", prior):
            start, end = areas[0].span(1)
            revised = prior[:start] + switch[1] + prior[end:]
            if "《" not in revised:
                revised = f"《{last.titles[0]}》，" + revised
            return revised, history
    if pending and not names and _attribute_only(text) and pending["title"] in [t for _, t in titles]:
        return _follow_topic(text, last, [references.Subject(pending["title"])]), history
    pending = pending["topic"] if pending else ""
    # 新话题后的普通指代仅在本话题中查找，用户明确回指才能跨话题。
    active = history
    if not references.RETURN.search(text):
        for index in range(len(history)-1, -1, -1):
            if _SWITCH.match(history[index].original or history[index].question):
                active = history[index:]
                break
    if not names and re.match(r"^回到",text):
        label = re.split("[,。]", text[2:])[0]
        matched = {title for turn in history for title in turn.titles if len(label) >= 3
                   and label in document_scope.compact(title)}
        if len(matched) == 1:
            return _follow_topic(text[len(label)+2:], last, [references.Subject(matched.pop())]), history
    if not names and not _LIMITED.search(text) and facets.plan(text) and len(last.titles) == 1:
        # 明确问新属性时沿用唯一对象，避免“哪些材料”被识别成新话题。
        objects = references.subjects(last)
        if len(objects) == 1:
            return _follow_topic(text, last, objects), history
    if not names and not _LIMITED.search(text):
        if re.match(r"^(?:最开始|最初|一开始)那(?:家|份|个)", text):
            first = references.subjects(history[0])[0]
            return _follow_topic(re.sub(r"^.*?那[家份个]的?", "", text), last, [first]), history
        if resolved := references.resolve(text, active):
            objects, topic = resolved
            return _follow_topic(topic, last, objects, pending), history
        if obj := _local_object(text, last):
            return _follow_topic("呢", last, [obj], pending), history
        prior_objects = references.subjects(last)
        if len(prior_objects) == 1 and prior_objects[0].name and _SINGLE.search(text):
            return _follow_topic(text, last, prior_objects), history
    if _LIMITED.search(text) and names and not set(names) <= set(last.titles):
        raise ScopeMismatch("所问对象不在上一轮资料中，请指定其他资料。")
    if names and not _LIMITED.search(text):
        rest = explicit.topic
        for name in names:
            for size in range(len(name), 1, -1):
                if name[:size] in rest:
                    rest = rest.replace(name[:size], "", 1)
                    break
        if not _FILLER.fullmatch(rest):
            return _bind_titles(query, names), history
    if not names and re.search(r"只看|仅查|只查|为准|仅限|只用|限定", text) and not _LIMITED.search(text):
        return query, history
    subjects, prior = _subjects(text, active, names)
    if len(subjects) > 2:
        raise ScopeMismatch(AMBIGUOUS)
    topic = "呢" if names and not _LIMITED.search(text) else text
    if not names and not _LIMITED.search(text) and _named_switch(text, titles, last.titles):
        return query, history
    if not names and not (_FIRST.search(text) or _LAST.search(text) or _SINGLE.search(text)
              or _IMPLICIT.match(text) or _attribute_only(text) or _LIMITED.search(text)
              or _COMPUTE.search(text) or _BOTH.search(text) or text.endswith(("呢", "呢?")) or re.match(r"^(?:那|还有|再问|同一份)", text)):
        relation, field = _choose(query, prior)
        if relation == "新问":
            return query, history
        if relation == "澄清":
            raise ScopeMismatch(AMBIGUOUS)
        if relation == "沿用":
            topic = field or _attribute(prior) or _prior_topic(prior)
    if len(subjects) == 2 and not (_BOTH.search(text) or _COMPUTE.search(text)):
        raise ScopeMismatch(AMBIGUOUS)
    return _follow_topic(topic, prior, [references.Subject(title) for title in subjects], pending), history


def narrow(query, history, rows):
    """并列查询对齐同一属性，单一文件内按明确提及的实体限定段落。"""
    if not history or not rows:
        return rows
    documents = {r["document_id"] for r in rows}
    if len(documents) > 1:
        # 只处理单属性列举。缺项、重复、复合问题均交回原有证据核验。
        field = re.fullmatch(
            rf"根据《[^》]+》(?:和《[^》]+》)+，(?:分别|各自)?({_FIELD.pattern}|(?:{_TIMING.pattern})时间)"
            r"(?:分别|各自)?(?:是|为)?(?:多少|几时|几点|什么时候|多少钱|谁|在哪|哪里)[?？]?",
            query)
        if field:
            matches = [r for r in rows if field[1] in r["content"]]
            if len(matches) == len(documents) == len({r["document_id"] for r in matches}):
                return matches
        return rows
    match = re.match(r"^根据《[^》]+》，(.+)", query)
    if not match:
        return rows
    topic = match[1]
    names = [obj.name for turn in history for obj in references.subjects(turn)
             if obj.name and obj.title == rows[0]["document_title"] and topic.startswith(obj.name)]
    if not names and any(obj.name for turn in history for obj in references.subjects(turn)
                         if obj.title == rows[0]["document_title"]):
        # 首次追问同一资料的另一个对象，只在原文开头能核实时使用。
        for row in rows:
            for length in range(min(12, len(topic)), 1, -1):
                prefix = topic[:length]
                if (row["content"].startswith(prefix) and not _FIELD.match(prefix)
                        and references.METRIC.match(topic[length:])):
                    names.append(prefix)
                    break
    if names:
        name = min(names, key=len)
        return [row for row in rows if row["content"].startswith(name)]
    return rows
