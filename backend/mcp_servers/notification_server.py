"""
Notification MCP Server

Manages reminders, sends daily summaries, and triggers milestone alerts.
Stores reminders in the database; Celery beat handles scheduled delivery.
"""

import asyncio
import json
import os
import sqlite3
from datetime import datetime
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

server = Server("notifications")

_DB_PATH = os.environ.get("FITME_DB_PATH", "fitme.db")


def _get_db():
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    # Create reminders table if it doesn't exist
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            remind_at TEXT NOT NULL,
            recurring INTEGER DEFAULT 0,
            recurrence_pattern TEXT,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            notification_type TEXT DEFAULT 'info',
            read INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    return conn


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="schedule_reminder",
            description="Schedule a fitness reminder for the user",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "message": {"type": "string", "description": "Reminder message"},
                    "remind_at": {"type": "string", "description": "When to remind (HH:MM format for daily, or ISO datetime)"},
                    "recurring": {"type": "boolean", "description": "Whether this repeats daily"},
                },
                "required": ["user_id", "message", "remind_at"],
            },
        ),
        Tool(
            name="list_reminders",
            description="List all active reminders for a user",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                },
                "required": ["user_id"],
            },
        ),
        Tool(
            name="cancel_reminder",
            description="Cancel an active reminder",
            inputSchema={
                "type": "object",
                "properties": {
                    "reminder_id": {"type": "integer", "description": "Reminder ID to cancel"},
                },
                "required": ["reminder_id"],
            },
        ),
        Tool(
            name="send_notification",
            description="Send an immediate notification to the user (stored in DB, delivered via WebSocket)",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "title": {"type": "string", "description": "Notification title"},
                    "body": {"type": "string", "description": "Notification body"},
                    "notification_type": {
                        "type": "string",
                        "enum": ["info", "achievement", "warning", "reminder", "report"],
                        "description": "Type of notification",
                    },
                },
                "required": ["user_id", "title", "body"],
            },
        ),
        Tool(
            name="get_unread_notifications",
            description="Get all unread notifications for a user",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                },
                "required": ["user_id"],
            },
        ),
        Tool(
            name="mark_notifications_read",
            description="Mark notifications as read",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "notification_ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "List of notification IDs to mark as read (empty = mark all)",
                    },
                },
                "required": ["user_id"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        conn = _get_db()

        if name == "schedule_reminder":
            recurring = 1 if arguments.get("recurring", False) else 0
            cursor = conn.execute(
                "INSERT INTO reminders (user_id, message, remind_at, recurring) VALUES (?, ?, ?, ?)",
                (arguments["user_id"], arguments["message"], arguments["remind_at"], recurring),
            )
            conn.commit()
            reminder_id = cursor.lastrowid
            conn.close()

            return [TextContent(type="text", text=json.dumps({
                "success": True,
                "reminder_id": reminder_id,
                "message": f"Reminder scheduled: '{arguments['message']}' at {arguments['remind_at']}",
                "recurring": recurring == 1,
            }))]

        elif name == "list_reminders":
            rows = conn.execute(
                "SELECT * FROM reminders WHERE user_id = ? AND active = 1 ORDER BY remind_at",
                (arguments["user_id"],),
            ).fetchall()
            conn.close()

            reminders = [{
                "id": r["id"],
                "message": r["message"],
                "remind_at": r["remind_at"],
                "recurring": r["recurring"] == 1,
                "created_at": r["created_at"],
            } for r in rows]

            return [TextContent(type="text", text=json.dumps({"reminders": reminders, "count": len(reminders)}))]

        elif name == "cancel_reminder":
            conn.execute("UPDATE reminders SET active = 0 WHERE id = ?", (arguments["reminder_id"],))
            conn.commit()
            conn.close()
            return [TextContent(type="text", text=json.dumps({
                "success": True,
                "message": f"Reminder {arguments['reminder_id']} cancelled",
            }))]

        elif name == "send_notification":
            conn.execute(
                "INSERT INTO notifications (user_id, title, body, notification_type) VALUES (?, ?, ?, ?)",
                (
                    arguments["user_id"],
                    arguments["title"],
                    arguments["body"],
                    arguments.get("notification_type", "info"),
                ),
            )
            conn.commit()
            conn.close()
            return [TextContent(type="text", text=json.dumps({
                "success": True,
                "message": f"Notification sent: {arguments['title']}",
            }))]

        elif name == "get_unread_notifications":
            rows = conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? AND read = 0 ORDER BY created_at DESC",
                (arguments["user_id"],),
            ).fetchall()
            conn.close()

            notifications = [{
                "id": r["id"],
                "title": r["title"],
                "body": r["body"],
                "type": r["notification_type"],
                "created_at": r["created_at"],
            } for r in rows]

            return [TextContent(type="text", text=json.dumps({"notifications": notifications, "count": len(notifications)}))]

        elif name == "mark_notifications_read":
            ids = arguments.get("notification_ids", [])
            if ids:
                placeholders = ",".join("?" * len(ids))
                conn.execute(
                    f"UPDATE notifications SET read = 1 WHERE user_id = ? AND id IN ({placeholders})",
                    [arguments["user_id"]] + ids,
                )
            else:
                conn.execute(
                    "UPDATE notifications SET read = 1 WHERE user_id = ?",
                    (arguments["user_id"],),
                )
            conn.commit()
            conn.close()
            return [TextContent(type="text", text=json.dumps({"success": True, "message": "Notifications marked as read"}))]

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
