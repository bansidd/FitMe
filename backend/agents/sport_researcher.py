"""
Sport Researcher Sub-Agent

A specialized agent that the fitness coach delegates to when it needs to find
sport-specific exercises via web search. This agent:

1. Checks the curated database first
2. If not found → searches the web using Tavily/DDG
3. Structures raw search results into formatted exercise lists
4. Tags each exercise with location and equipment information

The coach calls this as a tool when the workout planner returns needs_web_search=true.
"""

import asyncio
import json
import os
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool
from backend.config import get_settings

settings = get_settings()

RESEARCHER_PROMPT = """You are a Sport Exercise Research Specialist.

Your job is to take raw web search results about sport-specific exercises and
structure them into a clean, actionable workout format.

For EVERY exercise you extract, you MUST classify it by:

1. **Location suitability**:
   - home: Can be done indoors with limited space (living room, bedroom)
   - gym: Requires gym equipment or machines
   - outdoor: Needs open space (field, track, park)
   - playground: Uses park equipment (pull-up bars, benches, monkey bars)

2. **Equipment level**:
   - no_equipment: Pure bodyweight, no items needed
   - minimal: Resistance bands, jump rope, yoga mat, foam roller
   - standard: Dumbbells, kettlebells, pull-up bar, medicine ball
   - full_gym: Barbells, cable machines, squat rack, gym machines

3. **Difficulty**: beginner, intermediate, advanced

Always present exercises grouped by location, then by equipment level.
If an exercise can be done in multiple locations, list it under each.

Format your response as JSON with this structure:
{
  "sport": "sport name",
  "exercise_type": "warmup/flexibility/etc",
  "exercises": [
    {
      "name": "Exercise Name",
      "description": "How to perform it",
      "duration_or_reps": "3 sets of 12 reps",
      "difficulty": "intermediate",
      "target_muscles": ["muscle1", "muscle2"],
      "equipment_level": "no_equipment",
      "equipment_needed": [],
      "locations": ["home", "outdoor"],
      "source": "url or source name"
    }
  ],
  "exercises_by_location": {
    "home": [...],
    "gym": [...],
    "outdoor": [...],
    "playground": [...]
  },
  "exercises_by_equipment": {
    "no_equipment": [...],
    "with_equipment": [...]
  }
}
"""


class SportResearcher:
    """Specialized sub-agent for researching sport-specific exercises."""

    def __init__(self):
        self.llm = ChatOllama(
            model="llama3.2:3b",
            temperature=0.3,
        )

    async def research_exercises(
        self,
        sport: str,
        exercise_type: str,
        search_results: list[dict],
        location: str = "any",
        equipment: str = "any",
        skill_level: str = "intermediate",
    ) -> dict:
        """Process raw search results into structured exercise recommendations.

        Args:
            sport: Sport name
            exercise_type: Type of exercises (warmup, flexibility, etc.)
            search_results: Raw results from web search MCP server
            location: Location filter
            equipment: Equipment filter
            skill_level: User skill level

        Returns:
            Structured exercise data with location/equipment tags
        """
        context = json.dumps(search_results, indent=2)

        prompt = f"""Based on these web search results about {sport} {exercise_type} exercises,
extract and structure the exercises.

User context:
- Location preference: {location}
- Equipment available: {equipment}
- Skill level: {skill_level}

Search results:
{context}

Extract real, specific exercises from these results. Classify each by location and equipment.
If the user specified a location/equipment preference, prioritize those but also include alternatives.
Return as structured JSON following the format in your instructions."""

        response = await self.llm.ainvoke([
            SystemMessage(content=RESEARCHER_PROMPT),
            HumanMessage(content=prompt),
        ])

        # Try to parse as JSON
        try:
            content = response.content
            # Extract JSON from markdown code blocks if present
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]

            return json.loads(content.strip())
        except (json.JSONDecodeError, IndexError):
            # Return the raw text if JSON parsing fails
            return {
                "sport": sport,
                "exercise_type": exercise_type,
                "raw_response": response.content,
                "parse_error": True,
            }

    async def generate_sport_plan(
        self,
        sport: str,
        goal: str,
        weeks: int,
        location: str = "any",
        equipment: str = "any",
        skill_level: str = "intermediate",
        search_results: list[dict] | None = None,
    ) -> dict:
        """Generate a multi-week training plan for a sport.

        Args:
            sport: Sport name
            goal: Training goal
            weeks: Number of weeks
            location: Location constraint
            equipment: Equipment available
            skill_level: User level
            search_results: Optional web search context

        Returns:
            Structured training plan
        """
        context = ""
        if search_results:
            context = f"\nReference material from web search:\n{json.dumps(search_results[:3], indent=2)}"

        prompt = f"""Create a {weeks}-week training plan for {sport} with the goal: {goal}

Constraints:
- Location: {location}
- Equipment: {equipment}
- Skill level: {skill_level}
{context}

Structure the plan as JSON:
{{
  "sport": "{sport}",
  "goal": "{goal}",
  "weeks": {weeks},
  "weekly_schedule": [
    {{
      "week": 1,
      "focus": "Foundation",
      "days": [
        {{
          "day": "Monday",
          "workout_type": "strength",
          "location": "home",
          "equipment_needed": [],
          "exercises": [
            {{
              "name": "Exercise",
              "sets_reps": "3x12",
              "notes": "Focus on form"
            }}
          ],
          "duration_minutes": 30
        }}
      ]
    }}
  ],
  "progression_notes": "How the plan progresses over weeks",
  "equipment_alternatives": {{
    "if_no_equipment": "bodyweight alternatives",
    "if_at_home": "home modifications"
  }}
}}

Make it realistic and sport-specific. Include rest days.
Tag every workout day with its location and equipment requirements."""

        response = await self.llm.ainvoke([
            SystemMessage(content=RESEARCHER_PROMPT),
            HumanMessage(content=prompt),
        ])

        try:
            content = response.content
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]
            return json.loads(content.strip())
        except (json.JSONDecodeError, IndexError):
            return {
                "sport": sport,
                "goal": goal,
                "raw_response": response.content,
                "parse_error": True,
            }
