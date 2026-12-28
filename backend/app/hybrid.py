"""问答用的混合检索。局部查询、表格和相邻行只影响排名，引用保持原始粒度。"""
import re
from collections import defaultdict

from sqlalchemy import func, tuple_

from . import db, document_scope, intent, ollama
from .document_scope import compact
from .models import Chunk, Document


def topics(query, scope):
    """并列问句优先按书名位置拆分。只有共享谓语时各文件使用同一问题。"""
    text = compact(query)
    pieces = re.split(r"《[^》]+》", text)
    shared = re.sub(r"《[^》]+》", " ", text).strip("，,。?")
    if len(scope.ids) == 2 and len(pieces) == 3:
        if len(pieces[1].strip("中的和与、,里及")) >= 4 and len(pieces[2]) >= 4:
            return pieces[1:], True
        clauses = re.split("[,;。]", pieces[2].strip(",。?"))
        if len(clauses) == 2 and all(len(c) >= 6 and re.search(
                r"什么|哪个|几|多少|怎样|如何|怎么|哪些|是否", c) for c in clauses):
            return clauses, True
    return [shared or text] * max(1, len(scope.ids)), False


def _terms(text):
    ordinal = re.search(r"第([一二三四五六七八九十\d]+)个.{0,10}?(实验|项目|章节|任务|单元|模块)", text)
    words = re.findall(r"[a-z][a-z0-9_]*|\d+(?:\.\d+)+", text)
    if ordinal:
        words.insert(0, ordinal[2]+ordinal[1])
    return list(dict.fromkeys(words + document_scope.keywords(text)))[:20]


def _views(base, distance, terms):
    # 独立保留两路候选，避免向量前 K 中没有精确标识符时无法补救。
    dense = base.order_by((1.0 - distance).desc(), Chunk.id).limit(24)
    rows = [dict(row) for row in db.session.execute(dense).mappings()]
    if not terms:
        return rows, []
    body = func.lower(func.replace(Chunk.content, " ", ""))
    matches = sum((func.strpos(body, t) > 0).cast(db.Integer) * (2 if t.isascii() else 1)
                  for t in terms)
    sparse = base.where(matches > 0).order_by(matches.desc(), Chunk.id).limit(18)
    return rows, [dict(row) for row in db.session.execute(sparse).mappings()]


def rerank(topic, dense, sparse, neighbors, terms):
    scores = defaultdict(float)
    rows = {}
    for weight, group in [(1, dense), (.65, sparse)]:
        for rank, row in enumerate(group):
            k = (row["document_id"], row["position"])
            scores[k] += weight / (1 + .18 * rank)
            rows[k] = row
    for row in neighbors:
        rows[row["document_id"], row["position"]] = row
    bodies = {k: compact(r["content"]) for k,r in rows.items()}
    functions = set(re.findall(r"[a-z][a-z0-9_]+", topic))
    for k, body in bodies.items():
        if k in scores:
            hits = [t for t in terms if t in body]
            scores[k] += .85 * len(hits) / max(1,len(terms)) + 3 * rows[k]["similarity"]
            if terms and len(terms[0]) >= 3 and not terms[0].isascii() and body.startswith(terms[0]):
                scores[k] += 3
            if any(t in body for t in re.findall(r"[a-z_]\w*?=\d+",topic,re.ASCII)):
                scores[k] += 1
            if any(t in body for t in functions):
                scores[k] += .3
            if "|" in body and re.search(r"分|评分|分值|合计", topic):
                name = body.split("|")[0]
                if len(name) >= 2 and name in topic:
                    scores[k] += 1.8
    # 先定位函数定义，返回值、参数和异常一般紧随签名；后续同名调用不作定义。
    for (doc, pos), body in bodies.items():
        signature = re.fullmatch(r"(?:[\w.]+\.)?([a-z_]\w*)\([^()]*\)", body)
        after = (doc, pos+1)
        if signature and signature[1] in functions and after in rows:
            if not re.search(r"变更|改动|版本|补丁|正在|再次|重复", topic):
                scores[after] = max(scores[after], 6.5)
                scores[doc,pos] = max(scores[doc,pos], 6.6)
    # 数量和单位被分页拆开时把相邻行一起交给模型。另补足评分规则里点名的表格行。
    for doc, pos in sorted(scores, key=scores.get, reverse=True)[:4]:
        body = bodies[doc,pos]
        for n in (pos-1,pos+1):
            if (doc,n) not in bodies:
                continue
            left,right = (body,bodies[doc,n]) if n>pos else (bodies[doc,n],body)
            if re.search(r"\d$",left) and re.match(r"篇|个|分钟|小时|分|字|元|天|页|%|人",right):
                scores[doc,n] = max(scores[doc,n],scores[doc,pos]-.02)
        if re.search(r"扣|计0分|清零",body):
            for k, other in bodies.items():
                if k[0] == doc and "|" in other and len(other.split("|")[0]) >= 2 and other.split("|")[0] in body:
                    scores[k] = max(scores[k],scores[doc,pos]-.04)
    return [rows[k] for k in sorted(scores,key=lambda k:(-scores[k],k))]


def retrieve(ranked, user_id, digest, query, scope):
    prompts, split = topics(query, scope)
    # 大库对不同子问题批量编码。原问保留完整命名和限定。
    texts = list(dict.fromkeys([query, *prompts] if split else [query]))
    vectors = dict(zip(texts, ollama.embed(texts,digest), strict=True))
    groups = []
    for key, topic in zip(scope.ids or (None,), prompts, strict=True):
        base, distance = ranked(user_id,digest,vectors[topic if split else query])
        if key is not None:
            base = base.where(Document.id == key)
        terms = _terms(topic)
        dense, sparse = _views(base,distance,terms)
        nearby = set()
        for row in dense[:8]+sparse[:6]:
            radius = 14 if re.search(r"扣分|计0分|清零|酌情扣|扣除",row["content"]) else 1
            nearby.update((row["document_id"], row["position"]+i) for i in range(-radius,radius+1))
        extra = base.where(tuple_(Chunk.document_id,Chunk.position).in_(nearby))
        neighbors = [dict(r) for r in db.session.execute(extra).mappings()]
        ranked_rows = rerank(topic,dense,sparse,neighbors,terms)
        groups.append(ranked_rows)
    db.session.remove()
    if len(groups) >= 2 or (scope.ids and any(
            sum(ch.isascii() for ch in r["content"]) > .88*len(r["content"])
            for r in groups[0][:2] if len(r["content"]) > 80)):
        # 模型只重排临时编号，不扩充范围、改写原文或提供答案。
        for index, group in enumerate(groups):
            if len(group) > 5 and not any(re.fullmatch(r"(?:[\w.]+\.)?[a-z_]\w*\([^()]*\)",
                                                       compact(r["content"])) for r in group[:2]):
                groups[index] = intent.rank_passages(prompts[index], group)
    return document_scope.interleave(groups, 10)

