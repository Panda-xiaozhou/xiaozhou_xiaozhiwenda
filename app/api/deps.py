"""FastAPI 依赖注入 —— DB session、Milvus 连接、LLM 客户端等。"""
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.llm.factory import create_deepseek_client, create_siliconflow_client

# SQLAlchemy async engine（延迟创建，避免导入时未设置 DB）
_engine = None
_sessionmaker = None


def _get_engine():
    global _engine, _sessionmaker
    if _engine is None:
        _engine = create_async_engine(settings.postgres_dsn)
        _sessionmaker = async_sessionmaker(_engine, class_=AsyncSession, expire_on_commit=False)
    return _sessionmaker


async def get_db() -> AsyncSession:
    sessionmaker = _get_engine()
    async with sessionmaker() as session:
        yield session


@lru_cache()
def get_deepseek_client():
    return create_deepseek_client()


@lru_cache()
def get_siliconflow_client():
    return create_siliconflow_client()
