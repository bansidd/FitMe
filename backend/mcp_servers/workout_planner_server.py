"""
Workout Planner MCP Server

Generates sport-specific workout plans with equipment and location awareness.
Checks the curated sport exercise database first, then falls back to web search.

Exercises are tagged with:
  - location: home, gym, outdoor, playground
  - equipment: no_equipment, minimal, standard, full_gym
  - sport: which sport this exercise is for
  - type: warmup, flexibility, strength, cooldown, cardio, agility
"""

import asyncio
import json
import os
import sqlite3
from datetime import datetime
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

server = Server("workout-planner")

_DB_PATH = os.environ.get("FITME_DB_PATH", "fitme.db")
_EXERCISE_DB_PATH = os.environ.get(
    "EXERCISE_DB_PATH",
    os.path.join(os.path.dirname(__file__), "..", "..", "data", "sport_exercises.json"),
)

# Load the curated exercise database
_exercise_db: dict = {}


def _load_exercise_db():
    global _exercise_db
    try:
        with open(_EXERCISE_DB_PATH, "r") as f:
            _exercise_db = json.load(f)
    except FileNotFoundError:
        _exercise_db = {}


_load_exercise_db()


def _get_db():
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _filter_exercises(
    exercises: list[dict],
    location: str = "any",
    equipment: str = "any",
    skill_level: str = "intermediate",
) -> list[dict]:
    """Filter exercises by location, equipment, and skill level."""
    filtered = []
    for ex in exercises:
        # Location filter
        if location != "any":
            ex_locations = ex.get("locations", ["any"])
            if location not in ex_locations and "any" not in ex_locations:
                continue

        # Equipment filter
        if equipment != "any" and equipment != "full_gym":
            ex_equipment = ex.get("equipment_level", "no_equipment")
            equipment_hierarchy = ["no_equipment", "minimal", "standard", "full_gym"]
            if equipment_hierarchy.index(ex_equipment) > equipment_hierarchy.index(equipment):
                continue

        # Skill level filter (allow one level above/below)
        levels = ["beginner", "intermediate", "advanced"]
        ex_level = ex.get("difficulty", "intermediate")
        if abs(levels.index(ex_level) - levels.index(skill_level)) > 1:
            continue

        filtered.append(ex)
    return filtered


def _lookup_curated(
    sport: str,
    exercise_type: str,
    location: str = "any",
    equipment: str = "any",
    skill_level: str = "intermediate",
) -> list[dict] | None:
    """Look up exercises in the curated database."""
    sport_key = sport.lower().replace(" ", "_")

    # Try exact match and common aliases
    aliases = {
        "soccer": "football",
        "football": "soccer",
        "bjj": "martial_arts",
        "brazilian_jiu_jitsu": "martial_arts",
        "mma": "martial_arts",
        "jogging": "running",
        "biking": "cycling",
        "ping_pong": "table_tennis",
    }

    sport_data = _exercise_db.get(sport_key)
    if not sport_data and sport_key in aliases:
        sport_data = _exercise_db.get(aliases[sport_key])

    if not sport_data:
        return None

    exercises = sport_data.get(exercise_type, [])
    if not exercises:
        return None

    filtered = _filter_exercises(exercises, location, equipment, skill_level)
    return filtered if filtered else None


