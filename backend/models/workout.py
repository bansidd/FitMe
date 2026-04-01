from sqlalchemy import Column, Integer, String, Float, DateTime, Enum, ForeignKey, Text, JSON
from sqlalchemy.sql import func
from backend.models.database import Base
import enum


class WorkoutSource(str, enum.Enum):
    GOOGLE_FIT = "google_fit"
    MANUAL = "manual"
    AGENT_SUGGESTED = "agent_suggested"


class ExerciseLocation(str, enum.Enum):
    HOME = "home"
    GYM = "gym"
    OUTDOOR = "outdoor"
    PLAYGROUND = "playground"
    ANY = "any"


class EquipmentLevel(str, enum.Enum):
    NO_EQUIPMENT = "no_equipment"
    MINIMAL = "minimal"  # resistance bands, jump rope, etc.
    STANDARD = "standard"  # dumbbells, kettlebells, pull-up bar
    FULL_GYM = "full_gym"  # machines, barbells, cable systems


class Workout(Base):
    __tablename__ = "workouts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    sport = Column(String(100), nullable=False)  # e.g. basketball, swimming, general
    workout_type = Column(String(50), nullable=False)  # warmup, flexibility, strength, cardio, cooldown, full

    # Location and equipment context
    location = Column(Enum(ExerciseLocation), default=ExerciseLocation.ANY)
    equipment_level = Column(Enum(EquipmentLevel), default=EquipmentLevel.NO_EQUIPMENT)
    equipment_used = Column(JSON, default=list)  # specific items: ["dumbbells", "resistance band"]

    # Exercise details
    exercises = Column(JSON, nullable=False, default=list)
    # Each exercise: {
    #   "name": str,
    #   "description": str,
    #   "sets": int | null,
    #   "reps": int | str | null,  # "12" or "30 seconds"
    #   "duration_seconds": int | null,
    #   "rest_seconds": int | null,
    #   "equipment": str | null,
    #   "location": str,  # home, gym, outdoor, playground
    #   "target_muscles": [str],
    #   "difficulty": str,  # beginner, intermediate, advanced
    # }

    source = Column(Enum(WorkoutSource), default=WorkoutSource.MANUAL)
    duration_minutes = Column(Integer, nullable=True)
    calories_burned = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)

    completed_at = Column(DateTime, server_default=func.now())
    created_at = Column(DateTime, server_default=func.now())

    def __repr__(self):
        return f"<Workout(id={self.id}, sport={self.sport}, type={self.workout_type})>"
