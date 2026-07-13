"""创建 system_settings 表。"""
import asyncio
import sys
sys.path.insert(0, ".")

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.core.config import settings


async def migrate():
    engine = create_async_engine(settings.postgres_dsn)
    sessionmaker = async_sessionmaker(engine)

    async with sessionmaker() as session:
        await session.execute(text("""
            CREATE TABLE IF NOT EXISTS system_settings (
                key VARCHAR(128) PRIMARY KEY,
                value VARCHAR(1024) DEFAULT '',
                updated_at TIMESTAMP DEFAULT NOW()
            )
        """))
        await session.commit()
        print("system_settings 表已创建")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(migrate())
