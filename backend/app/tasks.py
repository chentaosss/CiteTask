from flask import current_app
from flask_jwt_extended import get_jwt_identity,jwt_required

from sqlalchemy import update,func,delete
from sqlalchemy.exc import SQLAlchemyError

from . import db
from .openapi import ApiBlueprint
from .models import Task,User,Document,Chunk,TaskSource
from .schemas.common import IdSchema
from .schemas.tasks import (
    AddSources, AddedSources, CreateTask, EditTask, RemovedSource, TaskDetail,
    TaskPage, TaskQuery, TaskSchema, TaskStats,
)

tasks = ApiBlueprint("tasks", __name__, url_prefix="/api", description="个人任务、来源关联与统计")


#批量验证来源片段归属，并获取来源快照
def load_source_snapshots(user_id: int,chunk_ids: list[int]) -> list[dict]:
    #普通任务无需查询来源
    if not chunk_ids:
        return []

    #批量查询当前用户拥有的原文片段
    stmt = (
        db.select(
            Chunk.id.label("chunk_id"),
            Document.title.label("document_title"),
            Chunk.position.label("chunk_position"),
        )
        .select_from(Document)
        .join(
            Chunk,
            Chunk.document_id == Document.id
        )
        .where(
            Document.user_id == user_id,
            Chunk.id.in_(chunk_ids),
        )
        .order_by(
            Document.id,
            Chunk.id
        )
        .with_for_update(
            read=True,
            of=[Document,Chunk]
        )
    )

    #执行查询并获取映射结果
    rows = db.session.execute(stmt).mappings().all()

    #使用片段ID建立字典
    by_id = { row["chunk_id"]: dict(row) for row in rows}

    #任意片段不存在或不属于当前用户，拒绝整个请求
    if len(by_id) != len(chunk_ids):
        raise LookupError("来源片段不存在或不可访问")

    #按照用户原来的选择顺序返回来源快照
    return [ by_id[chunk_id] for chunk_id in chunk_ids]


@tasks.post("/tasks")
@jwt_required()
@tasks.operation("创建任务", TaskSchema, status=201, errors=(404,),
                 description="普通任务可省略来源。关联多个本人片段时按提交顺序保存，任一不可用则全部取消。")
@tasks.arguments(CreateTask, example={"title": "整理报告摘要", "due_date": None, "source_chunk_ids": []})
def create_task(payload):
    #获取当前登录用户ID
    user_id = int(get_jwt_identity())

    chunk_ids = payload["source_chunk_ids"]

    try:
        #检查当前用户是否仍然存在
        if db.session.get(User,user_id) is None:
            return {"code": 401,"message": "请重新登录","data": None},401

        #批量验证来源归属并获取来源快照
        snapshots = load_source_snapshots(user_id,chunk_ids)

        #创建任务对象
        task = Task(user_id=user_id, title=payload["title"], due_date=payload["due_date"])

        #将任务加入数据库会话
        db.session.add(task)

        #写入任务并获取任务ID，暂不提交事务
        db.session.flush()

        #批量创建任务来源关联记录
        db.session.add_all([
            TaskSource(task_id = task.id,**snapshot) for snapshot in snapshots
        ])

        #提前生成任务响应数据
        data = TaskSchema().dump(task)

        #统一提交任务及全部来源关联
        db.session.commit()

    except LookupError as error:
        #来源不存在或不属于当前用户
        db.session.rollback()

        return {
            "code":404,
            "message":str(error),
            "data":None,
        },404

    except SQLAlchemyError as error:
        #数据库操作失败，回滚整个事务
        db.session.rollback()

        #记录服务器错误日志
        current_app.logger.error("创建任务事务失败 (%s)",type(error).__name__)

        return {
            "code":500,
            "message":"任务保存失败，请重试",
            "data":None,
        },500

    #返回创建成功的任务
    return {
        "code": 0,
        "message": "任务创建成功",
        "data": data,
    },201


@tasks.get("/tasks")
@jwt_required()
@tasks.operation("分页查询任务", TaskPage, description="按标题和完成状态筛选，按任务编号倒序排列。")
@tasks.arguments(TaskQuery, location="query")
def list_tasks(args):
    user_id = int(get_jwt_identity())
    if db.session.get(User,user_id) is None:
        return {"code": 401,"message": "请重新登录","data": None},401

    keyword = args["q"]
    completed = args.get("completed")

    statement = db.select(Task).where(Task.user_id==user_id)
    if keyword:
        statement = statement.where(Task.title.icontains(keyword,autoescape=True))
    if completed is not None:
        statement = statement.where(Task.completed.is_(completed))

    statement = statement.order_by(Task.id.desc())
    
    pagination = db.paginate(
        statement,
        page=args["page"],
        per_page=args["page_size"],
        max_per_page=100,
        error_out=False,
    )

    return {
        "code": 0,
        "message": "获取任务列表成功",
        "data": TaskPage().dump(pagination),
    },200

