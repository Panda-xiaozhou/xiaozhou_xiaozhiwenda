"""后台管理认证 —— 简单 Cookie + 服务端 Token 方案。"""
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.admin.template_utils import render
from app.core.config import settings

router = APIRouter()

# 服务端 token 存储：token → {"username": str, "expire": float}
_sessions: dict[str, dict] = {}

TOKEN_TTL = 3600 * 24  # 24 小时


def _cleanup_sessions():
    """清理过期 session。"""
    now = time.time()
    expired = [t for t, v in _sessions.items() if v["expire"] < now]
    for t in expired:
        del _sessions[t]


async def require_auth(request: Request):
    """FastAPI 依赖注入 —— 校验管理员登录态。"""
    _cleanup_sessions()
    token = request.cookies.get("admin_token", "")
    session = _sessions.get(token)
    if not session or session["expire"] < time.time():
        raise HTTPException(status_code=401, detail="请先登录")
    request.state.admin_user = session["username"]
    return session["username"]


@router.get("/admin/login")
async def login_page(request: Request):
    return render(request, "login.html")


@router.post("/admin/login")
async def login_action(request: Request):
    form = await request.form()
    username = form.get("username", "")
    password = form.get("password", "")

    if username == settings.admin_username and password == settings.admin_password:
        token = secrets.token_hex(32)
        _sessions[token] = {"username": username, "expire": time.time() + TOKEN_TTL}
        response = RedirectResponse(url="/admin/dashboard", status_code=303)
        response.set_cookie("admin_token", token, httponly=True, max_age=TOKEN_TTL)
        return response

    return render(request, "login.html", error="账号或密码错误")


@router.get("/admin/logout")
async def logout(request: Request):
    token = request.cookies.get("admin_token", "")
    _sessions.pop(token, None)
    response = RedirectResponse(url="/admin/login")
    response.delete_cookie("admin_token")
    return response
