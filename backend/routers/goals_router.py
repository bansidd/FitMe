"""
Goals Router — CRUD API for fitness goals.

Endpoints:
- GET    /api/goals           → List all goals for the user
- POST   /api/goals           → Create a new goal
- GET    /api/goals/{id}      → Get a specific goal
- PUT    /api/goals/{id}      → Update a goal
- DELETE /api/goals/{id}      → Delete a goal
- POST   /api/goals/{id}/log  → Log progress toward a goal
"""

from datetime import date, datetime

from fastapi import APIRouter, Request, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.database import get_db
from backend.models.goal import Goal, GoalStatus, GoalFrequency, GoalType

router = APIRouter(prefix="/api/goals", tags=["goals"])


# --- Pydantic schemas ---

class GoalCreate(BaseModel):
    goal_type: str = Field(..., description="Goal type: steps, calories, distance, workout_count, weight, active_minutes, sleep_hours, custom")
    title: str = Field(..., max_length=255)
    description: str | None = None
    target_value: float = Field(..., gt=0)
    unit: str = Field(..., max_length=50)
    frequency: str = Field(default="daily", description="daily, weekly, monthly")
    sport: str | None = None
    start_date: str | None = None  # ISO date string
    end_date: str | None = None


class GoalUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    target_value: float | None = None
    status: str | None = None  # active, completed, paused, failed
    end_date: str | None = None


class GoalProgress(BaseModel):
    value: float = Field(..., description="Progress value to add")
    notes: str | None = None


# --- Endpoints ---

@router.get("")
async def list_goals(
    request: Request,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """List all goals for the current user."""
    user_id = request.session.get("user_id", 1)

    query = select(Goal).where(Goal.user_id == user_id)
    if status:
        try:
            goal_status = GoalStatus(status)
            query = query.where(Goal.status == goal_status)
        except ValueError:
            pass

    query = query.order_by(Goal.created_at.desc())
    result = await db.execute(query)
    goals = result.scalars().all()

    return {
        "goals": [_goal_to_dict(g) for g in goals],
    }


@router.post("")
async def create_goal(
    request: Request,
    goal_data: GoalCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create a new fitness goal."""
    user_id = request.session.get("user_id", 1)

    try:
        goal_type = GoalType(goal_data.goal_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid goal type: {goal_data.goal_type}")

    try:
        frequency = GoalFrequency(goal_data.frequency)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid frequency: {goal_data.frequency}")

    start = date.fromisoformat(goal_data.start_date) if goal_data.start_date else date.today()
    end = date.fromisoformat(goal_data.end_date) if goal_data.end_date else None

    goal = Goal(
        user_id=user_id,
        goal_type=goal_type,
        title=goal_data.title,
        description=goal_data.description,
        target_value=goal_data.target_value,
        unit=goal_data.unit,
        frequency=frequency,
        sport=goal_data.sport,
        start_date=start,
        end_date=end,
    )
    db.add(goal)
    await db.commit()
    await db.refresh(goal)

    return {"goal": _goal_to_dict(goal)}


@router.get("/{goal_id}")
async def get_goal(
    request: Request,
    goal_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Get a specific goal by ID."""
    user_id = request.session.get("user_id", 1)

    result = await db.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
    )
    goal = result.scalar_one_or_none()

    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")

    return {"goal": _goal_to_dict(goal)}


@router.put("/{goal_id}")
async def update_goal(
    request: Request,
    goal_id: int,
    goal_data: GoalUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update a goal."""
    user_id = request.session.get("user_id", 1)

    result = await db.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
    )
    goal = result.scalar_one_or_none()

    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")

    if goal_data.title is not None:
        goal.title = goal_data.title
    if goal_data.description is not None:
        goal.description = goal_data.description
    if goal_data.target_value is not None:
        goal.target_value = goal_data.target_value
    if goal_data.status is not None:
        try:
            goal.status = GoalStatus(goal_data.status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {goal_data.status}")
    if goal_data.end_date is not None:
        goal.end_date = date.fromisoformat(goal_data.end_date)

    await db.commit()
    await db.refresh(goal)

    return {"goal": _goal_to_dict(goal)}


@router.delete("/{goal_id}")
async def delete_goal(
    request: Request,
    goal_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Delete a goal."""
    user_id = request.session.get("user_id", 1)

    result = await db.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
    )
    goal = result.scalar_one_or_none()

    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")

    await db.delete(goal)
    await db.commit()

    return {"deleted": True, "goal_id": goal_id}


@router.post("/{goal_id}/log")
async def log_progress(
    request: Request,
    goal_id: int,
    progress: GoalProgress,
    db: AsyncSession = Depends(get_db),
):
    """Log progress toward a goal. Adds the value to current_value."""
    user_id = request.session.get("user_id", 1)

    result = await db.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
    )
    goal = result.scalar_one_or_none()

    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")

    if goal.status != GoalStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="Goal is not active")

    goal.current_value += progress.value

    # Update streak
    goal.streak_days += 1
    if goal.streak_days > goal.best_streak:
        goal.best_streak = goal.streak_days

    # Check if goal is completed
    if goal.current_value >= goal.target_value:
        goal.status = GoalStatus.COMPLETED

    await db.commit()
    await db.refresh(goal)

    return {
        "goal": _goal_to_dict(goal),
        "completed": goal.status == GoalStatus.COMPLETED,
    }


def _goal_to_dict(goal: Goal) -> dict:
    """Convert a Goal model to a dictionary."""
    return {
        "id": goal.id,
        "goal_type": goal.goal_type.value if goal.goal_type else None,
        "title": goal.title,
        "description": goal.description,
        "target_value": goal.target_value,
        "current_value": goal.current_value,
        "unit": goal.unit,
        "frequency": goal.frequency.value if goal.frequency else None,
        "sport": goal.sport,
        "status": goal.status.value if goal.status else None,
        "streak_days": goal.streak_days,
        "best_streak": goal.best_streak,
        "progress_percent": goal.progress_percent,
        "start_date": goal.start_date.isoformat() if goal.start_date else None,
        "end_date": goal.end_date.isoformat() if goal.end_date else None,
        "created_at": goal.created_at.isoformat() if goal.created_at else None,
    }
