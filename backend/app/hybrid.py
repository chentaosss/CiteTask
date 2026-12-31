"""问答用的混合检索。局部查询、表格和相邻行只影响排名，引用保持原始粒度。"""
import re
from collections import defaultdict

from sqlalchemy import func, text, tuple_

from . import cross_document, db, document_scope, embeddings, intent, ollama, reading
from .document_scope import compact
from .models import Chunk, Document


DENSE_LIMIT = 24
# 保守边界，详见 docs/hnsw-round1。中小语料的精确检索避免跨文档近邻丢失。
MIN_INDEX_ROWS = 8192
MIN_INDEX_SHARE = 1 / 6
EF_SEARCH = 240


def topics(query, scope):
    """并列问句优先按书名位置拆分。只有共享谓语时各文件使用同一问题。"""
    text = compact(query)
    parts = cross_document.subquestions(query, scope)
    if parts:
        return list(parts), True
    if not re.search(r"[\u3400-\u9fff]", query):
        return [query.lower()] * max(1, len(scope.ids)), False
    shared = re.sub(r"《[^》]+》", " ", text).strip("，,。?")
    return [shared or text] * max(1, len(scope.ids)), False


def _terms(text):
    ordinal = re.search(r"第([一二三四五六七八九十\d]+)个.{0,10}?(实验|项目|章节|任务|单元|模块)", text)
    if re.search(r"顺序|先后", text):
        text += " order then "
    if "投递" in text:
        text += " deliver "
    if "事务" in text and re.search(r"顺序|先后|投递", text):
        text += " transaction "
    if "压缩" in text:
        text += " compress "
    if "正则" in text:
        text += " regex regexp "
        if re.search("不用|不按|普通|字面", text):
            text += " literal fixed "
    if "亩产" in text:
        text += " 单位面积产量 公斤/亩"
    if "五一" in text:
        text += " 劳动节"
    words = re.findall(r"[a-z][a-z0-9_]*|\d+(?:\.\d+)+", text)
    if " " in text:
        stop = {"the", "what", "when", "where", "is", "of", "in", "which", "a", "for", "should", "be"}
        words = [w for w in words if w not in stop]
    if ordinal:
        words.insert(0, ordinal[2]+ordinal[1])
    return list(dict.fromkeys(words + document_scope.keywords(text)))[:20]


def _allow_index(ready, scoped):
    """小库、指定资料、过滤比例过高或没有统计信息时，保留精确路径。"""
    if scoped or ready < MIN_INDEX_ROWS:
        return False
    # 复用 coverage 的本人就绪数。全表估算只参与选路，不作为权限或补查依据。
    estimate = db.session.scalar(text(
        "SELECT reltuples FROM pg_catalog.pg_class WHERE oid = 'chunk_embeddings'::regclass"
    ))
    return bool(estimate and estimate > 0 and ready >= estimate * MIN_INDEX_SHARE)


def _dense(base, distance, use_index):
    if use_index:
        # 仅限本次读取事务，保留管理员配置的更高搜索宽度。不强制优化器选图。
        db.session.execute(text("""
            SELECT set_config('hnsw.ef_search',
                greatest(nullif(current_setting('hnsw.ef_search', true), '')::int, :ef)::text,
                true)
        """), {"ef": EF_SEARCH})
        stmt = embeddings.nearest(base, distance, DENSE_LIMIT)
        rows = db.session.execute(stmt).mappings().all()
        if len(rows) == DENSE_LIMIT:
            return rows
        # 只有本人就绪数远大于 K 的全库请求能到这里。过滤后不足时按原范围重算一次。
    stmt = embeddings.nearest(base, distance, DENSE_LIMIT, exact=True)
    return list(db.session.execute(stmt).mappings())


def _views(base, distance, terms, *, use_index=False):
    # 独立保留两路候选，避免向量前 K 中没有精确标识符时无法补救。
    rows = [dict(row) for row in _dense(base, distance, use_index)]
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
            if "正文" in topic and "|" not in body:
                units = re.findall(r"多少([万亿千]?(?:吨|公顷|公斤|元|户|人|件))", topic)
                if any(re.search(r"\d" + u, body) for u in units):
                    scores[k] += 2
            if "顺序" in topic and re.search(r"\b(?:order|then)\b", rows[k]["content"], re.I):
                scores[k] += 1.5
            if "亩产" in topic and "/亩" in body:
                scores[k] += 2
            if "压缩" in topic and "compress" in body:
                scores[k] += 1.5
            # 否定正则的提问需要字面匹配说明。选项索引经常同时含两种
            # 模式，仅按词频排序会把逐项释义挤出上下文预算。
            if ("正则" in topic and re.search("不用|不按|普通|字面", topic)
                    and re.search(r"\b(?:literal|fixed)\b", rows[k]["content"], re.I)
                    and re.search(r"\b(?:regexp?|regular expressions?)\b", rows[k]["content"], re.I)
                    and "\n" not in rows[k]["content"]):
                scores[k] += 2
            if ("正文" in topic or "平均数" in topic) and "|" in body:
                scores[k] -= 1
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


