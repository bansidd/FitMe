"""
Goal Adjuster Agent

Autonomous agent that runs weekly via Celery.
Evaluates user's goal performance and suggests adjustments:
1. Analyzes past week's progress across all active goals
2. Identifies goals that are too easy (consistently exceeded)
3. Identifies goals that are too hard (consistently missed)
4. Suggests specific target adjustments
5. Sends recommendations as notifications
"""

import asyncio
import json
import os
from datetime import date, timedelta

from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage

from backend.config import get_settings

settings = get_settings()

ADJUSTER_PROMPT = """You are FitMe's Goal Adjustment Specialist. Your job is to review
a user's weekly performance against their fitness goals and suggest adjustments.

Evaluation criteria:
- If the user hit their goal 6-7 days this week → goal may be too easy, suggest increase (5-15%)
- If the user hit their goal 4-5 days → good target, keep as is
- If the user hit their goal 2-3 days → might be slightly ambitious, suggest small decrease (5-10%)
- If the user hit their goal 0-1 days → goal is too hard, suggest significant decrease (15-25%)
- Consider the user's streak — long streaks suggest consistency

Always be encouraging. Frame decreases as "optimizing for sustainability" not failure.
Frame increases as "leveling up".

Return your analysis as JSON:
{
  "adjustments": [
    {
      "goal_id": 1,
      "goal_title": "Goal name",
      "current_target": 10000,
      "suggested_target": 11000,
      "change_percent": 10,
      "direction": "increase",
      "reasoning": "Why this adjustment makes sense"
    }
  ],
  "overall_assessment": "Brief overall assessment of the user's week",
  "motivation_message": "A personalized motivational message"
}
"""


class GoalAdjusterAgent:
    """Evaluates and adjusts user fitness goals based on performance."""

    def __init__(self):
        self.llm = ChatOllama(
            model="llama3.2:3b",
            temperature=0.5,
        )

    async def evaluate_and_adjust(self, user_id: int) -> dict:
        """Evaluate a user's goals and suggest adjustments.

        Args:
            user_id: The user's database ID

        Returns:
            Dict with suggested adjustments
        """
        data = await self._gather_performance_data(user_id)

        if not data["goals"]:
            return {"adjustments": [], "overall_assessment": "No active goals to evaluate."}

        prompt = f"""Review this user's weekly goal performance and suggest adjustments.

Performance data for the week of {data['week_start']} to {data['week_end']}:
{json.dumps(data, indent=2, default=str)}

Provide specific, data-driven adjustment suggestions."""

        response = await self.llm.ainvoke([
            SystemMessage(content=ADJUSTER_PROMPT),
            HumanMessage(content=prompt),
        ])

        # Parse the response
        try:
            content = response.content
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]
            result = json.loads(content.strip())
        except (json.JSONDecodeError, IndexError):
            result = {
                "adjustments": [],
                "overall_assessment": response.content,
                "parse_error": True,
            }

        # Store as notification
        await self._store_notification(user_id, result)

        return result

    async def _gather_performance_data(self, user_id: int) -> dict:
        """Gather weekly performance data for goal evaluation."""
        from sqlalchemy import select
        from backend.models.database import async_session
        from backend.models.goal import Goal, GoalStatus
        from backend.models.metric_cache import MetricCache

        today = date.today()
        week_start = today - timedelta(days=7)

        data = {
            "week_start": week_start.isoformat(),
            "week_end": today.isoformat(),
            "goals": [],
        }

        async with async_session() as db:
            # Get active goals
            result = await db.execute(
                select(Goal).where(
                    Goal.user_id == user_id,
                    Goal.status == GoalStatus.ACTIVE,
                )
            )
            goals = result.scalars().all()

            for goal in goals:
                goal_data = {
                    "goal_id": goal.id,
                    "title": goal.title,
                    "type": goal.goal_type.value,
                    "target": goal.target_value,
                    "current": goal.current_value,
                    "unit": goal.unit,
                    "frequency": goal.frequency.value,
                    "streak": goal.streak_days,
                    "best_streak": goal.best_streak,
                    "progress_percent": goal.progress_percent,
                    "daily_values": [],
                    "days_met": 0,
                }

                # Get daily metric values for the past week
                metric_type_map = {
                    "steps": "steps",
                    "calories": "calories",
                    "distance": "distance",
                    "active_minutes": "active_minutes",
                    "sleep_hours": "sleep",
                    "weight": "weight",
                }

                metric_type = metric_type_map.get(goal.goal_type.value)
                if metric_type:
                    result = await db.execute(
                        select(MetricCache).where(
                            MetricCache.user_id == user_id,
                            MetricCache.metric_type == metric_type,
                            MetricCache.date >= week_start,
                            MetricCache.date <= today,
                        ).order_by(MetricCache.date.asc())
                    )
                    daily_metrics = result.scalars().all()

                    for m in daily_metrics:
                        goal_data["daily_values"].append({
                            "date": m.date.isoformat(),
                            "value": m.value,
                            "met_target": m.value >= goal.target_value,
                        })

                    goal_data["days_met"] = sum(
                        1 for d in goal_data["daily_values"] if d["met_target"]
                    )

                data["goals"].append(goal_data)

        return data

    async def _store_notification(self, user_id: int, result: dict):
        """Store the goal adjustment as a notification."""
        import sqlite3

        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        db_path = os.path.join(project_root, "fitme.db")

        try:
            assessment = result.get("overall_assessment", "Weekly goal review completed.")
            motivation = result.get("motivation_message", "")
            message = f"{assessment}\n\n{motivation}"

            adjustments = result.get("adjustments", [])
            if adjustments:
                message += "\n\nSuggested adjustments:"
                for adj in adjustments:
                    direction = adj.get("direction", "keep")
                    change = adj.get("change_percent", 0)
                    title = adj.get("goal_title", "Goal")
                    message += f"\n- {title}: {direction} by {change}%"

            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    notification_type TEXT DEFAULT 'goal_adjustment',
                    is_read BOOLEAN DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute(
                "INSERT INTO notifications (user_id, title, message, notification_type) VALUES (?, ?, ?, ?)",
                (user_id, f"Weekly Goal Review — {date.today().isoformat()}", message, "goal_adjustment"),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Failed to store goal adjustment notification: {e}")
