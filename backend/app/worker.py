"""Celery worker and beat. Jobs (notifications, reminders, imports) arrive in later milestones."""

from celery import Celery

from app.core.config import get_settings
from app.core.heartbeat import beat

celery_app = Celery("marches", broker=get_settings().redis_url, backend=None)
celery_app.conf.update(task_ignore_result=True, timezone="UTC", broker_connection_retry_on_startup=True)
celery_app.conf.beat_schedule = {
    # Also creates the next adventure of each repeating series when its posting time arrives.
    "publish-scheduled-adventures": {"task": "marches.publish_due", "schedule": 60.0},
    "currency-resets": {"task": "marches.currency_resets", "schedule": 15 * 60.0},
    "adventure-reminders": {"task": "marches.reminders", "schedule": 60.0},
    "media-cleanup": {"task": "marches.media_cleanup", "schedule": 24 * 3600.0},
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
        beat("publish_due")
        return len(due)
    finally:
        db.close()


@celery_app.task(name="marches.currency_resets")
def currency_resets_task() -> int:
    import app.models  # noqa: F401
    from app.core.db import get_db
    from app.modules.ledger.service import apply_reset, due_resets

    db = next(get_db())
    try:
        n = 0
        for cur in due_resets(db):
            n += apply_reset(db, cur, author_id=None, only_if_due=True)  # locks the currency row
            db.commit()
        beat("currency_resets")
        return n
    finally:
        db.close()


app = celery_app  # `celery -A app.worker` looks for `app` / `celery`


@celery_app.task(name="marches.reminders")
def reminders_task() -> int:
    import app.models  # noqa: F401
    from app.core.db import get_db
    from app.modules.adventures.service import send_reminders

    db = next(get_db())
    try:
        n = send_reminders(db)
        beat("reminders")
        return n
    finally:
        db.close()


@celery_app.task(name="marches.media_cleanup")
def media_cleanup_task() -> int:
    import app.models  # noqa: F401
    from app.core.db import get_db
    from app.modules.media.router import remove_orphans

    db = next(get_db())
    try:
        return remove_orphans(db)
    finally:
        db.close()
