"""
Fitness Analysis MCP Server

Provides tools for analyzing fitness data trends, comparing periods,
detecting anomalies, and generating reports.
"""

import asyncio
import json
import os
import sqlite3
from datetime import date, datetime, timedelta
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

server = Server("fitness-analysis")

_DB_PATH = os.environ.get("FITME_DB_PATH", "fitme.db")


def _get_db():
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _get_metrics(user_id: int, metric_type: str, start_date: str, end_date: str) -> list[dict]:
    """Fetch cached metric data from the database."""
    conn = _get_db()
    rows = conn.execute(
        """SELECT date, value FROM metric_cache
           WHERE user_id = ? AND metric_type = ? AND date BETWEEN ? AND ?
           ORDER BY date ASC""",
        (user_id, metric_type, start_date, end_date),
    ).fetchall()
    conn.close()
    return [{"date": row["date"], "value": row["value"]} for row in rows]


def _period_to_dates(period: str) -> tuple[str, str]:
    """Convert a period string (7d, 30d, 90d) to start and end dates."""
    today = date.today()
    days = int(period.replace("d", ""))
    start = today - timedelta(days=days)
    return start.isoformat(), today.isoformat()


def _calculate_stats(values: list[float]) -> dict:
    """Calculate basic statistics for a list of values."""
    if not values:
        return {"count": 0, "average": 0, "min": 0, "max": 0, "total": 0, "std_dev": 0}

    avg = sum(values) / len(values)
    variance = sum((v - avg) ** 2 for v in values) / len(values) if len(values) > 1 else 0
    std_dev = variance ** 0.5

    return {
        "count": len(values),
        "average": round(avg, 1),
        "min": round(min(values), 1),
        "max": round(max(values), 1),
        "total": round(sum(values), 1),
        "std_dev": round(std_dev, 1),
    }


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="analyze_trend",
            description="Analyze the trend of a fitness metric over a time period (e.g. are steps increasing or decreasing?)",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "metric": {
                        "type": "string",
                        "enum": ["steps", "calories", "heart_rate", "sleep", "weight", "distance", "active_minutes"],
                        "description": "Metric to analyze",
                    },
                    "period": {
                        "type": "string",
                        "description": "Time period: 7d, 14d, 30d, 60d, 90d",
                    },
                },
                "required": ["user_id", "metric", "period"],
            },
        ),
        Tool(
            name="compare_periods",
            description="Compare a fitness metric between two time periods (e.g. this week vs last week)",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "metric": {"type": "string", "description": "Metric to compare"},
                    "period1_start": {"type": "string", "description": "First period start date (YYYY-MM-DD)"},
                    "period1_end": {"type": "string", "description": "First period end date (YYYY-MM-DD)"},
                    "period2_start": {"type": "string", "description": "Second period start date (YYYY-MM-DD)"},
                    "period2_end": {"type": "string", "description": "Second period end date (YYYY-MM-DD)"},
                },
                "required": ["user_id", "metric", "period1_start", "period1_end", "period2_start", "period2_end"],
            },
        ),
        Tool(
            name="detect_anomalies",
            description="Find days with unusual metric values (significantly above or below average)",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "metric": {"type": "string", "description": "Metric to check"},
                    "period": {"type": "string", "description": "Time period: 7d, 14d, 30d, 60d, 90d"},
                },
                "required": ["user_id", "metric", "period"],
            },
        ),
        Tool(
            name="get_weekly_report",
            description="Generate a complete weekly report across all tracked metrics",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                },
                "required": ["user_id"],
            },
        ),
        Tool(
            name="calculate_consistency",
            description="Calculate how consistent the user has been with a metric (missed days, streaks, std dev)",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "metric": {"type": "string", "description": "Metric to check"},
                    "period": {"type": "string", "description": "Time period: 7d, 14d, 30d"},
                },
                "required": ["user_id", "metric", "period"],
            },
        ),
        Tool(
            name="correlate_metrics",
            description="Find correlation between two metrics (e.g. does more sleep lead to more steps?)",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "metric1": {"type": "string", "description": "First metric"},
                    "metric2": {"type": "string", "description": "Second metric"},
                    "period": {"type": "string", "description": "Time period: 7d, 14d, 30d, 60d, 90d"},
                },
                "required": ["user_id", "metric1", "metric2", "period"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        if name == "analyze_trend":
            start, end = _period_to_dates(arguments["period"])
            data = _get_metrics(arguments["user_id"], arguments["metric"], start, end)
            values = [d["value"] for d in data]
            stats = _calculate_stats(values)

            # Determine trend direction
            trend = "stable"
            if len(values) >= 3:
                first_half = values[:len(values) // 2]
                second_half = values[len(values) // 2:]
                first_avg = sum(first_half) / len(first_half) if first_half else 0
                second_avg = sum(second_half) / len(second_half) if second_half else 0
                diff_pct = ((second_avg - first_avg) / first_avg * 100) if first_avg else 0

                if diff_pct > 5:
                    trend = "increasing"
                elif diff_pct < -5:
                    trend = "decreasing"

            return [TextContent(type="text", text=json.dumps({
                "metric": arguments["metric"],
                "period": arguments["period"],
                "trend": trend,
                "statistics": stats,
                "daily_data": data,
                "chart_data": {"labels": [d["date"] for d in data], "values": values},
            }))]

        elif name == "compare_periods":
            data1 = _get_metrics(arguments["user_id"], arguments["metric"],
                                 arguments["period1_start"], arguments["period1_end"])
            data2 = _get_metrics(arguments["user_id"], arguments["metric"],
                                 arguments["period2_start"], arguments["period2_end"])

            values1 = [d["value"] for d in data1]
            values2 = [d["value"] for d in data2]
            stats1 = _calculate_stats(values1)
            stats2 = _calculate_stats(values2)

            change_pct = 0
            if stats1["average"]:
                change_pct = round((stats2["average"] - stats1["average"]) / stats1["average"] * 100, 1)

            return [TextContent(type="text", text=json.dumps({
                "metric": arguments["metric"],
                "period1": {"start": arguments["period1_start"], "end": arguments["period1_end"], "stats": stats1},
                "period2": {"start": arguments["period2_start"], "end": arguments["period2_end"], "stats": stats2},
                "change_percent": change_pct,
                "improved": change_pct > 0 if arguments["metric"] != "weight" else change_pct < 0,
            }))]

        elif name == "detect_anomalies":
            start, end = _period_to_dates(arguments["period"])
            data = _get_metrics(arguments["user_id"], arguments["metric"], start, end)
            values = [d["value"] for d in data]
            stats = _calculate_stats(values)

            anomalies = []
            if stats["std_dev"] > 0:
                for d in data:
                    z_score = abs(d["value"] - stats["average"]) / stats["std_dev"]
                    if z_score > 1.5:  # 1.5 standard deviations
                        anomalies.append({
                            "date": d["date"],
                            "value": d["value"],
                            "expected_range": f"{stats['average'] - stats['std_dev']:.0f} - {stats['average'] + stats['std_dev']:.0f}",
                            "deviation": "high" if d["value"] > stats["average"] else "low",
                            "z_score": round(z_score, 2),
                        })

            return [TextContent(type="text", text=json.dumps({
                "metric": arguments["metric"],
                "period": arguments["period"],
                "anomalies_found": len(anomalies),
                "anomalies": anomalies,
                "baseline": {"average": stats["average"], "std_dev": stats["std_dev"]},
            }))]

        elif name == "get_weekly_report":
            today = date.today()
            week_ago = today - timedelta(days=7)
            two_weeks_ago = today - timedelta(days=14)

            report = {"user_id": arguments["user_id"], "period": f"{week_ago.isoformat()} to {today.isoformat()}", "metrics": {}}

            for metric in ["steps", "calories", "heart_rate", "sleep", "active_minutes"]:
                this_week = _get_metrics(arguments["user_id"], metric, week_ago.isoformat(), today.isoformat())
                last_week = _get_metrics(arguments["user_id"], metric, two_weeks_ago.isoformat(), week_ago.isoformat())

                tw_values = [d["value"] for d in this_week]
                lw_values = [d["value"] for d in last_week]

                tw_stats = _calculate_stats(tw_values)
                lw_stats = _calculate_stats(lw_values)

                change = 0
                if lw_stats["average"]:
                    change = round((tw_stats["average"] - lw_stats["average"]) / lw_stats["average"] * 100, 1)

                report["metrics"][metric] = {
                    "this_week_avg": tw_stats["average"],
                    "last_week_avg": lw_stats["average"],
                    "change_percent": change,
                    "total": tw_stats["total"],
                    "best_day": max(this_week, key=lambda x: x["value"])["date"] if this_week else None,
                }

            return [TextContent(type="text", text=json.dumps(report))]

        elif name == "calculate_consistency":
            start, end = _period_to_dates(arguments["period"])
            data = _get_metrics(arguments["user_id"], arguments["metric"], start, end)

            total_days = int(arguments["period"].replace("d", ""))
            active_days = len([d for d in data if d["value"] > 0])
            missed_days = total_days - active_days

            values = [d["value"] for d in data if d["value"] > 0]
            stats = _calculate_stats(values)

            # Calculate consistency score (0-100)
            consistency = round((active_days / total_days) * 100, 1) if total_days > 0 else 0

            # Calculate current streak
            streak = 0
            for d in reversed(data):
                if d["value"] > 0:
                    streak += 1
                else:
                    break

            return [TextContent(type="text", text=json.dumps({
                "metric": arguments["metric"],
                "period": arguments["period"],
                "total_days": total_days,
                "active_days": active_days,
                "missed_days": missed_days,
                "consistency_score": consistency,
                "current_streak": streak,
                "average_on_active_days": stats["average"],
                "variability": stats["std_dev"],
            }))]

        elif name == "correlate_metrics":
            start, end = _period_to_dates(arguments["period"])
            data1 = _get_metrics(arguments["user_id"], arguments["metric1"], start, end)
            data2 = _get_metrics(arguments["user_id"], arguments["metric2"], start, end)

            # Match dates
            dates1 = {d["date"]: d["value"] for d in data1}
            dates2 = {d["date"]: d["value"] for d in data2}
            common_dates = set(dates1.keys()) & set(dates2.keys())

            if len(common_dates) < 3:
                return [TextContent(type="text", text=json.dumps({
                    "error": "Not enough overlapping data points to calculate correlation (need at least 3)",
                }))]

            vals1 = [dates1[d] for d in sorted(common_dates)]
            vals2 = [dates2[d] for d in sorted(common_dates)]

            # Pearson correlation
            n = len(vals1)
            mean1 = sum(vals1) / n
            mean2 = sum(vals2) / n
            numerator = sum((v1 - mean1) * (v2 - mean2) for v1, v2 in zip(vals1, vals2))
            denom1 = sum((v - mean1) ** 2 for v in vals1) ** 0.5
            denom2 = sum((v - mean2) ** 2 for v in vals2) ** 0.5

            correlation = round(numerator / (denom1 * denom2), 3) if (denom1 * denom2) else 0

            strength = "none"
            if abs(correlation) > 0.7:
                strength = "strong"
            elif abs(correlation) > 0.4:
                strength = "moderate"
            elif abs(correlation) > 0.2:
                strength = "weak"

            direction = "positive" if correlation > 0 else "negative" if correlation < 0 else "none"

            return [TextContent(type="text", text=json.dumps({
                "metric1": arguments["metric1"],
                "metric2": arguments["metric2"],
                "correlation": correlation,
                "strength": strength,
                "direction": direction,
                "data_points": n,
                "interpretation": f"There is a {strength} {direction} correlation ({correlation}) between {arguments['metric1']} and {arguments['metric2']}",
            }))]

        else:
            return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]

    except Exception as e:
        return [TextContent(type="text", text=json.dumps({"error": str(e)}))]


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
