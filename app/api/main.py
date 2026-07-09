"""FastAPI 应用入口。"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.core.logging import setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    from loguru import logger

    logger.info(f"启动 xiaozhiwenda RAG 服务, 环境={settings.model_config.get('env_file', 'production')}")
    yield
    logger.info("服务关闭")


from app.api.admin import router as admin_router
from app.api.chat import router as chat_router
from app.api.feishu import router as feishu_router

app = FastAPI(
    title="小智问答 RAG Service",
    description="运营/客服知识智能问答系统，基于 RAG + 飞书机器人",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(admin_router)
app.include_router(chat_router)
app.include_router(feishu_router)


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "xiaozhiwenda"}
