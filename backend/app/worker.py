"""Celery worker and beat. Jobs (notifications, reminders, imports) arrive in later milestones."""

from celery import Celery

from app.core.config import get_settings

celery_app = Celery("marches", broker=get_settings().redis_url, backend=None)
celery_app.conf.update(task_ignore_result=True, timezone="UTC", broker_connection_retry_on_startup=True)
celery_app.conf.beat_schedule = {
    "publish-scheduled-adventures": {"task": "marches.publish_due", "schedule": 60.0},
}


@celery_app.task(name="marches.ping")
def ping() -> str:
    return "pong"


@celery_app.task(name="marches.publish_due")
def publish_due_task() -> int:
    import app.models  # noqa: F401
    from app.core.db import get_db
    from app.core.events import publish
    from app.modules.adventures.service import publish_due

    db = next(get_db())
    try:
        due = publish_due(db)
        for adv in due:
            publish(adv.campaign_id, "adventures.updated", adventure_id=adv.id)
        return len(due)
    finally:
        db.close()


app = celery_app  # `celery -A app.worker` looks for `app` / `celery`
