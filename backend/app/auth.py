from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from werkzeug.security import check_password_hash, generate_password_hash

from . import db
from .openapi import ApiBlueprint
from .models import User
from .schemas.auth import LoginInput, LoginSchema, RegisterInput, UserSchema

auth = ApiBlueprint("auth", __name__, url_prefix="/api/auth", description="账号注册、登录与身份核对")


def session_data(user):
    return LoginSchema().dump({
        "access_token": create_access_token(identity=str(user.id)),
        "user": user,
    })


@auth.post("/register")
@auth.operation("注册账号并获取访问令牌", LoginSchema, status=201, public=True, errors=(409,),
                description="用户名去除首尾空白后必须唯一，区分大小写。密码保留首尾空格，不能全为空白或含换行。"
                            "注册后可直接使用返回的令牌访问个人工作区。")
@auth.arguments(RegisterInput, example={"username": "student", "password": "请替换为自己的密码"})
def register(payload):
    # 由数据库原子地判定重名，并发注册时只有成功插入的一方能获得令牌。
    statement = insert(User).values(
        username=payload["username"], password_hash=generate_password_hash(payload["password"]),
    ).on_conflict_do_nothing(index_elements=[User.username]).returning(User)
    user = db.session.scalar(statement)
    if user is None:
        db.session.rollback()
        return {"code": 409, "message": "该用户名已被使用，请换一个或直接登录", "data": None}, 409

    data = session_data(user)
    db.session.commit()
    return {"code": 0, "message": "注册成功", "data": data}, 201


@auth.post("/login")
@auth.operation("登录并获取访问令牌", LoginSchema, public=True, errors=(401,),
                description="使用已有账号登录。复制 data.access_token 的值，用于页面上方 Authorize 授权。")
@auth.arguments(LoginInput, example={"username": "demo", "password": "请替换为临时密码"})
def login(payload):
    statement = select(User).where(User.username == payload["username"])
    user = db.session.scalar(statement)
    if user is None or not check_password_hash(user.password_hash, payload["password"]):
        return {"code": 401,"message": "用户名或密码错误","data": None},401

    return {"code": 0, "message": "登录成功", "data": session_data(user)}, 200

@auth.get("/me")
@jwt_required()
@auth.operation("获取当前用户", UserSchema)
def me():
    user_id = int(get_jwt_identity())
    user = db.session.get(User,user_id)

    if user is None:
        return {"code": 401,"message":"请重新登录","data": None},401

    return {
        "code": 0,
        "message": "获取当前用户成功",
        "data": UserSchema().dump(user),
    },200