#查询任务详情及全部关联来源
@tasks.get("/tasks/<int:task_id>")
@jwt_required()
@tasks.operation("查看任务与全部来源", TaskDetail, errors=(404,),
                 description="原文失效后保留标题和段落序号快照，available 为 false。")
def get_task(task_id):
    #获取当前登录用户ID
    user_id = int(get_jwt_identity())

    try:
        #检查当前用户是否依然存在
        if db.session.get(User,user_id) is None:
            return {"code":401,"message":"请重新登录","data":None},401

        #查询任务及其全部来源
        stmt = (
            db.select(
                Task,
                TaskSource,
                Document.id,
                Document.title,
                Chunk.position,
                func.left(Chunk.content, 100).label("content_preview"),
            )
            .select_from(Task)

            #保留没有任务来源的普通任务
            .outerjoin(
                TaskSource,
                TaskSource.task_id == Task.id
            )

            #保留已经失效的来源记录
            .outerjoin(
                Chunk,
                Chunk.id == TaskSource.chunk_id
            )

            #查询当前用户拥有的资料
            .outerjoin(
                Document,
                (Document.id == Chunk.document_id) & (Document.user_id == user_id)
            )

            #限制只能查看自己的任务
            .where(
                Task.id == task_id,
                Task.user_id == user_id,
            )

            #按来源关联记录ID排序
            .order_by(TaskSource.id)
        )

        #执行查询
        rows = db.session.execute(stmt).all()

        #任务不存在或不属于当前用户
        if not rows:
            return {
                "code":404,
                "message":"任务不可用",
                "data":None,
            },404

        #保存全部来源信息
        sources = []

        #遍历查询结果
        for _,source,doc_id,title,position,preview in rows:

            #普通任务没有关联来源
            if source is None:
                continue

            #判断原文片段是否仍然存在
            available = source.chunk_id is not None

            #防止异常来源关联泄露其他用户的数据
            if available and doc_id is None:
                current_app.logger.warning("任务来源归属异常，来源ID=%s",source.id)
                continue

            #构建单条来源信息
            sources.append({
                "id":source.id,
                "chunk_id":source.chunk_id,
                "document_id":doc_id,
                "content_preview": preview if available else None,

                #有效来源使用当前资料标题
                #失效来源使用绑定时的标题快照
                "document_title":(
                    title if available else source.document_title
                ),

                #有效来源使用当前段落序号
                #失效来源使用绑定时的序号快照
                "chunk_position": (
                    position if available else source.chunk_position
                ),

                #来源是否有效
                "available":available,
            })

        #将来源列表加入任务详情
        task = rows[0][0]
        data = TaskDetail().dump({
            "id": task.id, "title": task.title, "completed": task.completed,
            "due_date": task.due_date, "sources": sources,
        })

        return {
            "code":0,
            "message":"获取任务详情成功",
            "data":data,
        },200

    except SQLAlchemyError as error:
        #数据库查询异常
        db.session.rollback()

        current_app.logger.error("获取任务详情失败(%s)",type(error).__name__)

        return {
            "code":500,
            "message":"任务详情加载失败，请重试",
            "data":None,
        },500


#为已有任务批量追加来源
@tasks.post("/tasks/<int:task_id>/sources")
@jwt_required()
@tasks.operation("追加任务来源", AddedSources, status=201, errors=(404, 409),
                 description="请用原文检索或问答引用返回的 chunk_id。重复关联会取消整批追加。")
@tasks.arguments(AddSources, example={"source_chunk_ids": [1]})
def add_task_sources(payload, task_id):
    #获取当前登录用户ID
    user_id = int(get_jwt_identity())

    chunk_ids = payload["source_chunk_ids"]

    try:
        #检查当前用户是否仍然存在
        if db.session.get(User,user_id) is None:
            return {"code":401,"message":"请重新登录","data":None},401

        #查询当前用户拥有的任务，并锁定任务记录
        task = db.session.scalar(
            db.select(Task)
            .where(
                Task.id == task_id,
                Task.user_id == user_id,
            )
            .with_for_update()
        )

        #任务不存在或不属于当前用户
        if task is None:
            db.session.rollback()

            return {
                "code":404,
                "message":"任务不可用",
                "data":None,
            },404

        #批量验证全部来源归属并获取快照
        snapshots = load_source_snapshots(user_id,chunk_ids)

        #查询是否存在已经关联的有效片段
        existing_id = db.session.scalar(
            db.select(TaskSource.id)
            .where(
                TaskSource.task_id == task_id,
                TaskSource.chunk_id.in_(chunk_ids),
            )
            .limit(1)
        )

        #存在重复来源时拒绝整个请求
        if existing_id is not None:
            db.session.rollback()

            return {
                "code":409,
                "message":"部分片段已关联，本次未追加任务来源",
                "data":None,
            },409

        #批量创建新的来源关联记录
        db.session.add_all([
            TaskSource(task_id = task_id,**snapshot) for snapshot in snapshots
        ])

        #统一提交事务
        db.session.commit()

    except LookupError:
        #来源片段不存在或不属于当前用户
        db.session.rollback()

        return {
            "code":404,
            "message":"来源片段不存在或不可访问",
            "data":None,
        },404
    except SQLAlchemyError as error:
        #数据库操作失败，回滚整个事务
        db.session.rollback()

        current_app.logger.error("追加任务来源失败(%s)",type(error).__name__)

        return {
            "code":500,
            "message":"追加来源失败，请重试",
            "data":None,
        },500

    #返回追加成功的结果
    return {
        "code":0,
        "message":"来源追加成功",
        "data": AddedSources().dump({"task_id": task_id, "added_count": len(snapshots)}),
    },201


