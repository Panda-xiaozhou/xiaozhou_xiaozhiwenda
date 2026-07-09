"""重建所有数据库表（删除后创建）。"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.models.document import Base

import app.models.feedback  # noqa: F401
import app.models.session   # noqa: F401


async def reset_db() -> None:
    engine = create_async_engine(settings.postgres_dsn)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    print("数据库表重建完成！")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(reset_db())
