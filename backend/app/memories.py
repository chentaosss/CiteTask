"""偏好存取。调用方从登录身份取得 user_id，确认操作后提交或回滚。"""
from sqlalchemy import delete, update

from . import db
from .models import Memory


def user_memories(user_id: int):
    """管理列表包含停用项，可继续按编号限定查询。"""
    return db.select(Memory).where(Memory.user_id == user_id).order_by(
        Memory.preference_key, Memory.updated_at.desc(), Memory.id.desc())


def enabled_preferences(user_id: int) -> dict:
    """只取当前账号已启用的键值，不跨请求缓存。"""
    settings = {}
    for row in db.session.scalars(user_memories(user_id).where(Memory.enabled.is_(True))):
        if row.preference_key == "custom":
            settings.setdefault("custom", []).append(row.value)
        else:
            settings[row.preference_key] = row.value
    return settings


def update_memory(user_id: int, memory_id: int, *, value: str | None = None,
                  enabled: bool | None = None) -> bool:
    """仅更新指定字段，修改停用项的值不会自动启用它。"""
    changes = {}
    if value is not None:
        changes["value"] = value
    if enabled is not None:
        changes["enabled"] = enabled
    if not changes:
        raise ValueError("请指定偏好值或启用状态")
    stmt = update(Memory).where(Memory.user_id == user_id, Memory.id == memory_id)
    return db.session.execute(stmt.values(**changes)).rowcount == 1


def delete_memory(user_id: int, memory_id: int) -> bool:
    stmt = delete(Memory).where(Memory.user_id == user_id, Memory.id == memory_id)
    return db.session.execute(stmt).rowcount == 1
