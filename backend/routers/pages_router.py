"""
Pages Router — Serves Jinja2 HTML templates for the frontend.

Endpoints:
- GET /                → Landing page (login prompt if not authenticated)
- GET /dashboard       → Main dashboard with fitness charts
- GET /chat            → Chat interface with AI coach
- GET /goals           → Goals management page
- GET /workouts        → Workout history page
- GET /settings        → User settings/preferences
"""

from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from datetime import date, timedelta

from backend.models.database import get_db
from backend.models.user import User
from backend.models.goal import Goal, GoalStatus
from backend.models.workout import Workout

import os

templates_dir = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "templates")
templates = Jinja2Templates(directory=templates_dir)

router = APIRouter(tags=["pages"])


def _get_user_context(request: Request) -> dict:
    """Build base template context with user info."""
    return {
        "request": request,
        "user_id": request.session.get("user_id"),
        "user_name": request.session.get("user_name", ""),
        "user_email": request.session.get("user_email", ""),
        "authenticated": bool(request.session.get("user_id")),
    }


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Landing page."""
    ctx = _get_user_context(request)
    if ctx["authenticated"]:
        return RedirectResponse(url="/dashboard")
    return templates.TemplateResponse("index.html", ctx)


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Main dashboard with fitness metrics and charts."""
    ctx = _get_user_context(request)

    # Allow unauthenticated access in dev mode (show demo data)
    user_id = ctx.get("user_id", 1)

    # Get active goals count
    result = await db.execute(
        select(func.count(Goal.id)).where(
            Goal.user_id == user_id,
            Goal.status == GoalStatus.ACTIVE,
        )
    )
    ctx["active_goals_count"] = result.scalar() or 0

    # Get this week's workout count
    week_start = date.today() - timedelta(days=date.today().weekday())
    result = await db.execute(
        select(func.count(Workout.id)).where(
            Workout.user_id == user_id,
            Workout.completed_at >= week_start,
        )
    )
    ctx["weekly_workout_count"] = result.scalar() or 0

    return templates.TemplateResponse("dashboard.html", ctx)


@router.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    """Chat interface with the AI fitness coach."""
    ctx = _get_user_context(request)
    return templates.TemplateResponse("chat.html", ctx)


@router.get("/goals", response_class=HTMLResponse)
async def goals_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Goals management page."""
    ctx = _get_user_context(request)
    user_id = ctx.get("user_id", 1)

    result = await db.execute(
        select(Goal).where(Goal.user_id == user_id).order_by(Goal.created_at.desc())
    )
    goals = result.scalars().all()

    ctx["goals"] = goals
    ctx["active_goals"] = [g for g in goals if g.status == GoalStatus.ACTIVE]
    ctx["completed_goals"] = [g for g in goals if g.status == GoalStatus.COMPLETED]

    return templates.TemplateResponse("goals.html", ctx)


@router.get("/workouts", response_class=HTMLResponse)
async def workouts_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Workout history page."""
    ctx = _get_user_context(request)
    user_id = ctx.get("user_id", 1)

    result = await db.execute(
        select(Workout)
        .where(Workout.user_id == user_id)
        .order_by(Workout.completed_at.desc())
        .limit(50)
    )
    workouts = result.scalars().all()
    ctx["workouts"] = workouts

    return templates.TemplateResponse("workouts.html", ctx)


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """User settings and preferences page."""
    ctx = _get_user_context(request)
    user_id = ctx.get("user_id")

    if user_id:
        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if user:
            ctx["preferences"] = user.preferences or {}

    return templates.TemplateResponse("settings.html", ctx)
