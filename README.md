# FitMe

AI Fitness Coach powered by LangChain agents, MCP servers, and Google Fit.

## What it does

- Connects to **Google Fit** to pull real fitness data (steps, heart rate, calories, sleep, weight)
- Uses **LangChain + LangGraph** agents with **MCP servers** (Model Context Protocol) for an AI fitness coach
- Dynamically searches the web for sport-specific exercises for ANY sport
- Segregates exercises by **equipment** (no_equipment / minimal / standard / full_gym) and **location** (home / gym / outdoor / playground)
- Curated exercise database for 20 sports + web search fallback
- Autonomous agents for daily summaries and weekly goal adjustments via **Celery + Redis**
- Web frontend with Jinja2 + HTMX + Chart.js

## Architecture

```
User <-> FastAPI (Jinja2 + HTMX) <-> LangGraph ReAct Agent <-> 6 MCP Servers
                                                                  |
                                            Google Fit | Web Search | Workout Planner
                                            Goal Tracker | Analysis | Notifications
```

**LLM**: Google Gemini 2.0 Flash (free tier)
**Web Search**: Tavily (primary) + DuckDuckGo (fallback)
**Task Queue**: Celery + Redis

## Setup

### 1. Prerequisites

- Python 3.11+
- Redis (for Celery)
- Google Cloud project with Google Fit API enabled

### 2. Google Cloud Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project (or use existing)
3. Enable these APIs:
   - **Fitness API**
   - **People API** (for user info)
4. Go to **Credentials** > **Create Credentials** > **OAuth 2.0 Client ID**
   - Application type: **Web application**
   - Authorized redirect URIs: `http://localhost:8000/auth/google/callback`
5. Download the client ID and secret

### 3. Get API Keys

- **Google Gemini**: Get a free key at [Google AI Studio](https://aistudio.google.com/apikey)
- **Tavily** (optional): Get a free key at [tavily.com](https://tavily.com/) — 1000 searches/month free

### 4. Install

```bash
# Clone and enter the project
cd fitme

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt

# Copy environment template and fill in your keys
cp .env.example .env
# Edit .env with your API keys
```

### 5. Configure `.env`

```
GOOGLE_API_KEY=your-gemini-api-key
TAVILY_API_KEY=your-tavily-key
GOOGLE_CLIENT_ID=your-oauth-client-id
GOOGLE_CLIENT_SECRET=your-oauth-client-secret
APP_SECRET_KEY=generate-a-random-secret
```

### 6. Run

```bash
# Start the web app
python -m backend.main

# In a separate terminal — start Celery worker (for background tasks)
celery -A backend.celery_app worker --loglevel=info

# In another terminal — start Celery beat (for scheduled tasks)
celery -A backend.celery_app beat --loglevel=info
```

Then open `http://localhost:8000` in your browser.

### 7. Database Migrations (optional)

```bash
# Generate a migration after model changes
alembic revision --autogenerate -m "description of change"

# Apply migrations
alembic upgrade head
```

## Project Structure

```
fitme/
├── backend/
│   ├── main.py                    # FastAPI entry point
│   ├── config.py                  # Pydantic settings
│   ├── celery_app.py              # Celery configuration
│   ├── celery_tasks.py            # Background tasks
│   ├── auth/
│   │   └── google_oauth.py        # Google OAuth2 flow
│   ├── models/                    # SQLAlchemy models
│   │   ├── user.py
│   │   ├── goal.py
│   │   ├── workout.py
│   │   ├── metric_cache.py
│   │   └── chat_history.py
│   ├── mcp_servers/               # 6 MCP servers (37 tools total)
│   │   ├── google_fit_server.py   # 7 tools — real fitness data
│   │   ├── web_search_server.py   # 6 tools — Tavily + DDG
│   │   ├── workout_planner_server.py  # 6 tools — exercise generation
│   │   ├── goal_tracker_server.py # 6 tools — goal CRUD + streaks
│   │   ├── analysis_server.py     # 6 tools — trends, correlations
│   │   └── notification_server.py # 6 tools — reminders, alerts
│   ├── agents/
│   │   ├── fitness_coach.py       # Main ReAct agent (user-facing)
│   │   ├── sport_researcher.py    # Sub-agent for web search structuring
│   │   ├── daily_summary.py       # Autonomous daily summary agent
│   │   └── goal_adjuster.py       # Autonomous weekly goal adjuster
│   └── routers/
│       ├── auth_router.py         # OAuth endpoints
│       ├── chat_router.py         # WebSocket chat + history
│       ├── dashboard_router.py    # Metrics API for charts
│       ├── goals_router.py        # Goals CRUD
│       └── pages_router.py        # HTML page serving
├── frontend/
│   ├── templates/                 # Jinja2 templates
│   │   ├── base.html
│   │   ├── index.html             # Landing page
│   │   ├── dashboard.html         # Metrics dashboard
│   │   ├── chat.html              # AI coach chat
│   │   ├── goals.html             # Goal management
│   │   ├── workouts.html          # Workout history
│   │   └── settings.html          # User preferences
│   └── static/
│       ├── css/style.css          # Dark theme styles
│       └── js/
│           ├── chat.js            # WebSocket chat client
│           └── charts.js          # Chart.js dashboard charts
├── data/
│   └── sport_exercises.json       # Curated DB for 20 sports
├── alembic/                       # Database migrations
├── requirements.txt
├── .env.example
└── .gitignore
```

## Supported Sports (Curated DB)

Basketball, Soccer, Tennis, Swimming, Running, Cricket, Baseball, Volleyball, Boxing, MMA, Cycling, Yoga, CrossFit, Rock Climbing, Badminton, Table Tennis, Golf, Rowing, Martial Arts, Hockey

Any sport not in this list triggers automatic web search for exercises.
