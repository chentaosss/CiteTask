"""只读 RAG 问答。对话模式先恢复可核验的上下文，再执行本轮检索。"""
import re
from time import perf_counter

from flask import current_app
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import SQLAlchemyError

from . import (answer_style, citation_review, custom_style, db, document_scope, embedding_jobs, generation, memories,
               conversation, cross_document, english_brief, excerpts, facets, intent, ollama, reasoning,
               report_scope, semantic)
from .openapi import ApiBlueprint
from .models import Chunk, Document, User
from .schemas.qa import AnswerSchema, ConversationQuestion

rag = ApiBlueprint("rag", __name__, url_prefix="/api", description="智能问答与引用")


def still_current(user_id, items):
    """生成期间不锁表，在返回正文或引用前复核全部候选，含改名与删除。"""
    stmt = (
        db.select(Chunk.id, Chunk.document_id, Document.title, Chunk.position, Chunk.content)
        .join(Document, Document.id == Chunk.document_id)
        .where(Document.user_id == user_id, Chunk.id.in_([r["chunk_id"] for r in items]))
    )
    expected = {(r["chunk_id"], r["document_id"], r["document_title"], r["position"], r["content"])
                for r in items}
    return set(db.session.execute(stmt)) == expected


def resolve_scope(user_id, query, hints=None):
    titles = db.session.execute(db.select(Document.id, Document.title)
                                .where(Document.user_id == user_id)).all()
    scope = document_scope.resolve(query, titles, hints or ())
    if not scope.ids and titles and not hints:
        # 单份资料或明确机构名可绑定分项提问。复核时再次验证唯一性。
        names = [t for _,t in titles]
        if len(names) == 1 and facets.plan(query, names):
            return document_scope.Scope((titles[0][0],), query, tuple(names))
        if len(names) > 1 and re.search(r"费用|收费|时间安排|条件|材料|评分|联系方式|地点",query):
            try:
                labels = document_scope.aliases(document_scope.compact(query), names)
            except report_scope.ScopeMismatch:
                labels = []
            if len(labels) == 1 and facets.plan(query, labels):
                key = next(k for k,t in titles if t == labels[0])
                return document_scope.Scope((key,), query, tuple(labels))
        if len(names) > 1:
            broad = facets.plan(query)
            if broad and not broad.fields:
                raise report_scope.ScopeMismatch("请先指定对象或资料名称，再分项核对，避免混用不同资料。")
    if hints is not None or scope.ids or not titles:
        return scope
    # 先归还连接，再让本机模型辨别问句中的来源限制。复核时只重做标题校验。
    db.session.remove()
    labels = intent.source_names(query, [t for _, t in titles])
    return document_scope.resolve(query, titles, labels) if labels else scope


def scope_current(user_id, query, scope):
    if not scope.ids:
        return True
    try:
        return resolve_scope(user_id, query, scope.hints) == scope
    except report_scope.ScopeMismatch:
        return False
    finally:
        db.session.remove()


def _by_document(scope, questions, rows):
    for key, question in zip(scope.ids, questions, strict=True):
        yield question, [row for row in rows if row["document_id"] == key]


def _cross_answer(scope, questions, selected):
    """模型只在单一来源内挑选编号。每一项都必须独立通过核验，且只展示原文。"""
    citations, lines = [], []
    for question, group in _by_document(scope, questions, selected):
        report_scope.verify(question, group)
        refs = intent.direct_sources(question, group)
        if not refs:
            raise report_scope.ScopeMismatch("部分子问题缺少直接依据，请核对资料或分开提问")
        refs = generation._complete(refs, group)
        line, _ = generation.checked_answer(question, "", refs, rechecked=True)
        citations.extend(refs)
        lines.append(line)
    return "\n".join(lines), citations, "excerpt"


