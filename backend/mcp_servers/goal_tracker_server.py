"""
Goal Tracker MCP Server

CRUD operations for fitness goals with progress tracking, streaks, and status management.
"""

import asyncio
import json
import os
from datetime import date, datetime
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

server = Server("goal-tracker")

# In-memory store — in production, the agent passes DB state via tool arguments
# or the server connects to the DB directly
_DB_PATH = os.environ.get("FITME_DB_PATH", "fitme.db")


def _get_db_connection():
    """Get a synchronous SQLite connection for the MCP server process."""
    import sqlite3
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="create_goal",
            description="Create a new fitness goal for the user",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "goal_type": {
                        "type": "string",
                        "enum": ["steps", "calories", "distance", "workout_count", "weight", "active_minutes", "sleep_hours", "custom"],
                        "description": "Type of fitness goal",
                    },
                    "title": {"type": "string", "description": "Goal title (e.g. 'Walk 10K steps daily')"},
                    "target_value": {"type": "number", "description": "Target value to achieve"},
                    "unit": {"type": "string", "description": "Unit of measurement (steps, kcal, km, kg, minutes, hours)"},
                    "frequency": {
                        "type": "string",
                        "enum": ["daily", "weekly", "monthly"],
                        "description": "How often to measure",
                    },
                    "sport": {"type": "string", "description": "Sport this goal relates to (optional)"},
                    "end_date": {"type": "string", "description": "Goal deadline (YYYY-MM-DD, optional)"},
                },
                "required": ["user_id", "goal_type", "title", "target_value", "unit"],
            },
        ),
        Tool(
            name="list_goals",
            description="List all goals for a user, optionally filtered by status",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "status": {
                        "type": "string",
                        "enum": ["active", "completed", "paused", "failed", "all"],
                        "description": "Filter by status (default: active)",
                    },
                },
                "required": ["user_id"],
            },
        ),
        Tool(
            name="get_goal_progress",
            description="Get detailed progress for a specific goal including streak info",
            inputSchema={
                "type": "object",
                "properties": {
                    "goal_id": {"type": "integer", "description": "Goal ID"},
                },
                "required": ["goal_id"],
            },
        ),
        Tool(
            name="update_goal",
            description="Update a goal's target, status, or current value",
            inputSchema={
                "type": "object",
                "properties": {
                    "goal_id": {"type": "integer", "description": "Goal ID"},
                    "target_value": {"type": "number", "description": "New target value (optional)"},
                    "current_value": {"type": "number", "description": "Update current progress value (optional)"},
                    "status": {
                        "type": "string",
                        "enum": ["active", "completed", "paused", "failed"],
                        "description": "New status (optional)",
                    },
                    "streak_days": {"type": "integer", "description": "Update streak count (optional)"},
                },
                "required": ["goal_id"],
            },
        ),
        Tool(
            name="delete_goal",
            description="Delete a fitness goal",
            inputSchema={
                "type": "object",
                "properties": {
                    "goal_id": {"type": "integer", "description": "Goal ID"},
                },
                "required": ["goal_id"],
            },
        ),
        Tool(
            name="check_all_progress",
            description="Get a summary of all active goals with their progress percentages",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                },
                "required": ["user_id"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        conn = _get_db_connection()

        if name == "create_goal":
            today = date.today().isoformat()
            end = arguments.get("end_date")
            sport = arguments.get("sport")
            frequency = arguments.get("frequency", "daily")

            cursor = conn.execute(
                """INSERT INTO goals (user_id, goal_type, title, target_value, current_value,
                   unit, frequency, sport, status, streak_days, best_streak, start_date, end_date)
                   VALUES (?, ?, ?, ?, 0, ?, ?, ?, 'active', 0, 0, ?, ?)""",
                (
                    arguments["user_id"],
                    arguments["goal_type"],
                    arguments["title"],
                    arguments["target_value"],
                    arguments["unit"],
                    frequency,
                    sport,
                    today,
                    end,
                ),
            )
            conn.commit()
            goal_id = cursor.lastrowid
            conn.close()

            return [TextContent(type="text", text=json.dumps({
                "success": True,
                "goal_id": goal_id,
                "message": f"Goal '{arguments['title']}' created successfully",
                "details": {
                    "type": arguments["goal_type"],
                    "target": arguments["target_value"],
                    "unit": arguments["unit"],
                    "frequency": frequency,
                    "sport": sport,
                },
            }))]

        elif name == "list_goals":
            status = arguments.get("status", "active")
            if status == "all":
                rows = conn.execute(
                    "SELECT * FROM goals WHERE user_id = ? ORDER BY created_at DESC",
                    (arguments["user_id"],),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM goals WHERE user_id = ? AND status = ? ORDER BY created_at DESC",
                    (arguments["user_id"], status),
                ).fetchall()
            conn.close()

            goals = []
            for row in rows:
                target = row["target_value"] or 1
                current = row["current_value"] or 0
                progress = min(round((current / target) * 100, 1), 100.0)
                goals.append({
                    "id": row["id"],
                    "type": row["goal_type"],
                    "title": row["title"],
                    "target": row["target_value"],
                    "current": row["current_value"],
                    "unit": row["unit"],
                    "frequency": row["frequency"],
                    "sport": row["sport"],
                    "status": row["status"],
                    "progress_percent": progress,
                    "streak_days": row["streak_days"],
                    "start_date": row["start_date"],
                    "end_date": row["end_date"],
                })

            return [TextContent(type="text", text=json.dumps({"goals": goals, "count": len(goals)}))]

        elif name == "get_goal_progress":
            row = conn.execute(
                "SELECT * FROM goals WHERE id = ?", (arguments["goal_id"],)
            ).fetchone()
            conn.close()

            if not row:
                return [TextContent(type="text", text=json.dumps({"error": "Goal not found"}))]

            target = row["target_value"] or 1
            current = row["current_value"] or 0
            progress = min(round((current / target) * 100, 1), 100.0)

            return [TextContent(type="text", text=json.dumps({
                "goal": {
                    "id": row["id"],
                    "title": row["title"],
                    "type": row["goal_type"],
                    "target": row["target_value"],
                    "current": row["current_value"],
                    "unit": row["unit"],
                    "progress_percent": progress,
                    "streak_days": row["streak_days"],
                    "best_streak": row["best_streak"],
                    "status": row["status"],
                    "start_date": row["start_date"],
                    "end_date": row["end_date"],
                    "remaining": max(0, row["target_value"] - (row["current_value"] or 0)),
                },
            }))]

        elif name == "update_goal":
            updates = []
            params = []
            for field in ["target_value", "current_value", "status", "streak_days"]:
                if field in arguments and arguments[field] is not None:
                    updates.append(f"{field} = ?")
                    params.append(arguments[field])

            if not updates:
                conn.close()
                return [TextContent(type="text", text=json.dumps({"error": "No fields to update"}))]

            params.append(arguments["goal_id"])
            conn.execute(
                f"UPDATE goals SET {', '.join(updates)} WHERE id = ?", params
            )

            # Auto-complete if current >= target
            if "current_value" in arguments:
                row = conn.execute(
                    "SELECT target_value, current_value FROM goals WHERE id = ?",
                    (arguments["goal_id"],),
                ).fetchone()
                if row and (row["current_value"] or 0) >= (row["target_value"] or 0):
                    conn.execute(
                        "UPDATE goals SET status = 'completed' WHERE id = ?",
                        (arguments["goal_id"],),
                    )

            conn.commit()
            conn.close()
            return [TextContent(type="text", text=json.dumps({
                "success": True,
                "message": f"Goal {arguments['goal_id']} updated successfully",
            }))]

        elif name == "delete_goal":
            conn.execute("DELETE FROM goals WHERE id = ?", (arguments["goal_id"],))
            conn.commit()
            conn.close()
            return [TextContent(type="text", text=json.dumps({
                "success": True,
                "message": f"Goal {arguments['goal_id']} deleted",
            }))]

        elif name == "check_all_progress":
            rows = conn.execute(
                "SELECT * FROM goals WHERE user_id = ? AND status = 'active' ORDER BY created_at DESC",
                (arguments["user_id"],),
            ).fetchall()
            conn.close()

            summary = []
            total_progress = 0
            for row in rows:
                target = row["target_value"] or 1
                current = row["current_value"] or 0
                progress = min(round((current / target) * 100, 1), 100.0)
                total_progress += progress
                summary.append({
                    "id": row["id"],
                    "title": row["title"],
                    "progress_percent": progress,
                    "current": current,
                    "target": row["target_value"],
                    "unit": row["unit"],
                    "streak": row["streak_days"],
                })

            avg_progress = round(total_progress / len(summary), 1) if summary else 0

            return [TextContent(type="text", text=json.dumps({
                "active_goals": len(summary),
                "average_progress": avg_progress,
                "goals": summary,
            }))]

        else:
            conn.close()
            return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]

    except Exception as e:
        return [TextContent(type="text", text=json.dumps({"error": str(e)}))]


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
