"""Celery worker and beat. Jobs (notifications, reminders, imports) arrive in later milestones."""

from celery import Celery

from app.core.config import get_settings

celery_app = Celery("marches", broker=get_settings().redis_url, backend=None)
celery_app.conf.update(task_ignore_result=True, timezone="UTC", broker_connection_retry_on_startup=True)
celery_app.conf.beat_schedule = {}


@celery_app.task(name="marches.ping")
def ping() -> str:
    return "pong"


app = celery_app  # `celery -A app.worker` looks for `app` / `celery`
