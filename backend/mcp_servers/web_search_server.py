"""
Web Search MCP Server

Provides tools for searching the web for sport-specific exercises,
warmups, flexibility routines, and training plans.

Uses Tavily as primary search and DuckDuckGo as fallback.
Filters results by equipment availability and exercise location.
"""

import asyncio
import json
import os
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

server = Server("web-search")

TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY", "")

# Location and equipment context for search refinement
LOCATION_SEARCH_TERMS = {
    "home": "at home indoor no gym bodyweight",
    "gym": "gym equipment machines",
    "outdoor": "outdoor park field",
    "playground": "playground park outdoor bars monkey bars",
    "any": "",
}

EQUIPMENT_SEARCH_TERMS = {
    "no_equipment": "no equipment bodyweight only",
    "minimal": "minimal equipment resistance bands jump rope",
    "standard": "dumbbells kettlebells pull-up bar",
    "full_gym": "gym equipment barbell machines cable",
}


async def _search_tavily(query: str, max_results: int = 5) -> list[dict]:
    """Search using Tavily API."""
    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=TAVILY_API_KEY)
        response = client.search(
            query=query,
            max_results=max_results,
            search_depth="advanced",
            include_answer=True,
        )
        results = []
        if response.get("answer"):
            results.append({
                "source": "tavily_answer",
                "content": response["answer"],
                "url": "",
            })
        for r in response.get("results", []):
            results.append({
                "source": r.get("title", ""),
                "content": r.get("content", ""),
                "url": r.get("url", ""),
            })
        return results
    except Exception as e:
        return [{"source": "error", "content": f"Tavily search failed: {str(e)}", "url": ""}]


async def _search_duckduckgo(query: str, max_results: int = 5) -> list[dict]:
    """Fallback search using DuckDuckGo."""
    try:
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            raw_results = list(ddgs.text(query, max_results=max_results))
        results = []
        for r in raw_results:
            results.append({
                "source": r.get("title", ""),
                "content": r.get("body", ""),
                "url": r.get("href", ""),
            })
        return results
    except Exception as e:
        return [{"source": "error", "content": f"DuckDuckGo search failed: {str(e)}", "url": ""}]


async def _smart_search(query: str, max_results: int = 5) -> list[dict]:
    """Search with Tavily, fall back to DuckDuckGo if it fails."""
    if TAVILY_API_KEY:
        results = await _search_tavily(query, max_results)
        # Check if Tavily returned an error (quota exceeded, etc.)
        if results and results[0].get("source") == "error":
            return await _search_duckduckgo(query, max_results)
        return results
    return await _search_duckduckgo(query, max_results)


def _build_exercise_query(
    sport: str,
    exercise_type: str,
    location: str = "any",
    equipment: str = "any",
    skill_level: str = "intermediate",
    extra_context: str = "",
) -> str:
    """Build an optimized search query with location/equipment context."""
    parts = [sport, exercise_type, "exercises"]

    if location != "any" and location in LOCATION_SEARCH_TERMS:
        parts.append(LOCATION_SEARCH_TERMS[location])

    if equipment != "any" and equipment in EQUIPMENT_SEARCH_TERMS:
        parts.append(EQUIPMENT_SEARCH_TERMS[equipment])

    if skill_level:
        parts.append(skill_level)

    if extra_context:
        parts.append(extra_context)

    parts.append("routine workout")
    return " ".join(parts)


