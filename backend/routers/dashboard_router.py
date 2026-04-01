"""
Dashboard Router — Metrics data API for the dashboard charts.

Endpoints:
- GET  /api/dashboard/summary       → Today's fitness summary
- GET  /api/dashboard/steps         → Step data for chart (7/14/30 days)
- GET  /api/dashboard/heart-rate    → Heart rate data for chart
- GET  /api/dashboard/calories      → Calorie data for chart
- GET  /api/dashboard/sleep         → Sleep data for chart
- GET  /api/dashboard/weight        → Weight data for chart
- GET  /api/dashboard/trends        → All metrics trend overview
- POST /api/dashboard/sync          → Manual Google Fit data sync
"""

import asyncio
import logging
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Request, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.database import get_db
from backend.models.metric_cache import MetricCache
from backend.models.user import User
from backend.auth.google_oauth import build_credentials, refresh_credentials

logger = logging.getLogger("fitme.dashboard")

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


async def _get_metric_data(
    db: AsyncSession,
    user_id: int,
    metric_type: str,
    days: int,
) -> list[dict]:
    """Fetch cached metric data for a given period."""
    start_date = date.today() - timedelta(days=days)

    result = await db.execute(
        select(MetricCache)
        .where(
            MetricCache.user_id == user_id,
            MetricCache.metric_type == metric_type,
            MetricCache.date >= start_date,
        )
        .order_by(MetricCache.date.asc())
    )
    rows = result.scalars().all()

    return [
        {
            "date": row.date.isoformat(),
            "value": row.value,
            "raw_data": row.raw_data,
        }
        for row in rows
    ]


