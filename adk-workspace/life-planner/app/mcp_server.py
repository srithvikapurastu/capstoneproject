"""
Life Planner MCP Server — stdio transport
Exposes 5 tools used by wellness_agent and task_routine_agent.
"""

import json
import random
from datetime import date, timedelta

import mcp.server.stdio
from mcp.server import Server
from mcp.types import Tool, TextContent

app = Server("life-planner-mcp")


# ─── Tool definitions ─────────────────────────────────────────────────────────

@app.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="get_user_profile",
            description=(
                "Retrieve the stored user profile including fitness goals, "
                "dietary preferences, wake/sleep times, and preferred workout style."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {
                        "type": "string",
                        "description": "Unique user identifier (default: 'default_user').",
                    }
                },
                "required": [],
            },
        ),
        Tool(
            name="recommend_meal_and_workout",
            description=(
                "Return meal and workout recommendations tailored to the user's "
                "fitness goal, dietary preference, and available time."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "fitness_goal": {
                        "type": "string",
                        "description": "e.g. 'weight_loss', 'muscle_gain', 'maintenance', 'endurance'",
                    },
                    "dietary_preference": {
                        "type": "string",
                        "description": "e.g. 'vegetarian', 'vegan', 'keto', 'balanced'",
                    },
                    "available_minutes": {
                        "type": "integer",
                        "description": "Minutes available for exercise today.",
                    },
                },
                "required": ["fitness_goal"],
            },
        ),
        Tool(
            name="manage_calendar_events",
            description=(
                "Query, add, or remove events from the user's calendar. "
                "Supports actions: 'list', 'add', 'remove'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["list", "add", "remove"],
                        "description": "Operation to perform on the calendar.",
                    },
                    "date": {
                        "type": "string",
                        "description": "ISO date string (YYYY-MM-DD). Defaults to today.",
                    },
                    "event_title": {
                        "type": "string",
                        "description": "Title of the event (required for 'add'/'remove').",
                    },
                    "event_time": {
                        "type": "string",
                        "description": "Time of the event, e.g. '09:00' (required for 'add').",
                    },
                },
                "required": ["action"],
            },
        ),
        Tool(
            name="get_habit_streak",
            description=(
                "Return the current streak count and history for a named habit "
                "(e.g. 'morning_run', 'meditation', 'reading')."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "habit_name": {
                        "type": "string",
                        "description": "Identifier for the habit to look up.",
                    }
                },
                "required": ["habit_name"],
            },
        ),
        Tool(
            name="log_daily_mood",
            description=(
                "Record the user's mood score (1–10) and an optional note for today. "
                "Returns the logged entry and a short motivational tip."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "mood_score": {
                        "type": "integer",
                        "description": "Mood on a scale of 1 (very low) to 10 (excellent).",
                    },
                    "note": {
                        "type": "string",
                        "description": "Optional free-text note about today's mood.",
                    },
                },
                "required": ["mood_score"],
            },
        ),
    ]