@server.list_tools()
async def list_tools() -> list[Tool]:
    location_enum = ["home", "gym", "outdoor", "playground", "any"]
    equipment_enum = ["no_equipment", "minimal", "standard", "full_gym", "any"]
    level_enum = ["beginner", "intermediate", "advanced"]

    return [
        Tool(
            name="search_sport_exercises",
            description=(
                "Search the web for sport-specific exercises. Can filter by exercise type "
                "(warmup, flexibility, strength, cooldown, cardio, agility, injury_prevention), "
                "location (home, gym, outdoor, playground), and equipment level "
                "(no_equipment, minimal, standard, full_gym). Returns structured exercise info with sources."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "sport": {"type": "string", "description": "Sport name (e.g. basketball, swimming, BJJ)"},
                    "exercise_type": {
                        "type": "string",
                        "description": "Type: warmup, flexibility, strength, cooldown, cardio, agility, injury_prevention",
                    },
                    "location": {
                        "type": "string",
                        "enum": location_enum,
                        "description": "Where to do exercises: home, gym, outdoor, playground, or any",
                    },
                    "equipment": {
                        "type": "string",
                        "enum": equipment_enum,
                        "description": "Equipment level: no_equipment, minimal, standard, full_gym, or any",
                    },
                    "skill_level": {
                        "type": "string",
                        "enum": level_enum,
                        "description": "Fitness level: beginner, intermediate, advanced",
                    },
                },
                "required": ["sport", "exercise_type"],
            },
        ),
        Tool(
            name="search_sport_warmup",
            description=(
                "Search for sport-specific warmup routines. Filters by location and equipment."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "sport": {"type": "string", "description": "Sport name"},
                    "duration_minutes": {"type": "integer", "description": "Desired warmup duration in minutes"},
                    "location": {"type": "string", "enum": location_enum, "description": "Exercise location"},
                    "equipment": {"type": "string", "enum": equipment_enum, "description": "Equipment level"},
                },
                "required": ["sport"],
            },
        ),
        Tool(
            name="search_flexibility_routine",
            description=(
                "Search for flexibility/mobility routines specific to a sport. "
                "Can target specific body areas. Filters by location."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "sport": {"type": "string", "description": "Sport name"},
                    "target_areas": {
                        "type": "string",
                        "description": "Specific body areas to target (e.g. hips, shoulders, hamstrings)",
                    },
                    "location": {"type": "string", "enum": location_enum, "description": "Exercise location"},
                    "equipment": {"type": "string", "enum": equipment_enum, "description": "Equipment level"},
                },
                "required": ["sport"],
            },
        ),
        Tool(
            name="search_injury_prevention",
            description=(
                "Search for injury prevention exercises for a specific sport, "
                "optionally targeting a body part. Filters by location and equipment."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "sport": {"type": "string", "description": "Sport name"},
                    "body_part": {"type": "string", "description": "Body part to protect (e.g. knee, shoulder, ankle)"},
                    "location": {"type": "string", "enum": location_enum, "description": "Exercise location"},
                    "equipment": {"type": "string", "enum": equipment_enum, "description": "Equipment level"},
                },
                "required": ["sport"],
            },
        ),
        Tool(
            name="search_training_plan",
            description=(
                "Search for a multi-week training plan for a specific sport and goal. "
                "Considers location constraints and available equipment."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "sport": {"type": "string", "description": "Sport name"},
                    "goal": {"type": "string", "description": "Training goal (e.g. improve sprint speed, build endurance)"},
                    "weeks": {"type": "integer", "description": "Number of weeks for the plan"},
                    "location": {"type": "string", "enum": location_enum, "description": "Exercise location"},
                    "equipment": {"type": "string", "enum": equipment_enum, "description": "Equipment level"},
                },
                "required": ["sport", "goal"],
            },
        ),
        Tool(
            name="search_general_fitness",
            description="General web search for any fitness-related query",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                },
                "required": ["query"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        if name == "search_sport_exercises":
            query = _build_exercise_query(
                sport=arguments["sport"],
                exercise_type=arguments["exercise_type"],
                location=arguments.get("location", "any"),
                equipment=arguments.get("equipment", "any"),
                skill_level=arguments.get("skill_level", "intermediate"),
            )
            results = await _smart_search(query)
            return [TextContent(type="text", text=json.dumps({
                "query": query,
                "sport": arguments["sport"],
                "exercise_type": arguments["exercise_type"],
                "location_filter": arguments.get("location", "any"),
                "equipment_filter": arguments.get("equipment", "any"),
                "results": results,
            }))]

        elif name == "search_sport_warmup":
            duration = arguments.get("duration_minutes", 10)
            query = _build_exercise_query(
                sport=arguments["sport"],
                exercise_type="warmup",
                location=arguments.get("location", "any"),
                equipment=arguments.get("equipment", "any"),
                extra_context=f"{duration} minute pre-workout warm up routine",
            )
            results = await _smart_search(query)
            return [TextContent(type="text", text=json.dumps({
                "query": query,
                "sport": arguments["sport"],
                "type": "warmup",
                "duration_minutes": duration,
                "location_filter": arguments.get("location", "any"),
                "results": results,
            }))]

        elif name == "search_flexibility_routine":
            target = arguments.get("target_areas", "full body")
            query = _build_exercise_query(
                sport=arguments["sport"],
                exercise_type="flexibility mobility stretching",
                location=arguments.get("location", "any"),
                equipment=arguments.get("equipment", "any"),
                extra_context=f"targeting {target}",
            )
            results = await _smart_search(query)
            return [TextContent(type="text", text=json.dumps({
                "query": query,
                "sport": arguments["sport"],
                "type": "flexibility",
                "target_areas": target,
                "location_filter": arguments.get("location", "any"),
                "results": results,
            }))]

        elif name == "search_injury_prevention":
            body_part = arguments.get("body_part", "common injuries")
            query = _build_exercise_query(
                sport=arguments["sport"],
                exercise_type="injury prevention prehab",
                location=arguments.get("location", "any"),
                equipment=arguments.get("equipment", "any"),
                extra_context=f"{body_part} protection strengthening",
            )
            results = await _smart_search(query)
            return [TextContent(type="text", text=json.dumps({
                "query": query,
                "sport": arguments["sport"],
                "type": "injury_prevention",
                "body_part": body_part,
                "location_filter": arguments.get("location", "any"),
                "results": results,
            }))]

        elif name == "search_training_plan":
            weeks = arguments.get("weeks", 4)
            query = _build_exercise_query(
                sport=arguments["sport"],
                exercise_type="training plan program",
                location=arguments.get("location", "any"),
                equipment=arguments.get("equipment", "any"),
                extra_context=f"{weeks} week plan goal: {arguments['goal']}",
            )
            results = await _smart_search(query)
            return [TextContent(type="text", text=json.dumps({
                "query": query,
                "sport": arguments["sport"],
                "type": "training_plan",
                "goal": arguments["goal"],
                "weeks": weeks,
                "location_filter": arguments.get("location", "any"),
                "results": results,
            }))]

        elif name == "search_general_fitness":
            results = await _smart_search(arguments["query"])
            return [TextContent(type="text", text=json.dumps({
                "query": arguments["query"],
                "results": results,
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
