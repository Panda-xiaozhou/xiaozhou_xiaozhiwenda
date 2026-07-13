"""系统设置读写 —— 数据库优先，env 兜底。"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system_setting import SystemSetting

# 设置项默认值（对应 env vars 的 key）
_DEFAULTS = {
    "stock_alert_cooldown_hours": "24",
    "stock_alert_check_interval_minutes": "30",
    "stock_alert_feishu_chat_ids": "",
    "stock_alert_feishu_user_ids": "",
}


def _db_default(key: str) -> str:
    """从 Settings 对象取环境变量默认值。"""
    from app.core.config import settings

    env_map = {
        "stock_alert_cooldown_hours": str(settings.stock_alert_cooldown_hours),
        "stock_alert_check_interval_minutes": str(settings.stock_alert_check_interval_minutes),
        "stock_alert_feishu_chat_ids": settings.stock_alert_feishu_chat_ids,
        "stock_alert_feishu_user_ids": settings.stock_alert_feishu_user_ids,
    }
    return env_map.get(key, _DEFAULTS.get(key, ""))


async def get_setting(key: str, db: AsyncSession | None = None) -> str:
    """读取设置项：数据库优先，env 兜底。"""
    if db is None:
        return _db_default(key)

    stmt = select(SystemSetting.value).where(SystemSetting.key == key)
    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    if row is not None:
        return row
    return _db_default(key)


async def set_setting(key: str, value: str, db: AsyncSession) -> None:
    """写入设置项。"""
    from sqlalchemy import insert, update

    stmt = select(SystemSetting).where(SystemSetting.key == key)
    result = await db.execute(stmt)
    existing = result.scalar_one_or_none()

    if existing:
        existing.value = value
    else:
        db.add(SystemSetting(key=key, value=value))

    await db.commit()


async def get_all_alert_settings(db: AsyncSession) -> dict:
    """获取所有预警相关设置。"""
    keys = list(_DEFAULTS.keys())
    settings_map = {}
    for key in keys:
        settings_map[key] = await get_setting(key, db)
    return settings_map
