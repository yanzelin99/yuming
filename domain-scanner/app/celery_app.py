"""
Celery配置 - 异步任务队列
"""
from celery import Celery
from app.config import settings

# 创建Celery应用
celery_app = Celery(
    "domain_scanner",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks"]
)

# Celery配置
celery_app.conf.update(
    # 任务配置
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,

    # 任务路由
    task_routes={
        "app.tasks.scan_task": {"queue": "celery"},
        "app.tasks.pause_task": {"queue": "celery"},
        "app.tasks.resume_task": {"queue": "celery"},
    },

    # 任务限流
    task_soft_time_limit=3600,  # 1小时软限制
    task_time_limit=7200,  # 2小时硬限制

    # Worker配置
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=100,

    # 结果过期时间
    result_expires=86400,  # 24小时

    # 任务追踪
    task_track_started=True,
    task_send_sent_event=True,
)