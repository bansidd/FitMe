"""
Google Fit MCP Server

Exposes tools to fetch fitness data from Google Fit API.
Runs as a standalone MCP server process, communicates via stdio.
"""

import asyncio
import json
from datetime import datetime, timedelta
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

server = Server("google-fit")

# These get set when the server is initialized with user credentials
_credentials: Credentials | None = None
_fitness_service = None


def _init_service(access_token: str, refresh_token: str):
    """Initialize the Google Fit API service with user credentials."""
    global _credentials, _fitness_service
    _credentials = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
    )
    _fitness_service = build("fitness", "v1", credentials=_credentials)


def _date_to_nanos(dt: datetime) -> int:
    """Convert datetime to nanoseconds since epoch."""
    return int(dt.timestamp() * 1e9)


def _parse_date(date_str: str) -> datetime:
    """Parse a date string (YYYY-MM-DD) to datetime."""
    return datetime.strptime(date_str, "%Y-%m-%d")


def _aggregate_request(start_date: str, end_date: str, data_type: str) -> dict:
    """Build an aggregate request body for Google Fit API."""
    start = _parse_date(start_date)
    end = _parse_date(end_date) + timedelta(days=1)  # inclusive end

    return {
        "aggregateBy": [{"dataTypeName": data_type}],
        "bucketByTime": {"durationMillis": 86400000},  # 1 day
        "startTimeMillis": int(start.timestamp() * 1000),
        "endTimeMillis": int(end.timestamp() * 1000),
    }


