"""
Celery Application Configuration

Sets up Celery with Redis as broker and backend.
Configures periodic tasks (beat schedule) for autonomous agents.
"""

from celery import Celery
from celery.schedules import crontab
from backend.config import get_settings

settings = get_settings()

celery_app = Celery(
    "fitme",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["backend.celery_tasks"],
)

celery_app.conf.update(
    # Serialization
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",

    # Timezone
    timezone="UTC",
    enable_utc=True,

    # Task settings
    task_track_started=True,
    task_time_limit=300,  # 5 minutes max per task
    task_soft_time_limit=240,  # Soft limit at 4 minutes

    # Beat schedule — periodic autonomous agent tasks
    beat_schedule={
        # Daily summary: runs every day at 9 PM UTC
        "daily-fitness-summary": {
            "task": "backend.celery_tasks.generate_daily_summary",
            "schedule": crontab(hour=21, minute=0),
            "args": (),
        },

        # Goal adjustment: runs every Sunday at 10 AM UTC
        "weekly-goal-adjustment": {
            "task": "backend.celery_tasks.adjust_goals",
            "schedule": crontab(hour=10, minute=0, day_of_week="sunday"),
            "args": (),
        },

        # Sync Google Fit data: every 2 hours during daytime
        "sync-google-fit": {
            "task": "backend.celery_tasks.sync_google_fit_data",
            "schedule": crontab(minute=0, hour="8-22/2"),
            "args": (),
        },

        # Check goal deadlines: daily at 8 AM UTC
        "check-goal-deadlines": {
            "task": "backend.celery_tasks.check_goal_deadlines",
            "schedule": crontab(hour=8, minute=0),
            "args": (),
        },
    },
)
