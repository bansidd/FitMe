"""
Daily Summary Agent

Autonomous agent that runs via Celery once per day.
Uses the fitness coach's MCP server tools to:
1. Fetch today's Google Fit data (steps, calories, heart rate, sleep)
2. Compare with user's goals
3. Analyze trends (is user improving/declining?)
4. Generate a natural language daily summary
5. Store summary as a notification
"""

import asyncio
import json
import os
import sys
from datetime import date, datetime

from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage

from backend.config import get_settings

settings = get_settings()

SUMMARY_PROMPT = """You are FitMe's Daily Summary Generator. Your job is to create a 
concise, motivating daily fitness summary based on the user's real data.

You will receive the user's fitness data for today and their active goals.

Create a summary that includes:
1. **Key Metrics**: Steps, calories, heart rate, sleep — with context (e.g., "above/below average")
2. **Goal Progress**: How they're doing on active goals, streak info
3. **Highlights**: Notable achievements or areas needing attention
4. **Tomorrow's Tip**: One actionable suggestion based on the data

Keep it under 200 words. Be encouraging but honest. Use the data — don't make up numbers.
If a metric is missing, skip it rather than fabricating data.

Format as clean text (no markdown headers, since this goes into a notification).
"""


class DailySummaryAgent:
    """Generates daily fitness summaries for users."""

    def __init__(self):
        self.llm = ChatOllama(
            model="llama3.2:3b",
            temperature=0.7,
        )

    async def generate_summary(self, user_id: int) -> str:
        """Generate a daily summary for a specific user.

        Args:
            user_id: The user's database ID

        Returns:
            Natural language summary string
        """
        # Gather data from the database
        data = await self._gather_user_data(user_id)

        prompt = f"""Generate a daily fitness summary for today ({date.today().isoformat()}).

User data:
{json.dumps(data, indent=2, default=str)}

Create a personalized, concise summary based on this data."""

        response = await self.llm.ainvoke([
            SystemMessage(content=SUMMARY_PROMPT),
            HumanMessage(content=prompt),
        ])

        summary = response.content

        # Store the summary as a notification
        await self._store_notification(user_id, summary)

        return summary

    async def _gather_user_data(self, user_id: int) -> dict:
        """Gather today's fitness data and active goals for a user."""
        from sqlalchemy import select
        from backend.models.database import async_session
        from backend.models.metric_cache import MetricCache
        from backend.models.goal import Goal, GoalStatus
        from backend.models.workout import Workout
        from backend.models.user import User

        today = date.today()
        data = {
            "date": today.isoformat(),
            "metrics": {},
            "goals": [],
            "recent_workouts": [],
            "user_preferences": {},
        }

        async with async_session() as db:
            # Get user preferences
            result = await db.execute(select(User).where(User.id == user_id))
            user = result.scalar_one_or_none()
            if user and user.preferences:
                data["user_preferences"] = user.preferences

            # Get today's metrics
            for metric_type in ["steps", "calories", "heart_rate", "sleep", "weight"]:
                result = await db.execute(
                    select(MetricCache).where(
                        MetricCache.user_id == user_id,
                        MetricCache.metric_type == metric_type,
                        MetricCache.date == today,
                    )
                )
                row = result.scalar_one_or_none()
                if row:
                    data["metrics"][metric_type] = row.value

            # Get 7-day average for comparison
            from datetime import timedelta
            week_ago = today - timedelta(days=7)
            for metric_type in ["steps", "calories"]:
                result = await db.execute(
                    select(MetricCache).where(
                        MetricCache.user_id == user_id,
                        MetricCache.metric_type == metric_type,
                        MetricCache.date >= week_ago,
                        MetricCache.date < today,
                    )
                )
                rows = result.scalars().all()
                if rows:
                    avg = sum(r.value for r in rows) / len(rows)
                    data["metrics"][f"{metric_type}_7day_avg"] = round(avg, 1)

            # Get active goals
            result = await db.execute(
                select(Goal).where(
                    Goal.user_id == user_id,
                    Goal.status == GoalStatus.ACTIVE,
                )
            )
            goals = result.scalars().all()
            data["goals"] = [
                {
                    "title": g.title,
                    "type": g.goal_type.value,
                    "target": g.target_value,
                    "current": g.current_value,
                    "progress": g.progress_percent,
                    "streak": g.streak_days,
                    "unit": g.unit,
                }
                for g in goals
            ]

            # Get recent workouts (last 3 days)
            three_days_ago = today - timedelta(days=3)
            result = await db.execute(
                select(Workout)
                .where(
                    Workout.user_id == user_id,
                    Workout.completed_at >= three_days_ago,
                )
                .order_by(Workout.completed_at.desc())
                .limit(5)
            )
            workouts = result.scalars().all()
            data["recent_workouts"] = [
                {
                    "sport": w.sport,
                    "type": w.workout_type,
                    "duration": w.duration_minutes,
                    "date": w.completed_at.isoformat() if w.completed_at else None,
                }
                for w in workouts
            ]

        return data

    async def _store_notification(self, user_id: int, summary: str):
        """Store the daily summary as a notification in the database."""
        import sqlite3

        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        db_path = os.path.join(project_root, "fitme.db")

        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()

            # The notification_server creates this table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    notification_type TEXT DEFAULT 'daily_summary',
                    is_read BOOLEAN DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute(
                "INSERT INTO notifications (user_id, title, message, notification_type) VALUES (?, ?, ?, ?)",
                (user_id, f"Daily Summary — {date.today().isoformat()}", summary, "daily_summary"),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Failed to store notification: {e}")