@server.list_tools()
async def list_tools() -> list[Tool]:
    location_enum = ["home", "gym", "outdoor", "playground", "any"]
    equipment_enum = ["no_equipment", "minimal", "standard", "full_gym", "any"]
    level_enum = ["beginner", "intermediate", "advanced"]
    workout_types = ["warmup", "flexibility", "strength", "cooldown", "cardio", "agility", "injury_prevention", "full"]

    return [
        Tool(
            name="generate_workout",
            description=(
                "Generate a sport-specific workout plan. Filters exercises by location "
                "(home/gym/outdoor/playground) and equipment level (no_equipment/minimal/standard/full_gym). "
                "Checks curated database first, returns 'needs_web_search: true' if sport not found."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "sport": {"type": "string", "description": "Sport name (e.g. basketball, swimming, BJJ)"},
                    "workout_type": {
                        "type": "string",
                        "enum": workout_types,
                        "description": "Type of workout to generate",
                    },
                    "duration_minutes": {"type": "integer", "description": "Desired workout duration in minutes"},
                    "location": {
                        "type": "string",
                        "enum": location_enum,
                        "description": "Where the workout will be done",
                    },
                    "equipment": {
                        "type": "string",
                        "enum": equipment_enum,
                        "description": "Available equipment level",
                    },
                    "skill_level": {
                        "type": "string",
                        "enum": level_enum,
                        "description": "User's fitness/skill level",
                    },
                },
                "required": ["sport", "workout_type"],
            },
        ),
        Tool(
            name="log_workout",
            description="Log a completed workout to the database",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "sport": {"type": "string", "description": "Sport name"},
                    "workout_type": {"type": "string", "description": "Type of workout"},
                    "exercises": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "List of exercises performed",
                    },
                    "location": {"type": "string", "description": "Where the workout was done"},
                    "equipment_level": {"type": "string", "description": "Equipment level used"},
                    "equipment_used": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Specific equipment items used",
                    },
                    "duration_minutes": {"type": "integer", "description": "Total duration in minutes"},
                    "calories_burned": {"type": "number", "description": "Estimated calories burned"},
                    "notes": {"type": "string", "description": "Workout notes"},
                },
                "required": ["user_id", "sport", "workout_type", "exercises"],
            },
        ),
        Tool(
            name="get_workout_history",
            description="Get past workout history, optionally filtered by sport or location",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "sport": {"type": "string", "description": "Filter by sport (optional)"},
                    "location": {"type": "string", "description": "Filter by location (optional)"},
                    "limit": {"type": "integer", "description": "Max number of results (default 10)"},
                },
                "required": ["user_id"],
            },
        ),
        Tool(
            name="suggest_next_workout",
            description=(
                "Suggest what workout the user should do next, based on their history, "
                "goals, and available location/equipment"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer", "description": "User ID"},
                    "sport": {"type": "string", "description": "Sport focus (optional)"},
                    "location": {
                        "type": "string",
                        "enum": location_enum,
                        "description": "Where they can work out right now",
                    },
                    "equipment": {
                        "type": "string",
                        "enum": equipment_enum,
                        "description": "Available equipment",
                    },
                    "available_minutes": {"type": "integer", "description": "How many minutes they have"},
                },
                "required": ["user_id"],
            },
        ),
        Tool(
            name="list_supported_sports",
            description="List all sports available in the curated exercise database",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        Tool(
            name="get_exercise_info",
            description="Get detailed information about a specific exercise including form tips and variations",
            inputSchema={
                "type": "object",
                "properties": {
                    "exercise_name": {"type": "string", "description": "Name of the exercise"},
                    "sport_context": {"type": "string", "description": "Sport context for the exercise (optional)"},
                },
                "required": ["exercise_name"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        if name == "generate_workout":
            sport = arguments["sport"]
            workout_type = arguments["workout_type"]
            location = arguments.get("location", "any")
            equipment = arguments.get("equipment", "any")
            skill_level = arguments.get("skill_level", "intermediate")
            duration = arguments.get("duration_minutes", 30)

            # Handle "full" workout by combining types
            if workout_type == "full":
                types_to_fetch = ["warmup", "strength", "cardio", "cooldown"]
            else:
                types_to_fetch = [workout_type]

            all_exercises = []
            needs_web_search = False
            source = "curated_database"

            for wtype in types_to_fetch:
                exercises = _lookup_curated(sport, wtype, location, equipment, skill_level)
                if exercises:
                    all_exercises.extend(exercises)
                else:
                    needs_web_search = True

            result = {
                "sport": sport,
                "workout_type": workout_type,
                "location": location,
                "equipment_level": equipment,
                "skill_level": skill_level,
                "duration_minutes": duration,
                "source": source if not needs_web_search else "curated_database_partial",
                "needs_web_search": needs_web_search,
            }

            if all_exercises:
                # Add location and equipment tags to each exercise
                for ex in all_exercises:
                    ex["suitable_for_location"] = location
                    ex["suitable_for_equipment"] = equipment
                result["exercises"] = all_exercises
                result["exercise_count"] = len(all_exercises)
            else:
                result["exercises"] = []
                result["exercise_count"] = 0
                result["message"] = (
                    f"Sport '{sport}' not found in curated database. "
                    "Please use the web_search tools to find exercises for this sport."
                )

            return [TextContent(type="text", text=json.dumps(result))]

        elif name == "log_workout":
            conn = _get_db()
            conn.execute(
                """INSERT INTO workouts (user_id, sport, workout_type, location, equipment_level,
                   equipment_used, exercises, source, duration_minutes, calories_burned, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    arguments["user_id"],
                    arguments["sport"],
                    arguments["workout_type"],
                    arguments.get("location", "any"),
                    arguments.get("equipment_level", "no_equipment"),
                    json.dumps(arguments.get("equipment_used", [])),
                    json.dumps(arguments["exercises"]),
                    arguments.get("source", "manual"),
                    arguments.get("duration_minutes"),
                    arguments.get("calories_burned"),
                    arguments.get("notes", ""),
                ),
            )
            conn.commit()
            conn.close()
            return [TextContent(type="text", text=json.dumps({
                "success": True,
                "message": f"Workout logged: {arguments['sport']} {arguments['workout_type']}",
            }))]

        elif name == "get_workout_history":
            conn = _get_db()
            query = "SELECT * FROM workouts WHERE user_id = ?"
            params = [arguments["user_id"]]

            if arguments.get("sport"):
                query += " AND sport = ?"
                params.append(arguments["sport"])
            if arguments.get("location"):
                query += " AND location = ?"
                params.append(arguments["location"])

            query += " ORDER BY completed_at DESC LIMIT ?"
            params.append(arguments.get("limit", 10))

            rows = conn.execute(query, params).fetchall()
            conn.close()

            workouts = []
            for row in rows:
                workouts.append({
                    "id": row["id"],
                    "sport": row["sport"],
                    "type": row["workout_type"],
                    "location": row["location"],
                    "equipment_level": row["equipment_level"],
                    "exercise_count": len(json.loads(row["exercises"] or "[]")),
                    "duration_minutes": row["duration_minutes"],
                    "calories_burned": row["calories_burned"],
                    "completed_at": row["completed_at"],
                    "notes": row["notes"],
                })

            return [TextContent(type="text", text=json.dumps({"workouts": workouts, "count": len(workouts)}))]

        elif name == "suggest_next_workout":
            conn = _get_db()

            # Get recent workouts
            recent = conn.execute(
                "SELECT sport, workout_type, location, completed_at FROM workouts WHERE user_id = ? ORDER BY completed_at DESC LIMIT 5",
                (arguments["user_id"],),
            ).fetchall()

            # Get active goals
            goals = conn.execute(
                "SELECT goal_type, sport, target_value, current_value FROM goals WHERE user_id = ? AND status = 'active'",
                (arguments["user_id"],),
            ).fetchall()
            conn.close()

            recent_types = [r["workout_type"] for r in recent]
            recent_sports = [r["sport"] for r in recent]

            location = arguments.get("location", "any")
            equipment = arguments.get("equipment", "any")
            minutes = arguments.get("available_minutes", 30)
            sport = arguments.get("sport", recent_sports[0] if recent_sports else "general")

            # Suggest what they haven't done recently
            all_types = ["warmup", "strength", "cardio", "flexibility", "agility", "cooldown"]
            suggested_type = "strength"  # default
            for t in all_types:
                if t not in recent_types:
                    suggested_type = t
                    break

            suggestion = {
                "suggested_sport": sport,
                "suggested_type": suggested_type,
                "location": location,
                "equipment": equipment,
                "duration_minutes": minutes,
                "reasoning": f"You haven't done {suggested_type} recently. Based on your goals and recent activity.",
                "recent_workouts": [{"sport": r["sport"], "type": r["workout_type"]} for r in recent],
                "active_goals": [{"type": g["goal_type"], "sport": g["sport"]} for g in goals],
            }

            return [TextContent(type="text", text=json.dumps(suggestion))]

        elif name == "list_supported_sports":
            _load_exercise_db()  # Refresh
            sports = []
            for sport_key, sport_data in _exercise_db.items():
                categories = list(sport_data.keys())
                total_exercises = sum(len(sport_data[cat]) for cat in categories)
                sports.append({
                    "sport": sport_key.replace("_", " ").title(),
                    "key": sport_key,
                    "categories": categories,
                    "total_exercises": total_exercises,
                })
            return [TextContent(type="text", text=json.dumps({
                "supported_sports": sports,
                "count": len(sports),
                "note": "For sports not listed, the agent will use web search to find exercises",
            }))]

        elif name == "get_exercise_info":
            exercise_name = arguments["exercise_name"].lower()
            sport_context = arguments.get("sport_context", "").lower()

            # Search through curated DB
            found = None
            for sport_key, sport_data in _exercise_db.items():
                for category, exercises in sport_data.items():
                    for ex in exercises:
                        if exercise_name in ex.get("name", "").lower():
                            found = ex
                            found["sport"] = sport_key
                            found["category"] = category
                            break
                    if found:
                        break
                if found:
                    break

            if found:
                return [TextContent(type="text", text=json.dumps({
                    "found": True,
                    "exercise": found,
                }))]
            else:
                return [TextContent(type="text", text=json.dumps({
                    "found": False,
                    "message": f"Exercise '{arguments['exercise_name']}' not in curated database. Use web search for details.",
                    "needs_web_search": True,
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
