"""模板渲染工具 —— 绕过 Jinja2Templates 缓存兼容问题。"""
import os

from fastapi import Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader

_TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "templates")

_env = Environment(loader=FileSystemLoader(_TEMPLATE_DIR), autoescape=True)


def render(request: Request, template_name: str, **context) -> HTMLResponse:
    """渲染 Jinja2 模板为 HTMLResponse。"""
    context["request"] = request
    template = _env.get_template(template_name)
    html = template.render(**context)
    return HTMLResponse(html)