def ask(user_id, query, context=None):
    # 每轮只读一次本人已启用的选项，推理期间不持有读取事务。
    preferences = memories.enabled_preferences(user_id)
    start = perf_counter()
    scope_error = None
    previous = []
    original = query
    stale = False
    pending = target = ""
    try:
        if context is not None:
            previous, pending = conversation.restore(user_id, context)
            if not previous and not pending and conversation.requires_context(query):
                raise report_scope.ScopeMismatch("请先说明要追问的对象或资料名称。")
            titles = db.session.execute(db.select(Document.id, Document.title)
                                        .where(Document.user_id == user_id)).all()
            db.session.remove()
            query, previous = conversation.resolve(query, previous, titles, pending)
        scope = resolve_scope(user_id, query)
        if context is not None:
            target = conversation.focus(user_id, scope)
    except report_scope.ScopeMismatch as error:
        stale = isinstance(error, conversation.Changed)
        # 不向模型或界面回退其他文档，即使同主题片段的相似度很高。
        scope_error = str(error)
        db.session.remove()
        ready, total = embedding_jobs.coverage(user_id, ollama.model_digest())
        result = dict(ready=ready, total=total, items=[],
                      timing_ms=dict(prepare=round((perf_counter() - start) * 1000, 2), retrieve=0))
    else:
        db.session.remove()
        listing = facets.plan(scope.topic, scope.titles) if scope.ids else None
        questions = () if listing else cross_document.subquestions(query, scope)
        calculate = None if questions else reasoning.operation(reasoning.compact(query))
        result = semantic.search(user_id, query, 16 if calculate else 5, scope=scope,
                                 **({"listing": listing} if listing else {}))
        if calculate and not listing and result["ready"] <= 48:
            result["items"] = reasoning.prioritize(query, result["items"])
    db.session.remove()
    items = result["items"]
    data = {
        "answer": None, "answer_mode": None, "citations": [], "candidates": [],
        "applied_preferences": {},
        "ready": result["ready"], "total": result["total"], "context_count": 0,
        "timing_ms": {**result["timing_ms"], "generate": 0},
    }

    def finish(status, message):
        if (target and status in ("insufficient", "needs_review", "generation_failed")
                and "context" not in data and not scope_error):
            try:
                conversation.check_focus(user_id, target)
                data["context"] = conversation.issue(user_id, previous, pending=target)
            except conversation.Changed as error:
                status, message = "sources_changed", str(error)
                data["candidates"] = []
        data["status"] = status
        return {"code": 0, "message": message, "data": AnswerSchema().dump(data)}, 200

    if stale:
        return finish("sources_changed", scope_error)
    if scope_error and context is not None:
        return finish("needs_review", scope_error)
    if not result["total"]:
        return finish("empty", "还没有资料，请先添加相关原文")
    if scope_error:
        return finish("needs_review", scope_error)
    if query != original:
        data["resolved_query"] = query
    if not scope_current(user_id, query, scope):
        return finish("sources_changed", "检索期间资料已变化，请重新提问")
    if not result["ready"]:
        return finish("not_ready", "暂无可检索向量，请稍后重试或使用关键词搜索")
    if not items:
        return finish("not_ready", "指定资料暂无可检索向量，请稍后重试")

    topic = scope.topic if scope.ids else query
    try:
        scope.check(items)
        if questions:
            allowed = set()
            for question, group in _by_document(scope, questions, items):
                group = document_scope.guard(question, group, scoped=True)
                allowed.update(r["chunk_id"] for r in report_scope.candidates(question, group))
            eligible = [r for r in items if r["chunk_id"] in allowed]
            scope.check(eligible)
        else:
            eligible = document_scope.guard(topic, items, scoped=bool(scope.ids),
                                            compare=calculate in ("差值", "相等"))
            eligible = report_scope.candidates(topic, eligible)
        if result.get("overflow"):
            raise report_scope.ScopeMismatch("相关条款较多，请限定项目、阶段或资料范围。")
        if query != original and not listing:
            eligible = conversation.narrow(query, previous, eligible)
        parts = None
        if listing:
            parts = facets.collect(listing, query, eligible, complete=result["ready"] == result["total"])
        if parts:
            eligible, note = parts
            scope.check(eligible)
    except report_scope.ScopeMismatch as error:
        data["candidates"] = items[:10]
        return finish("needs_review", str(error))
    if not eligible:
        return finish("insufficient", "未找到符合问题限定条件的片段，请补充对应原文或核对资料范围")

    if questions:
        # 每份资料独立核对，按每次推理分别计算预算，长段落不挤占另一份的名额。
        selected = []
        for question, group in _by_document(scope, questions, eligible):
            local, _ = generation.context(question, group)
            selected.extend(local)
    else:
        selected, message = generation.context(query, eligible)
    data["context_count"] = len(selected)
    data["candidates"] = eligible
    if parts and len(selected) != len(eligible):
        return finish("needs_review", "分项依据过长，请分组核对，避免漏掉适用条件。")
    if not selected:
        return finish("needs_review", "问题和候选段落过长，请核对原文或缩短问题")

    start = perf_counter()
    try:
        scope.check(selected)
        if not questions:
            report_scope.verify(topic, selected)
        if questions:
            cross_document.check_leads(scope, eligible, selected)
            answer, citations, mode = _cross_answer(scope, questions, selected)
        elif parts:
            citations = selected
            answer, mode = generation.checked_answer(topic, "", citations, rechecked=True)
            if note:
                answer, mode = answer + "\n" + note, "derived"
        else:
            answer, citations, mode = generation.generate(query, selected, message, topic=topic)
        if citations:
            scope.check(citations)
            if mode in ("excerpt", "generated") and not listing and english_brief.literal(original, citations):
                answer, mode = generation.checked_answer(topic, "", citations, rechecked=True)
            elif (mode in ("excerpt", "generated") and (not listing or listing.kind == "其他")
                    and preferences.get("answer_detail") != "expanded"
                    and preferences.get("answer_order") != "tasks_first"):
                answer, citations = citation_review.simplify(query, questions, scope, answer, mode, citations)
                if not listing and mode == "generated":
                    citations = excerpts.generated_refs(topic, answer, citations)
                elif not listing:
                    answer, citations = excerpts.focus(query, questions, scope, answer, citations)
                scope.check(citations)
    except report_scope.ScopeMismatch as error:
        status = "needs_review"
        review_message = str(error)
    except generation.UnsupportedAnswer:
        status = "needs_review"
        review_message = "无法核实回答中的阶段或数字，请核对候选原文"
    except ollama.GenerationError:
        status = "generation_failed"
    else:
        status = "answered" if citations else "insufficient"
        if citations:
            answer = answer_style.concise(answer, mode, citations)
            # 只给个性化步骤传已核实的答案。模型返回后再复核资料，推理时不占用数据库连接。
            plan = custom_style.interpret(preferences.get("custom"), query, answer)
            if not listing:
                answer, mode = english_brief.present(
                    query, original, questions, scope, answer, mode, citations, preferences, plan)
    data["timing_ms"]["generate"] = round((perf_counter() - start) * 1000, 2)

    prior_rows = [row for turn in previous for row in turn.rows]
    try:
        conversation.check_focus(user_id, pending)
        conversation.check_focus(user_id, target)
    except conversation.Changed as error:
        data["candidates"] = []
        return finish("sources_changed", str(error))
    if not still_current(user_id, items + prior_rows) or not scope_current(user_id, query, scope):
        data["candidates"] = []
        return finish("sources_changed", "生成期间资料已变化，请重新提问")
    if status == "generation_failed":
        return finish(status, "回答生成失败或引用无效，请核对候选原文")
    if status == "needs_review":
        return finish(status, review_message)
    if status == "insufficient":
        return finish(status, "当前候选资料未能说明所问内容，请补充资料或换个问法")
    for name in ("order", "detail"):
        if name in plan:
            preferences.setdefault("answer_" + name, plan[name])
    answer, mode, applied = answer_style.present(answer, mode, citations, preferences)
    if plan:
        answer = custom_style.decorate(answer, plan, applied)
    data.update(answer=answer, answer_mode=mode, citations=citations, candidates=[],
                applied_preferences=applied)
    if context is not None:
        data["context"] = conversation.issue(user_id, previous, query, citations, original)
    return finish(status, "请结合引用原文核对回答" if data["ready"] == data["total"]
                  else "部分片段尚无向量，回答仅参考已检索的资料")


@rag.post("/qa")
@jwt_required()
@rag.operation("根据个人资料回答问题", AnswerSchema, errors=(503,),
               description="独立提问只传 query。对话首轮传 context 空字符串，后续使用最近一次返回的 context。"
                           "追问会重新检索资料，resolved_query 展示补全后的问题。"
                           "answered 时核对 citations，其他状态查看 message 和 candidates。"
                           "applied_preferences 包含实际使用的偏好和自定义记忆的处理状态。")
@rag.arguments(ConversationQuestion, example={"query": "概要的篇幅有限制吗？", "context": ""})
def question(payload):
    user_id = int(get_jwt_identity())
    try:
        if db.session.get(User, user_id) is None:
            return {"code": 401, "message": "请重新登录", "data": None}, 401
        return ask(user_id, **payload)
    except ollama.InputRejected:
        return {"code": 400, "message": "请尝试缩短问题", "data": None}, 400
    except ollama.EmbeddingError:
        return {"code": 503, "message": "本地嵌入服务不可用，可改用关键词搜索", "data": None}, 503
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error("资料问答失败 (%s)", type(error).__name__)
        return {"code": 500, "message": "资料问答失败，请稍后重试", "data": None}, 500
