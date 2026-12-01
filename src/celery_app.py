from celery import Celery
from celery.schedules import crontab

from src.config import settings

celery_app = Celery(
    "online_cinema",
    broker=settings.redis_url(0),
    backend=settings.redis_url(1),
    include=["src.tasks.email", "src.tasks.cleanup"],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    beat_schedule={
        "cleanup-expired-tokens": {
            "task": "tokens.cleanup_expired",
            "schedule": crontab(minute=0),
        },
    },
)