#解除当前任务的一条来源关联
@tasks.delete("/tasks/<int:task_id>/sources/<int:source_id>")
@jwt_required()
@tasks.operation("解除一条来源关联", RemovedSource, errors=(404,),
                 description="source_id 取任务详情中 sources 的 id。解除关联会保留任务和原文。")
def remove_task_source(task_id,source_id):
    user_id = int(get_jwt_identity())

    try:
        if db.session.get(User,user_id) is None:
            return {"code":401,"message":"请重新登录","data":None},401

        #与追加来源接口一样，先锁定当前用户的任务
        owned_task_id = db.session.scalar(
            db.select(Task.id)
            .where(Task.id == task_id,Task.user_id == user_id)
            .with_for_update()
        )

        #任务不存在或不属于当前用户
        if owned_task_id is None:
            db.session.rollback()
            return {"code":404,"message":"任务不可用","data":None},404

        #只删除指定任务下的这一条关联，失效来源也能删除
        deleted_id = db.session.scalar(
            delete(TaskSource)
            .where(
                TaskSource.task_id == owned_task_id,
                TaskSource.id == source_id,
            )
            .returning(TaskSource.id)
        )

        #来源关联不存在或不属于指定任务
        if deleted_id is None:
            db.session.rollback()
            return {"code":404,"message":"来源关联不可用","data":None},404

        #提交事务
        db.session.commit()

    except SQLAlchemyError as error:
        #数据库操作失败，回滚事务
        db.session.rollback()

        current_app.logger.error("解除任务来源失败(%s)",type(error).__name__)

        return {"code":500,"message":"解除来源失败，请重试","data":None},500

    #返回解除成功的结果
    return{
        "code":0,
        "message":"来源已解除关联",
        "data": RemovedSource().dump({"task_id": task_id, "source_id": deleted_id}),
    },200

@tasks.put("/tasks/<int:task_id>")
@jwt_required()
@tasks.operation("修改任务", TaskSchema, errors=(404,),
                 description="至少提交一项。省略 due_date 保留原日期，显式传 null 清空日期。")
@tasks.arguments(EditTask, example={"completed": True})
def update_task(changes, task_id):
    user_id = int(get_jwt_identity())
    if db.session.get(User,user_id) is None:
        return {"code": 401,"message": "请重新登录","data": None},401


    statement = (
        update(Task)
        .where(Task.id==task_id,Task.user_id==user_id)
        .values(**changes)
        .returning(Task)
    )

    task = db.session.scalar(statement)
    if task is None:
        return {"code": 404,"message": "任务不可用","data": None},404

    data = TaskSchema().dump(task)
    db.session.commit()

    return {
        "code": 0,
        "message": "任务已更新",
        "data": data,
    },200


@tasks.delete("/tasks/<int:task_id>")
@jwt_required()
@tasks.operation("删除任务", IdSchema, errors=(404,), description="一并删除该任务的来源关联，原资料保留。")
def delete_task(task_id):
    user_id = int(get_jwt_identity())
    if db.session.get(User,user_id) is None:
        return {"code": 401,"message": "请重新登录","data": None},401

    statement = (
        delete(Task)
        .where(Task.id==task_id,Task.user_id==user_id)
        .returning(Task.id)
    )

    deleted_id = db.session.scalar(statement)
    if deleted_id is None:
        return {"code": 404,"message": "任务不可用","data": None},404

    db.session.commit()

    return {
        "code": 0,
        "message": "任务已删除",
        "data": IdSchema().dump({"id": deleted_id}),
    },200

@tasks.get("stats/tasks")
@jwt_required()
@tasks.operation("查询任务统计", TaskStats, description="统计本人全部任务，completion_rate 为百分数。")
def task_stats():
    user_id = int(get_jwt_identity())
    if db.session.get(User,user_id) is None:
        return {"code": 401,"message": "请重新登录","data": None},401

    statement = db.select(
        func.count(Task.id),
        func.count(Task.id).filter(Task.completed.is_(True)),
    ).where(Task.user_id==user_id)

    total,completed = db.session.execute(statement).one()
    completion_rate = round(completed * 100 / total,2) if total  else 0

    return {
        "code": 0,
        "message": "获取任务统计成功",
        "data": TaskStats().dump({
            "total": total,
            "completed": completed,
            "pending": total - completed,
            "completion_rate": completion_rate,
        }),
    },200