@router.get("/summary")
async def get_summary(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Get today's fitness summary — all key metrics at a glance."""
    user_id = request.session.get("user_id", 1)
    today = date.today()

    metrics = {}
    for metric_type in ["steps", "calories", "heart_rate", "sleep", "weight"]:
        result = await db.execute(
            select(MetricCache)
            .where(
                MetricCache.user_id == user_id,
                MetricCache.metric_type == metric_type,
                MetricCache.date == today,
            )
        )
        row = result.scalar_one_or_none()
        metrics[metric_type] = row.value if row else None

    # Get user preferences for context
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    step_goal = 10000
    if user and user.preferences:
        step_goal = user.preferences.get("daily_step_goal", 10000)

    return {
        "date": today.isoformat(),
        "metrics": metrics,
        "step_goal": step_goal,
        "step_progress": round((metrics.get("steps", 0) or 0) / step_goal * 100, 1),
    }


@router.get("/steps")
async def get_steps(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    db: AsyncSession = Depends(get_db),
):
    """Get step count data for charting."""
    user_id = request.session.get("user_id", 1)
    data = await _get_metric_data(db, user_id, "steps", days)
    return {"metric": "steps", "days": days, "data": data}


@router.get("/heart-rate")
async def get_heart_rate(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    db: AsyncSession = Depends(get_db),
):
    """Get heart rate data for charting."""
    user_id = request.session.get("user_id", 1)
    data = await _get_metric_data(db, user_id, "heart_rate", days)
    return {"metric": "heart_rate", "days": days, "data": data}


@router.get("/calories")
async def get_calories(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    db: AsyncSession = Depends(get_db),
):
    """Get calorie data for charting."""
    user_id = request.session.get("user_id", 1)
    data = await _get_metric_data(db, user_id, "calories", days)
    return {"metric": "calories", "days": days, "data": data}


@router.get("/sleep")
async def get_sleep(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    db: AsyncSession = Depends(get_db),
):
    """Get sleep data for charting."""
    user_id = request.session.get("user_id", 1)
    data = await _get_metric_data(db, user_id, "sleep", days)
    return {"metric": "sleep", "days": days, "data": data}


@router.get("/weight")
async def get_weight(
    request: Request,
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    """Get weight data for charting."""
    user_id = request.session.get("user_id", 1)
    data = await _get_metric_data(db, user_id, "weight", days)
    return {"metric": "weight", "days": days, "data": data}


@router.get("/trends")
async def get_trends(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Get trend overview — compare this week vs last week for all metrics."""
    user_id = request.session.get("user_id", 1)
    today = date.today()

    this_week_start = today - timedelta(days=today.weekday())
    last_week_start = this_week_start - timedelta(days=7)

    trends = {}
    for metric_type in ["steps", "calories", "sleep", "active_minutes"]:
        # This week
        result = await db.execute(
            select(MetricCache)
            .where(
                MetricCache.user_id == user_id,
                MetricCache.metric_type == metric_type,
                MetricCache.date >= this_week_start,
                MetricCache.date <= today,
            )
        )
        this_week = result.scalars().all()
        this_avg = sum(r.value for r in this_week) / len(this_week) if this_week else 0

        # Last week
        result = await db.execute(
            select(MetricCache)
            .where(
                MetricCache.user_id == user_id,
                MetricCache.metric_type == metric_type,
                MetricCache.date >= last_week_start,
                MetricCache.date < this_week_start,
            )
        )
        last_week = result.scalars().all()
        last_avg = sum(r.value for r in last_week) / len(last_week) if last_week else 0

        change_pct = 0
        if last_avg > 0:
            change_pct = round(((this_avg - last_avg) / last_avg) * 100, 1)

        trends[metric_type] = {
            "this_week_avg": round(this_avg, 1),
            "last_week_avg": round(last_avg, 1),
            "change_percent": change_pct,
            "direction": "up" if change_pct > 0 else "down" if change_pct < 0 else "flat",
        }

    return {"trends": trends}


# --- Google Fit Manual Sync ---

METRIC_DATA_TYPES = {
    "steps": {"dataTypeName": "com.google.step_count.delta", "value_key": "intVal"},
    "calories": {"dataTypeName": "com.google.calories.expended", "value_key": "fpVal"},
    "heart_rate": {"dataTypeName": "com.google.heart_rate.bpm", "value_key": "fpVal"},
    "sleep": {"dataTypeName": "com.google.sleep.segment", "value_key": "sleep"},
    "weight": {"dataTypeName": "com.google.weight", "value_key": "fpVal"},
}


def _fetch_all_metrics_sync(access_token: str, refresh_token: str, days: int = 7) -> dict:
    """Fetch all metrics from Google Fit API (synchronous, runs in thread)."""
    from googleapiclient.discovery import build as google_build

    credentials = build_credentials(access_token, refresh_token)
    fitness_service = google_build("fitness", "v1", credentials=credentials)

    today = date.today()
    start_date = today - timedelta(days=days - 1)
    start_ms = int(datetime.combine(start_date, datetime.min.time()).timestamp() * 1000)
    end_ms = int(datetime.combine(today, datetime.max.time()).timestamp() * 1000)

    results = {}
    errors = {}

    for metric_type, config in METRIC_DATA_TYPES.items():
        try:
            body = {
                "aggregateBy": [{"dataTypeName": config["dataTypeName"]}],
                "bucketByTime": {"durationMillis": 86400000},
                "startTimeMillis": start_ms,
                "endTimeMillis": end_ms,
            }
            response = (
                fitness_service.users()
                .dataset()
                .aggregate(userId="me", body=body)
                .execute()
            )

            daily_values = []
            for bucket in response.get("bucket", []):
                bucket_start = int(bucket["startTimeMillis"])
                day_date = datetime.fromtimestamp(bucket_start / 1000).strftime("%Y-%m-%d")

                if metric_type == "sleep":
                    total_minutes = 0
                    for dataset in bucket.get("dataset", []):
                        for point in dataset.get("point", []):
                            start_ns = int(point.get("startTimeNanos", 0))
                            end_ns = int(point.get("endTimeNanos", 0))
                            total_minutes += (end_ns - start_ns) / 1e9 / 60
                    daily_values.append({"date": day_date, "value": round(total_minutes / 60, 1)})
                else:
                    value = 0
                    for dataset in bucket.get("dataset", []):
                        for point in dataset.get("point", []):
                            for val in point.get("value", []):
                                value += val.get(config["value_key"], 0)
                    daily_values.append({"date": day_date, "value": value})

            results[metric_type] = daily_values
        except Exception as e:
            errors[metric_type] = str(e)
            logger.warning(f"Failed to fetch {metric_type} from Google Fit: {e}")

    return {"results": results, "errors": errors}


@router.post("/sync")
async def sync_google_fit(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Manually sync Google Fit data into the local MetricCache."""
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse(status_code=401, content={"status": "error", "message": "Not authenticated"})

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user or not user.google_access_token:
        return JSONResponse(status_code=400, content={"status": "error", "message": "Google Fit not connected."})

    # Refresh tokens if expired
    access_token = user.google_access_token
    refresh_token = user.google_refresh_token

    if user.token_expiry and user.token_expiry < datetime.utcnow():
        new_tokens = refresh_credentials(access_token, refresh_token)
        if new_tokens:
            access_token = new_tokens["access_token"]
            user.google_access_token = access_token
            if new_tokens.get("token_expiry"):
                user.token_expiry = datetime.fromisoformat(new_tokens["token_expiry"])
            await db.commit()
        else:
            return JSONResponse(status_code=401, content={"status": "error", "message": "Token refresh failed. Please re-authenticate."})

    # Fetch from Google Fit (in thread to avoid blocking event loop)
    try:
        fetch_result = await asyncio.to_thread(_fetch_all_metrics_sync, access_token, refresh_token)
    except Exception as e:
        logger.error(f"Google Fit sync failed for user {user_id}: {e}")
        return JSONResponse(
            status_code=502,
            content={"status": "error", "message": f"Google Fit API request failed: {e}"},
        )

    api_results = fetch_result["results"]
    api_errors = fetch_result["errors"]

    # Upsert into MetricCache
    upserted_count = 0
    for metric_type, daily_values in api_results.items():
        for entry in daily_values:
            entry_date = date.fromisoformat(entry["date"])
            entry_value = entry["value"]

            if metric_type == "weight" and entry_value == 0:
                continue

            result = await db.execute(
                select(MetricCache).where(
                    MetricCache.user_id == user_id,
                    MetricCache.metric_type == metric_type,
                    MetricCache.date == entry_date,
                )
            )
            existing = result.scalar_one_or_none()
            if existing:
                existing.value = entry_value
                existing.fetched_at = datetime.utcnow()
            else:
                db.add(MetricCache(user_id=user_id, metric_type=metric_type, date=entry_date, value=entry_value))
            upserted_count += 1

    await db.commit()

    synced_metrics = list(api_results.keys())
    if not synced_metrics and api_errors:
        return JSONResponse(
            status_code=502,
            content={"status": "error", "message": "All Google Fit API requests failed.", "errors": api_errors},
        )

    return {
        "status": "success",
        "synced_metrics": synced_metrics,
        "records_upserted": upserted_count,
        "errors": api_errors or None,
        "message": f"Synced {len(synced_metrics)} metrics ({upserted_count} records).",
    }