def _extract_daily_values(response: dict, value_index: int = 0) -> list[dict]:
    """Extract daily values from an aggregate response."""
    results = []
    for bucket in response.get("bucket", []):
        start_ms = int(bucket["startTimeMillis"])
        date = datetime.fromtimestamp(start_ms / 1000).strftime("%Y-%m-%d")

        value = 0
        for dataset in bucket.get("dataset", []):
            for point in dataset.get("point", []):
                if point.get("value"):
                    val = point["value"][value_index]
                    value = val.get("intVal", val.get("fpVal", 0))

        results.append({"date": date, "value": value})
    return results


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="get_steps",
            description="Get daily step count from Google Fit for a date range",
            inputSchema={
                "type": "object",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                    "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                },
                "required": ["start_date", "end_date"],
            },
        ),
        Tool(
            name="get_heart_rate",
            description="Get heart rate data from Google Fit for a date range",
            inputSchema={
                "type": "object",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                    "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                },
                "required": ["start_date", "end_date"],
            },
        ),
        Tool(
            name="get_calories",
            description="Get daily calorie expenditure from Google Fit for a date range",
            inputSchema={
                "type": "object",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                    "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                },
                "required": ["start_date", "end_date"],
            },
        ),
        Tool(
            name="get_sleep",
            description="Get sleep data from Google Fit for a date range",
            inputSchema={
                "type": "object",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                    "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                },
                "required": ["start_date", "end_date"],
            },
        ),
        Tool(
            name="get_weight",
            description="Get weight measurements from Google Fit for a date range",
            inputSchema={
                "type": "object",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                    "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                },
                "required": ["start_date", "end_date"],
            },
        ),
        Tool(
            name="get_workouts",
            description="Get workout/activity sessions from Google Fit for a date range",
            inputSchema={
                "type": "object",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                    "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                },
                "required": ["start_date", "end_date"],
            },
        ),
        Tool(
            name="get_daily_summary",
            description="Get a complete summary of all fitness metrics for a specific date",
            inputSchema={
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "Date (YYYY-MM-DD)"},
                },
                "required": ["date"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if not _fitness_service:
        return [TextContent(
            type="text",
            text=json.dumps({"error": "Google Fit not connected. Please authenticate first."})
        )]

    try:
        if name == "get_steps":
            body = _aggregate_request(
                arguments["start_date"],
                arguments["end_date"],
                "com.google.step_count.delta",
            )
            response = _fitness_service.users().dataset().aggregate(
                userId="me", body=body
            ).execute()
            data = _extract_daily_values(response)
            return [TextContent(type="text", text=json.dumps({"steps": data}))]

        elif name == "get_heart_rate":
            body = _aggregate_request(
                arguments["start_date"],
                arguments["end_date"],
                "com.google.heart_rate.bpm",
            )
            response = _fitness_service.users().dataset().aggregate(
                userId="me", body=body
            ).execute()
            data = _extract_daily_values(response)
            return [TextContent(type="text", text=json.dumps({"heart_rate": data}))]

        elif name == "get_calories":
            body = _aggregate_request(
                arguments["start_date"],
                arguments["end_date"],
                "com.google.calories.expended",
            )
            response = _fitness_service.users().dataset().aggregate(
                userId="me", body=body
            ).execute()
            data = _extract_daily_values(response)
            return [TextContent(type="text", text=json.dumps({"calories": data}))]

        elif name == "get_sleep":
            body = _aggregate_request(
                arguments["start_date"],
                arguments["end_date"],
                "com.google.sleep.segment",
            )
            response = _fitness_service.users().dataset().aggregate(
                userId="me", body=body
            ).execute()

            sleep_data = []
            for bucket in response.get("bucket", []):
                start_ms = int(bucket["startTimeMillis"])
                date = datetime.fromtimestamp(start_ms / 1000).strftime("%Y-%m-%d")
                total_minutes = 0
                for dataset in bucket.get("dataset", []):
                    for point in dataset.get("point", []):
                        start_ns = int(point.get("startTimeNanos", 0))
                        end_ns = int(point.get("endTimeNanos", 0))
                        total_minutes += (end_ns - start_ns) / 1e9 / 60
                sleep_data.append({
                    "date": date,
                    "sleep_minutes": round(total_minutes),
                    "sleep_hours": round(total_minutes / 60, 1),
                })
            return [TextContent(type="text", text=json.dumps({"sleep": sleep_data}))]

        elif name == "get_weight":
            body = _aggregate_request(
                arguments["start_date"],
                arguments["end_date"],
                "com.google.weight",
            )
            response = _fitness_service.users().dataset().aggregate(
                userId="me", body=body
            ).execute()
            data = _extract_daily_values(response)
            return [TextContent(type="text", text=json.dumps({"weight": data}))]

        elif name == "get_workouts":
            start = _parse_date(arguments["start_date"])
            end = _parse_date(arguments["end_date"]) + timedelta(days=1)

            sessions = _fitness_service.users().sessions().list(
                userId="me",
                startTime=start.isoformat() + "Z",
                endTime=end.isoformat() + "Z",
            ).execute()

            workouts = []
            for session in sessions.get("session", []):
                start_ms = int(session.get("startTimeMillis", 0))
                end_ms = int(session.get("endTimeMillis", 0))
                duration_min = (end_ms - start_ms) / 1000 / 60

                workouts.append({
                    "name": session.get("name", "Unknown"),
                    "activity_type": session.get("activityType", 0),
                    "start_time": datetime.fromtimestamp(start_ms / 1000).isoformat(),
                    "duration_minutes": round(duration_min),
                    "description": session.get("description", ""),
                })
            return [TextContent(type="text", text=json.dumps({"workouts": workouts}))]

        elif name == "get_daily_summary":
            date = arguments["date"]
            summary = {}

            # Fetch all metrics for the day
            for metric, data_type in [
                ("steps", "com.google.step_count.delta"),
                ("calories", "com.google.calories.expended"),
                ("heart_rate", "com.google.heart_rate.bpm"),
            ]:
                body = _aggregate_request(date, date, data_type)
                response = _fitness_service.users().dataset().aggregate(
                    userId="me", body=body
                ).execute()
                data = _extract_daily_values(response)
                summary[metric] = data[0]["value"] if data else 0

            summary["date"] = date
            return [TextContent(type="text", text=json.dumps({"daily_summary": summary}))]

        else:
            return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]

    except Exception as e:
        return [TextContent(type="text", text=json.dumps({"error": str(e)}))]


async def main():
    """Run the Google Fit MCP server."""
    import sys

    # Credentials are passed via environment variables when spawning the server
    import os
    access_token = os.environ.get("GOOGLE_FIT_ACCESS_TOKEN", "")
    refresh_token = os.environ.get("GOOGLE_FIT_REFRESH_TOKEN", "")

    if access_token and refresh_token:
        _init_service(access_token, refresh_token)

    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
