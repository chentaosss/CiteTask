import click
from flask.cli import with_appcontext
from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import generate_password_hash

from . import db, embedding_jobs, ollama
from .models import User

@click.command("create-user")
@click.argument("username")
@with_appcontext
def create_user(username):
    username = username.strip()
    if not 1<= len(username) <= 64:
        raise click.BadParameter("用户名长度应为 1 到 64 个字符",param_hint="username")

    password = click.prompt("网站登录密码",hide_input=True,confirmation_prompt=True)
    user = User(username=username,password_hash=generate_password_hash(password))
    db.session.add(user)

    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        if(
            isinstance(error.orig,UniqueViolation)
            and error.orig.diag.constraint_name == "users_username_key"
        ):
            raise click.ClickException("该用户已存在") from  error
        raise

    click.echo(f"已创建用户:{username}")


@click.command("embed-chunks")
@click.option("--user-id", type=click.IntRange(1, 2147483647), required=True, help="指定资料所有者")
@click.option("--status", is_flag=True, help="只检查覆盖情况，不生成向量")
@with_appcontext
def embed_chunks(user_id, status):
    """按账号补算当前模型和输入版本缺失的片段向量。"""
    try:
        if db.session.get(User, user_id) is None:
            raise click.ClickException("用户不存在")
        db.session.remove()
        digest = ollama.model_digest()
        click.echo(f"{ollama.MODEL} {digest[:12]}")
        if not status:
            result = embedding_jobs.fill_missing(user_id, digest)
            click.echo(f"写入 {result.saved}，已变更 {result.stale}，模型拒绝 {result.rejected}")
        ready, total = embedding_jobs.coverage(user_id, digest)
        click.echo(f"已生成 {ready}/{total}，待补算 {total - ready}")
        if not status and ready != total:
            raise click.ClickException("仍有缺失向量，请检查资料是否已变更或片段过长")
    except ollama.EmbeddingError as error:
        raise click.ClickException(str(error)) from error
    except SQLAlchemyError as error:
        raise click.ClickException("数据库操作失败，已提交批次可保留，稍后重试") from error
