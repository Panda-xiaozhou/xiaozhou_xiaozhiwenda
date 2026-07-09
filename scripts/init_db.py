"""初始化 PostgreSQL 数据库表。"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.models.document import Base

# 导入所有模型，确保表注册到 Base.metadata
import app.models.feedback  # noqa: F401
import app.models.session  # noqa: F401


async def init_db() -> None:
    engine = create_async_engine(settings.postgres_dsn, echo=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("数据库表创建完成！")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(init_db())
