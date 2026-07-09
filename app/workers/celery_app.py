"""Celery 应用配置。"""
from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "xiaozhiwenda",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=600,  # 单任务最长时间 10 分钟
    task_soft_time_limit=540,
    worker_prefetch_multiplier=1,
)

# 自动发现任务
celery_app.autodiscover_tasks(["app.workers"])
