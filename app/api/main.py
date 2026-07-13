"""FastAPI 应用入口。"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.logging import setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    from loguru import logger

    logger.info(f"启动 xiaozhiwenda RAG 服务, 环境={settings.model_config.get('env_file', 'production')}")
    yield
    logger.info("服务关闭")


from app.admin.auth import router as auth_router
from app.admin.router import router as admin_ui_router
from app.api.admin import router as admin_router
from app.api.chat import router as chat_router
from app.api.feishu import router as feishu_router

app = FastAPI(
    title="小智问答 - 电商运营智能助手",
    description="电商运营知识智能问答系统，基于 RAG + 飞书机器人",
    version="0.1.0",
    lifespan=lifespan,
)

# 静态文件
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# API 路由
app.include_router(admin_router)
app.include_router(chat_router)
app.include_router(feishu_router)

# 管理后台页面路由
app.include_router(auth_router)
app.include_router(admin_ui_router)


@app.exception_handler(401)
async def redirect_to_login(request: Request, exc):
    """管理后台 401 → 重定向登录页；API 路由 401 → 返回 JSON 错误。"""
    if request.url.path.startswith("/admin"):
        return RedirectResponse(url="/admin/login", status_code=303)
    return JSONResponse(status_code=401, content={"detail": str(exc.detail)})


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "xiaozhiwenda"}
