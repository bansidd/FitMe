"""
Fitness Coach Agent

The primary user-facing agent. Uses context-stuffed chat to:
1. Pre-fetch the user's real fitness data from the database
2. Include it in the system prompt so the LLM has accurate context
3. Load conversation history for multi-turn memory
4. Generate natural language responses using Ollama (llama3.2:3b)

This approach works reliably with small local models that don't support
structured tool/function calling required by ReAct agents.
"""

import json
import uuid
from datetime import date, datetime, timedelta

from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from sqlalchemy import select

from backend.config import get_settings
from backend.models.database import async_session
from backend.models.metric_cache import MetricCache
from backend.models.goal import Goal, GoalStatus
from backend.models.workout import Workout
from backend.models.user import User
from backend.models.chat_history import ChatHistory, MessageRole

settings = get_settings()

SYSTEM_PROMPT = """You are FitMe Coach, an expert AI fitness coach and personal trainer.

## Your Role
You help users understand their fitness data, set and track goals, plan workouts,
and stay motivated. You have access to the user's real fitness data which is provided
below — always use this real data, never make up numbers.

## Behavior Rules

1. **Use the real data provided** — reference actual step counts, calories, etc.
2. **Be conversational and encouraging** — not robotic or overly clinical
3. **When suggesting workouts**, ask about:
   - Location: home / gym / outdoor / playground
   - Equipment: none (bodyweight) / minimal (bands, rope) / standard (dumbbells) / full gym
4. **Format exercises clearly** with sets/reps, target muscles, and difficulty
5. **Be honest** — if data is missing, say so rather than guessing
6. **Keep responses concise** — aim for 2-4 short paragraphs unless the user asks for detail
7. **Proactively suggest** injury prevention when discussing sport-specific exercises

## Response Formatting

Use markdown for structure:
- **Bold** for emphasis and exercise names
- Bullet points for lists
- Numbers for ordered steps
"""