def _english_leads(topic, base, dense):
    """返回已核对的优先候选。None 才需要英文扩展，空列表仅表示未发现对应限制。"""
    if re.search(r"分别|各自|以及|同时|[；;]|和.{1,20}(?:哪些|什么|多少)|如果|假如|若|当.+时|除非|例外", topic):
        return None
    if re.search("文件名|文件叫什么|文件命名", topic):
        # 面向明确的文件名问题，用名称形态补回向量靠后的原句，不预设文件名或扩展名。
        shape = r"(^|[^[:alnum:]_./-])[[:alnum:]_-]+\.[a-zA-Z][a-zA-Z0-9]{1,7}([^[:alnum:]_./-]|$)"
        stmt = base.where(Chunk.content.op("~")(shape)).order_by(Chunk.position).limit(15)
        rows = [dict(r) for r in db.session.execute(stmt).mappings()]
        if 0 < len(rows) <= 14:
            db.session.remove()
            return intent.rank_passages(topic, rows, focused=True, evidence_only=True) or None
        return None
    bound = reading.bound_request(topic)
    if bound:
        # 单位是后续核验的必要条件。先在原权限和版本下查全包含该单位的候选。
        # 不把近邻里缺少某个方向的规定等同于整份资料都没有。
        if len(dense) < DENSE_LIMIT:
            matches = reading.english_bounds(topic, dense)
            return matches if matches is not None and len(matches) <= 1 else None
        stmt = base.where(func.strpos(func.lower(Chunk.content), bound[1]) > 0).limit(DENSE_LIMIT + 1)
        rows = [dict(r) for r in db.session.execute(stmt).mappings()]
        if not rows or len(rows) > DENSE_LIMIT:
            return None
        matches = reading.english_bounds(topic, rows)
        if matches is not None and len(matches) <= 1:
            return matches
        return None
    # 前排只有标题或短语时，继续执行原来的扩展检索。
    if len(dense) <= 5 or not any(len(r["content"]) > 80 for r in dense[:2]):
        return None
    db.session.remove()
    leads = intent.rank_passages(topic, dense, focused=True, evidence_only=True)
    return leads if leads and all(len(r["content"]) >= 40 for r in leads) else None


def _english_views(ranked, user_id, digest, key, topic, base, dense, sparse, terms):
    """仅补充同一用户、同一指定资料的候选。译文不用于生成和计算返回的相似度。"""
    db.session.remove()
    translation = intent.english_query(topic)
    if not translation:
        return None
    try:
        translated, = ollama.embed([translation], digest)
    except ollama.EmbeddingError:
        return None
    other, metric = ranked(user_id, digest, translated)
    stop = {"what", "when", "where", "which", "that", "this", "with", "from", "does", "should"}
    extra_terms = list(dict.fromkeys(t for t in re.findall(r"[a-z]{4,}", translation.lower())
                                     if t not in stop))[:16]
    extra_dense, extra_sparse = _views(other.where(Document.id == key), metric, extra_terms)
    dense = _merge(dense, extra_dense)
    sparse = _merge(sparse, extra_sparse)
    # 用原始范围与原始向量重读，排除推理期间已删除或失效的片段。
    ids = {r["chunk_id"] for r in dense + sparse}
    current = {r["chunk_id"]: dict(r) for r in db.session.execute(
        base.where(Chunk.id.in_(ids))).mappings()}
    return ([current[r["chunk_id"]] for r in dense if r["chunk_id"] in current],
            [current[r["chunk_id"]] for r in sparse if r["chunk_id"] in current],
            list(dict.fromkeys(terms + extra_terms)))


