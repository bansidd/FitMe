"""
FitMe — AI Fitness Coach Application

Main FastAPI entry point. Sets up:
- Session middleware (for auth)
- Static file serving (CSS, JS)
- Jinja2 template rendering
- All API routers
- Database initialization on startup
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from backend.config import get_settings
from backend.models.database import init_db

from backend.routers.auth_router import router as auth_router
from backend.routers.chat_router import router as chat_router
from backend.routers.dashboard_router import router as dashboard_router
from backend.routers.goals_router import router as goals_router
from backend.routers.pages_router import router as pages_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown logic."""
    # Startup: create DB tables
    await init_db()
    print("FitMe started — database initialized")
    yield
    # Shutdown: cleanup
    print("FitMe shutting down")


app = FastAPI(
    title="FitMe",
    description="AI Fitness Coach powered by LangChain agents and MCP servers",
    version="0.1.0",
    lifespan=lifespan,
)

# Session middleware for auth cookies
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.app_secret_key,
    session_cookie="fitme_session",
    max_age=60 * 60 * 24 * 7,  # 1 week
)

# Static files (CSS, JS)
static_dir = os.path.join(os.path.dirname(__file__), "..", "frontend", "static")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")

# Register routers
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(dashboard_router)
app.include_router(goals_router)
app.include_router(pages_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=True,
    )
