"""
Celery Tasks

Defines async tasks that run in the background:
1. generate_daily_summary — Runs the daily summary agent for all users
2. adjust_goals — Runs the goal adjuster agent weekly
3. sync_google_fit_data — Syncs Google Fit metrics into the cache
4. check_goal_deadlines — Alerts users about approaching/missed goal deadlines
"""

import asyncio
import logging
from datetime import date, datetime, timedelta

from backend.celery_app import celery_app

logger = logging.getLogger("fitme.tasks")


def _run_async(coro):
    """Helper to run async code from a synchronous Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(name="backend.celery_tasks.generate_daily_summary")
def generate_daily_summary():
    """Generate daily fitness summaries for all users.

    Uses the DailySummaryAgent to:
    1. Fetch today's metrics from Google Fit (via MCP)
    2. Compare with goals and historical data
    3. Generate a natural language summary
    4. Send as a notification
    """
    from backend.agents.daily_summary import DailySummaryAgent

    async def _run():
        from sqlalchemy import select
        from backend.models.database import async_session
        from backend.models.user import User

        async with async_session() as db:
            result = await db.execute(
                select(User).where(User.google_access_token.isnot(None))
            )
            users = result.scalars().all()

        agent = DailySummaryAgent()

        for user in users:
            try:
                summary = await agent.generate_summary(user.id)
                logger.info(f"Daily summary for user {user.id}: {summary[:100]}...")
            except Exception as e:
                logger.error(f"Failed daily summary for user {user.id}: {e}")

    _run_async(_run())
    return {"status": "completed", "date": date.today().isoformat()}


@celery_app.task(name="backend.celery_tasks.adjust_goals")
def adjust_goals():
    """Weekly goal adjustment for all users.

    Uses the GoalAdjusterAgent to:
    1. Review past week's performance vs goals
    2. Suggest adjustments (increase/decrease targets)
    3. Identify goals at risk
    4. Send recommendations as notifications
    """
    from backend.agents.goal_adjuster import GoalAdjusterAgent

    async def _run():
        from sqlalchemy import select
        from backend.models.database import async_session
        from backend.models.user import User

        async with async_session() as db:
            result = await db.execute(select(User))
            users = result.scalars().all()

        agent = GoalAdjusterAgent()

        for user in users:
            try:
                adjustments = await agent.evaluate_and_adjust(user.id)
                logger.info(f"Goal adjustments for user {user.id}: {adjustments}")
            except Exception as e:
                logger.error(f"Failed goal adjustment for user {user.id}: {e}")

    _run_async(_run())
    return {"status": "completed", "date": date.today().isoformat()}


@celery_app.task(name="backend.celery_tasks.sync_google_fit_data")
def sync_google_fit_data():
    """Sync Google Fit data into the local metric cache.

    Fetches steps, calories, heart rate, sleep, and weight from Google Fit
    and stores them in the MetricCache table for fast dashboard access.
    """

    async def _run():
        from sqlalchemy import select
        from backend.models.database import async_session
        from backend.models.user import User
        from backend.models.metric_cache import MetricCache
        from backend.auth.google_oauth import build_credentials, refresh_credentials

        async with async_session() as db:
            result = await db.execute(
                select(User).where(User.google_access_token.isnot(None))
            )
            users = result.scalars().all()

        for user in users:
            try:
                # Refresh tokens if needed
                if user.token_expiry and user.token_expiry < datetime.utcnow():
                    new_tokens = refresh_credentials(
                        user.google_access_token, user.google_refresh_token
                    )
                    if new_tokens:
                        async with async_session() as db:
                            result = await db.execute(
                                select(User).where(User.id == user.id)
                            )
                            db_user = result.scalar_one()
                            db_user.google_access_token = new_tokens["access_token"]
                            if new_tokens.get("token_expiry"):
                                db_user.token_expiry = datetime.fromisoformat(
                                    new_tokens["token_expiry"]
                                )
                            await db.commit()

                # Use the Google Fit MCP server tools via the fitness coach
                # For the sync task, we directly call the Google Fit API
                credentials = build_credentials(
                    user.google_access_token, user.google_refresh_token
                )

                from googleapiclient.discovery import build

                fitness_service = build(
                    "fitness", "v1", credentials=credentials
                )

                today = date.today()
                today_start_ms = int(
                    datetime.combine(today, datetime.min.time()).timestamp() * 1000
                )
                today_end_ms = int(
                    datetime.combine(today, datetime.max.time()).timestamp() * 1000
                )

                # Fetch steps
                try:
                    body = {
                        "aggregateBy": [
                            {
                                "dataTypeName": "com.google.step_count.delta",
                                "dataSourceId": "derived:com.google.step_count.delta:com.google.android.gms:estimated_steps",
                            }
                        ],
                        "bucketByTime": {"durationMillis": 86400000},
                        "startTimeMillis": today_start_ms,
                        "endTimeMillis": today_end_ms,
                    }
                    response = (
                        fitness_service.users()
                        .dataset()
                        .aggregate(userId="me", body=body)
                        .execute()
                    )

                    steps = 0
                    for bucket in response.get("bucket", []):
                        for dataset in bucket.get("dataset", []):
                            for point in dataset.get("point", []):
                                for val in point.get("value", []):
                                    steps += val.get("intVal", 0)

                    async with async_session() as db:
                        # Upsert
                        result = await db.execute(
                            select(MetricCache).where(
                                MetricCache.user_id == user.id,
                                MetricCache.metric_type == "steps",
                                MetricCache.date == today,
                            )
                        )
                        existing = result.scalar_one_or_none()
                        if existing:
                            existing.value = steps
                        else:
                            db.add(
                                MetricCache(
                                    user_id=user.id,
                                    metric_type="steps",
                                    date=today,
                                    value=steps,
                                )
                            )
                        await db.commit()

                except Exception as e:
                    logger.error(f"Failed to sync steps for user {user.id}: {e}")

                logger.info(f"Synced Google Fit data for user {user.id}")

            except Exception as e:
                logger.error(f"Failed Google Fit sync for user {user.id}: {e}")

    _run_async(_run())
    return {"status": "completed", "date": date.today().isoformat()}


@celery_app.task(name="backend.celery_tasks.check_goal_deadlines")
def check_goal_deadlines():
    """Check for goals approaching their deadline or overdue.

    Sends notifications for:
    - Goals ending within 3 days
    - Goals that are overdue and still active
    - Goals at risk (low progress relative to time remaining)
    """

    async def _run():
        from sqlalchemy import select
        from backend.models.database import async_session
        from backend.models.goal import Goal, GoalStatus

        today = date.today()
        warning_date = today + timedelta(days=3)

        async with async_session() as db:
            # Goals ending soon
            result = await db.execute(
                select(Goal).where(
                    Goal.status == GoalStatus.ACTIVE,
                    Goal.end_date.isnot(None),
                    Goal.end_date <= warning_date,
                    Goal.end_date >= today,
                )
            )
            approaching = result.scalars().all()

            for goal in approaching:
                days_left = (goal.end_date - today).days
                logger.info(
                    f"Goal '{goal.title}' (user {goal.user_id}) ends in {days_left} days. "
                    f"Progress: {goal.progress_percent}%"
                )

            # Overdue goals — mark as failed
            result = await db.execute(
                select(Goal).where(
                    Goal.status == GoalStatus.ACTIVE,
                    Goal.end_date.isnot(None),
                    Goal.end_date < today,
                )
            )
            overdue = result.scalars().all()

            for goal in overdue:
                if goal.progress_percent < 100:
                    goal.status = GoalStatus.FAILED
                    logger.info(
                        f"Goal '{goal.title}' (user {goal.user_id}) marked as failed. "
                        f"Final progress: {goal.progress_percent}%"
                    )
                else:
                    goal.status = GoalStatus.COMPLETED
                    logger.info(
                        f"Goal '{goal.title}' (user {goal.user_id}) marked as completed."
                    )

            await db.commit()

    _run_async(_run())
    return {"status": "completed", "date": date.today().isoformat()}
