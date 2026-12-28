"""只在明确指定、已完成迁移且没有用户的库中初始化模拟数据。"""
from pathlib import Path
from secrets import token_urlsafe

import click
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from flask.cli import with_appcontext
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash

from . import db
from .models import User

BACKEND = Path(__file__).resolve().parents[1]
SQL_DIR = BACKEND.parent / "database"


def seed_demo(database):
    """按库名和真实迁移版本核对目标，只有首次成功提交才返回明文。"""
    with db.engine.begin() as conn:
        if conn.scalar(text("SELECT current_database()")) != database:
            raise click.ClickException("目标库名与 --database 不一致，未导入")
        head = ScriptDirectory(str(BACKEND / "migrations")).get_current_head()
        if MigrationContext.configure(conn).get_current_revision() != head:
            raise click.ClickException("数据库未达到当前迁移版本，未导入")
        passwords = {name: token_urlsafe(12) for name in ("demo", "guest")}
        for name, password in passwords.items():
            conn.execute(text("SELECT set_config(:key, :hash, true)"),
                         {"key": f"course.{name}_hash", "hash": generate_password_hash(password)})
        # SQL 包含评分百分号，使用无参数执行，避免驱动把正文当占位符。
        conn.exec_driver_sql((SQL_DIR / "02_demo.sql").read_text(encoding="utf-8"),
                             execution_options={"no_parameters": True})
        if conn.scalar(text("SELECT current_setting('course.seeded', true)")) != "yes":
            return None
        uid = conn.scalar(db.select(User.id).where(User.username == "demo"))
    return uid, passwords


@click.command("seed-demo")
@click.option("--database", required=True, help="必须与实际连接的目标库名完全一致")
@with_appcontext
def seed_command(database):
    """向空库一次性导入演示资料、任务和偏好。已有用户时跳过。"""
    try:
        result = seed_demo(database)
    except SQLAlchemyError as error:
        raise click.ClickException("导入失败，事务已回滚。请检查连接、表与权限。") from error
    if result is None:
        click.echo("已有用户，跳过导入。未修改账号、密码或业务数据。")
        return
    uid, passwords = result
    click.echo("已提交演示数据，请单独保存以下随机密码，重复执行不会重置。")
    for name, password in passwords.items():
        click.echo(f"{name}  {password}")
    click.echo(f"demo 用户编号 {uid}，生成向量请运行 flask --app app embed-chunks --user-id {uid}")