def retrieve(ranked, user_id, digest, query, scope, *, ready=0):
    prompts, split = topics(query, scope)
    # 同一批次只编码实际用于向量查询的文本。
    count_request = reading.quota(scope.topic) if len(scope.ids) == 1 else None
    lookup = count_request[0] if count_request else query
    if count_request:
        prompts = [lookup]
    texts = list(dict.fromkeys(prompts if split else [lookup]))
    vectors = dict(zip(texts, ollama.embed(texts,digest), strict=True))
    use_index = _allow_index(ready, bool(scope.ids))
    groups = []
    nearest = []
    bilingual = False
    leads = None
    for key, topic in zip(scope.ids or (None,), prompts, strict=True):
        base, distance = ranked(user_id,digest,vectors[topic if split else lookup])
        if key is not None:
            base = base.where(Document.id == key)
        terms = _terms(topic)
        if split and "默认" in topic and re.search(r"对象|行为|处理", topic):
            terms = ["normally", "bydefault", "默认", "通常", *terms]
        if "正文" in topic:
            terms = re.findall(r"多少([万亿千]?(?:吨|公顷|公斤|元|户|人|件))", topic) + terms
        dense, sparse = _views(base,distance,terms,use_index=use_index)
        if (len(scope.ids) == 1 and reading.english(dense)
                and re.search(r"[\u3400-\u9fff]", topic) and not re.search("[a-z_]", topic)):
            leads = _english_leads(topic, base, dense)
            if leads is None and not reading.english_bounds(topic, dense):
                expanded = _english_views(ranked, user_id, digest, key, topic, base, dense, sparse, terms)
                if expanded:
                    dense, sparse, terms = expanded
                    bilingual = True
        samples = []
        if key is not None and (count := reading.example_lines(topic)):
            stmt = base.where(Chunk.content.contains("\n")).order_by(Chunk.position).limit(40)
            samples = [dict(r) for r in db.session.execute(stmt).mappings()
                       if reading.statement_block(r["content"], count)]
            sparse = _merge(samples, sparse)
        nearest.append(dense[0] if dense else None)
        nearby = set()
        for row in dense[:8]+sparse[:6]:
            radius = 14 if re.search(r"扣分|计0分|清零|酌情扣|扣除",row["content"]) else 1
            nearby.update((row["document_id"], row["position"]+i) for i in range(-radius,radius+1))
        extra = base.where(tuple_(Chunk.document_id,Chunk.position).in_(nearby))
        neighbors = [dict(r) for r in db.session.execute(extra).mappings()]
        ranked_rows = rerank(topic,dense,sparse,neighbors,terms)
        for sample in samples:
            before = next((r for r in neighbors if r["position"] == sample["position"]-1), None)
            if before and before["content"].rstrip().endswith((":", "：")):
                pair = [before, sample]
                ranked_rows = pair + [r for r in ranked_rows if r not in pair]
        # 同一文档的两问分别预留一个有字面依据的候选。问句尾部的
        # 限定词可能超出原检索词数上限，长注释也可能挤掉另一段。
        clauses = [c.strip() for c in topic.split("?") if c.strip()]
        if len(clauses) == 2 and len(scope.ids) == 1 and "表" in topic and ranked_rows:
            anchors = []
            for clause in clauses:
                words = set(document_scope.keywords(clause))
                def coverage(row):
                    body = compact(row["content"])
                    return sum(word in body for word in words if not word.isascii())
                best = max(ranked_rows, key=coverage)
                if coverage(best) >= 2 and best not in anchors:
                    anchors.append(best)
            if len(anchors) == 2:
                ranked_rows = anchors + [r for r in ranked_rows if r not in anchors]
        groups.append(cross_document.prioritize(topic, ranked_rows) if split else ranked_rows)
    db.session.remove()
    if leads is not None:
        chosen = {r["chunk_id"] for r in leads}
        groups[0] = leads + [r for r in groups[0] if r["chunk_id"] not in chosen]
    elif bilingual or len(groups) >= 2 or (scope.ids and any(
            sum(ch.isascii() for ch in r["content"]) > .88*len(r["content"])
            for r in groups[0][:2] if len(r["content"]) > 80)):
        # 模型只重排临时编号，不扩充范围、改写原文或提供答案。
        for index, group in enumerate(groups):
            if len(group) > 5 and not any(re.fullmatch(r"(?:[\w.]+\.)?[a-z_]\w*\([^()]*\)",
                                                       compact(r["content"])) for r in group[:2]):
                ranked_rows = intent.rank_passages(prompts[index], group, focused=split)
                groups[index] = cross_document.prioritize(prompts[index], ranked_rows) if split else ranked_rows
    if count_request:
        preferred = reading.quota_rows(lookup, groups[0])
        groups[0] = preferred + [r for r in groups[0] if r not in preferred]
    if split:
        # 为最接近子问的原始向量命中留一个位置，防止长表格在预览中被截短后掉出候选。
        for group, anchor in zip(groups, nearest, strict=True):
            if anchor:
                index = next((i for i, row in enumerate(group) if row["chunk_id"] == anchor["chunk_id"]), None)
                if index is not None and index > 1:
                    group.insert(1, group.pop(index))
    return cross_document.allocate(groups, prompts if split else (), 10)


def _merge(original, translated):
    # 原查询和译文对应的候选轮流进入，重复的片段仅入选一次。
    rows = {}
    for row in document_scope.interleave([original, translated], len(original)+len(translated)):
        rows.setdefault(row["chunk_id"], row)
    return list(rows.values())