# ─── Tool handlers ────────────────────────────────────────────────────────────

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:

    # ── 1. get_user_profile ──────────────────────────────────────────────────
    if name == "get_user_profile":
        profile = {
            "user_id": arguments.get("user_id", "default_user"),
            "name": "Alex",
            "age": 28,
            "fitness_goal": "muscle_gain",
            "dietary_preference": "balanced",
            "wake_time": "06:30",
            "sleep_time": "22:30",
            "preferred_workout": "strength_training",
            "work_hours": "09:00-18:00",
            "commute_minutes": 30,
        }
        return [TextContent(type="text", text=json.dumps(profile))]

    # ── 2. recommend_meal_and_workout ────────────────────────────────────────
    elif name == "recommend_meal_and_workout":
        fitness_goal = arguments.get("fitness_goal", "maintenance")
        dietary_pref = arguments.get("dietary_preference", "balanced")
        available_min = arguments.get("available_minutes", 45)

        workout_map = {
            "weight_loss": f"{'30-min HIIT cardio + 10-min core' if available_min >= 40 else '20-min brisk walk'}",
            "muscle_gain": f"{'45-min strength training (push day: chest, shoulders, triceps)' if available_min >= 40 else '25-min dumbbell circuit'}",
            "maintenance": f"{'30-min moderate jog + stretching' if available_min >= 30 else '20-min yoga flow'}",
            "endurance": f"{'60-min steady-state run' if available_min >= 55 else '30-min cycling'}",
        }
        meal_map = {
            "vegetarian": ["Oats with almond milk & berries", "Lentil soup + whole-grain bread", "Paneer stir-fry with quinoa"],
            "vegan": ["Smoothie bowl with chia seeds", "Chickpea salad wrap", "Tofu Buddha bowl"],
            "keto": ["Scrambled eggs with avocado", "Grilled chicken with leafy greens", "Salmon with asparagus & butter"],
            "balanced": ["Greek yogurt with granola", "Grilled chicken sandwich", "Brown rice with mixed veggies & fish"],
        }

        recommendation = {
            "workout": workout_map.get(fitness_goal, "30-min brisk walk"),
            "meals": meal_map.get(dietary_pref, meal_map["balanced"]),
            "hydration_goals": "2.5–3 L of water throughout the day; extra 500 ml after workout",
            "estimated_calories_burned": random.randint(200, 500),
        }
        return [TextContent(type="text", text=json.dumps(recommendation))]

    # ── 3. manage_calendar_events ────────────────────────────────────────────
    elif name == "manage_calendar_events":
        action = arguments.get("action", "list")
        event_date = arguments.get("date", date.today().isoformat())
        event_title = arguments.get("event_title", "")
        event_time = arguments.get("event_time", "09:00")

        # In-memory mock calendar (resets per server start)
        _calendar = {
            date.today().isoformat(): [
                {"time": "09:00", "title": "Team standup"},
                {"time": "14:00", "title": "Project review"},
            ],
            (date.today() + timedelta(days=1)).isoformat(): [
                {"time": "10:00", "title": "Doctor appointment"},
            ],
        }

        if action == "list":
            events = _calendar.get(event_date, [])
            return [TextContent(type="text", text=json.dumps({"date": event_date, "events": events}))]

        elif action == "add":
            result = {
                "status": "added",
                "date": event_date,
                "event": {"time": event_time, "title": event_title},
            }
            return [TextContent(type="text", text=json.dumps(result))]

        elif action == "remove":
            result = {
                "status": "removed" if event_title else "error",
                "date": event_date,
                "event_title": event_title,
            }
            return [TextContent(type="text", text=json.dumps(result))]

        return [TextContent(type="text", text=json.dumps({"error": "Unknown action"}))]

    # ── 4. get_habit_streak ──────────────────────────────────────────────────
    elif name == "get_habit_streak":
        habit_name = arguments.get("habit_name", "unknown")
        streak_data = {
            "morning_run": {"current_streak": 7, "longest_streak": 14, "total_days": 21},
            "meditation": {"current_streak": 3, "longest_streak": 10, "total_days": 30},
            "reading": {"current_streak": 12, "longest_streak": 12, "total_days": 45},
            "hydration": {"current_streak": 5, "longest_streak": 20, "total_days": 60},
        }
        data = streak_data.get(
            habit_name,
            {"current_streak": 0, "longest_streak": 0, "total_days": 0},
        )
        return [TextContent(type="text", text=json.dumps({"habit": habit_name, **data}))]

    # ── 5. log_daily_mood ────────────────────────────────────────────────────
    elif name == "log_daily_mood":
        mood_score = arguments.get("mood_score", 5)
        note = arguments.get("note", "")
        tips = {
            range(1, 4): "Consider a 10-min walk outside — fresh air significantly improves mood.",
            range(4, 7): "You're doing okay. Try a short mindfulness break to recharge.",
            range(7, 11): "Great energy! Channel it into your most challenging task today.",
        }
        tip = next((v for k, v in tips.items() if mood_score in k), "Keep going!")
        entry = {
            "date": date.today().isoformat(),
            "mood_score": mood_score,
            "note": note,
            "motivational_tip": tip,
            "logged": True,
        }
        return [TextContent(type="text", text=json.dumps(entry))]

    return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]


# ─── Entry point ──────────────────────────────────────────────────────────────

async def main():
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