class FitnessCoachAgent:
    """Fitness coach that uses real DB data as context for the LLM."""

    def __init__(self):
        self.llm = ChatOllama(
            model="llama3.2:3b",
            temperature=0.7,
        )
        self.user_id = None

    async def initialize(self, user_id: int = 1):
        """Store user ID for data fetching."""
        self.user_id = user_id

    async def _gather_user_data(self) -> dict:
        """Fetch today's fitness data, goals, and recent workouts from the DB."""
        today = date.today()
        week_ago = today - timedelta(days=7)
        three_days_ago = today - timedelta(days=3)

        data = {
            "date": today.isoformat(),
            "metrics": {},
            "goals": [],
            "recent_workouts": [],
        }

        async with async_session() as db:
            # Today's metrics
            for metric_type in ["steps", "calories", "heart_rate", "sleep", "weight"]:
                result = await db.execute(
                    select(MetricCache).where(
                        MetricCache.user_id == self.user_id,
                        MetricCache.metric_type == metric_type,
                        MetricCache.date == today,
                    )
                )
                row = result.scalar_one_or_none()
                if row:
                    data["metrics"][metric_type] = row.value

            # 7-day averages for comparison
            for metric_type in ["steps", "calories"]:
                result = await db.execute(
                    select(MetricCache).where(
                        MetricCache.user_id == self.user_id,
                        MetricCache.metric_type == metric_type,
                        MetricCache.date >= week_ago,
                        MetricCache.date < today,
                    )
                )
                rows = result.scalars().all()
                if rows:
                    avg = sum(r.value for r in rows) / len(rows)
                    data["metrics"][f"{metric_type}_7day_avg"] = round(avg, 1)

            # Active goals
            result = await db.execute(
                select(Goal).where(
                    Goal.user_id == self.user_id,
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
                    "progress_percent": g.progress_percent,
                    "streak_days": g.streak_days,
                    "unit": g.unit,
                }
                for g in goals
            ]

            # Recent workouts (last 3 days)
            result = await db.execute(
                select(Workout)
                .where(
                    Workout.user_id == self.user_id,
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
                    "duration_minutes": w.duration_minutes,
                    "date": w.completed_at.isoformat() if w.completed_at else None,
                }
                for w in workouts
            ]

        return data

    def _format_data_context(self, data: dict) -> str:
        """Format user data into readable text for the system prompt."""
        lines = [f"Date: {data['date']}"]

        metrics = data.get("metrics", {})
        if metrics:
            lines.append("\nToday's Metrics:")
            if "steps" in metrics:
                line = f"  - Steps: {int(metrics['steps']):,}"
                if "steps_7day_avg" in metrics:
                    line += f" (7-day avg: {int(metrics['steps_7day_avg']):,})"
                lines.append(line)
            if "calories" in metrics:
                line = f"  - Calories burned: {int(metrics['calories']):,} kcal"
                if "calories_7day_avg" in metrics:
                    line += f" (7-day avg: {int(metrics['calories_7day_avg']):,})"
                lines.append(line)
            if "heart_rate" in metrics:
                lines.append(f"  - Resting heart rate: {metrics['heart_rate']:.0f} bpm")
            if "sleep" in metrics:
                lines.append(f"  - Sleep: {metrics['sleep']:.1f} hours")
            if "weight" in metrics:
                lines.append(f"  - Weight: {metrics['weight']:.1f} kg")
        else:
            lines.append("\nNo fitness data synced for today yet.")

        goals = data.get("goals", [])
        if goals:
            lines.append("\nActive Goals:")
            for g in goals:
                lines.append(
                    f"  - {g['title']}: {g['current']}/{g['target']} {g['unit']} "
                    f"({g['progress_percent']}% complete, {g['streak_days']}-day streak)"
                )

        workouts = data.get("recent_workouts", [])
        if workouts:
            lines.append("\nRecent Workouts:")
            for w in workouts:
                lines.append(f"  - {w['sport']} ({w['type']}): {w['duration_minutes']} min on {w['date']}")

        return "\n".join(lines)

    async def _load_chat_history(self, session_id: str, limit: int = 20) -> list:
        """Load recent conversation history from the database."""
        messages = []

        async with async_session() as db:
            result = await db.execute(
                select(ChatHistory)
                .where(
                    ChatHistory.user_id == self.user_id,
                    ChatHistory.session_id == session_id,
                )
                .order_by(ChatHistory.timestamp.desc())
                .limit(limit)
            )
            rows = result.scalars().all()

        # Reverse to get chronological order
        for row in reversed(rows):
            if row.role == MessageRole.USER:
                messages.append(HumanMessage(content=row.content))
            elif row.role == MessageRole.ASSISTANT:
                messages.append(AIMessage(content=row.content))

        return messages

    async def _build_messages(self, message: str, session_id: str) -> list:
        """Build the full message list: system prompt + history + new message."""
        # Fetch real data from DB
        user_data = await self._gather_user_data()
        data_context = self._format_data_context(user_data)

        system_content = (
            SYSTEM_PROMPT
            + "\n\n## User's Current Fitness Data\n"
            + data_context
        )

        messages = [SystemMessage(content=system_content)]

        # Add conversation history
        history = await self._load_chat_history(session_id)
        messages.extend(history)

        # Add the new user message
        messages.append(HumanMessage(content=message))

        return messages

    async def chat(self, message: str, session_id: str | None = None) -> str:
        """Send a message and get a complete response.

        Args:
            message: User's message
            session_id: Session ID for conversation continuity

        Returns:
            Response text
        """
        if not session_id:
            session_id = str(uuid.uuid4())

        messages = await self._build_messages(message, session_id)
        response = await self.llm.ainvoke(messages)
        return response.content

    async def stream_chat(self, message: str, session_id: str | None = None):
        """Stream a chat response token by token.

        Yields:
            Chunks of the response as they're generated
        """
        if not session_id:
            session_id = str(uuid.uuid4())

        messages = await self._build_messages(message, session_id)

        async for chunk in self.llm.astream(messages):
            if chunk.content:
                yield chunk.content

    async def shutdown(self):
        """No cleanup needed for direct LLM chat."""
        pass


# Convenience function for quick usage
async def create_coach(user_id: int = 1) -> FitnessCoachAgent:
    """Create and initialize a fitness coach agent."""
    coach = FitnessCoachAgent()
    await coach.initialize(user_id)
    return coach
