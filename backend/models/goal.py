from sqlalchemy import Column, Integer, String, Float, Date, DateTime, Enum, ForeignKey, Text
from sqlalchemy.sql import func
from backend.models.database import Base
import enum


class GoalStatus(str, enum.Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    PAUSED = "paused"
    FAILED = "failed"


class GoalFrequency(str, enum.Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class GoalType(str, enum.Enum):
    STEPS = "steps"
    CALORIES = "calories"
    DISTANCE = "distance"
    WORKOUT_COUNT = "workout_count"
    WEIGHT = "weight"
    ACTIVE_MINUTES = "active_minutes"
    SLEEP_HOURS = "sleep_hours"
    CUSTOM = "custom"


class Goal(Base):
    __tablename__ = "goals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    goal_type = Column(Enum(GoalType), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    target_value = Column(Float, nullable=False)
    current_value = Column(Float, default=0.0)
    unit = Column(String(50), nullable=False)  # steps, kcal, km, kg, minutes, hours

    frequency = Column(Enum(GoalFrequency), default=GoalFrequency.DAILY)
    sport = Column(String(100), nullable=True)  # sport-specific goals

    status = Column(Enum(GoalStatus), default=GoalStatus.ACTIVE)
    streak_days = Column(Integer, default=0)
    best_streak = Column(Integer, default=0)

    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=True)

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<Goal(id={self.id}, type={self.goal_type}, target={self.target_value})>"

    @property
    def progress_percent(self) -> float:
        if self.target_value == 0:
            return 100.0
        return min(round((self.current_value / self.target_value) * 100, 1), 100.0)
