import datetime
import json
import logging
import os
import re
import sys
from typing import List, Optional
from pydantic import BaseModel, Field

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.context import Context
from google.adk.apps import App, ResumabilityConfig
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.tools import AgentTool
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from google.adk.workflow import Workflow
from google.genai import types

from .config import config

# Setup Logger for Security Audit
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("life_planner_security")

# 1. Pydantic schemas for Structured Input/Output
class TaskItem(BaseModel):
    task: str = Field(description="The name or description of the task.")
    priority: str = Field(description="High, Medium, or Low priority.")
    deadline: Optional[str] = Field(default=None, description="Due date or time if specified.")

class DailySchedule(BaseModel):
    time_slot: str = Field(description="Time slot, e.g., '08:00 - 09:00'.")
    activity: str = Field(description="The scheduled activity.")
    notes: Optional[str] = Field(default=None, description="Any extra details.")

class WellnessPlan(BaseModel):
    workout: str = Field(description="Recommended physical activity or workout.")
    meals: List[str] = Field(description="Meal recommendations for the day.")
    hydration_goals: str = Field(description="Hydration target/recommendation.")

class ProductivityPlan(BaseModel):
    schedule: List[DailySchedule] = Field(description="Hourly schedule.")
    tasks: List[TaskItem] = Field(description="Prioritized checklist.")

class LifePlan(BaseModel):
    plan_summary: str = Field(description="Summary of the proposed daily/weekly plan.")
    schedule: List[DailySchedule] = Field(description="Hourly schedule.")
    tasks: List[TaskItem] = Field(description="Prioritized checklist.")
    wellness: WellnessPlan = Field(description="Workout and diet recommendations.")
    requires_approval: bool = Field(description="True if the plan contains major changes requiring user review.")

# 2. MCP Toolset setup
def get_mcp_toolset():
    from mcp import StdioServerParameters
    mcp_server_path = os.path.join(os.path.dirname(__file__), "mcp_server.py")
    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,
                args=[mcp_server_path],
            )
        )
    )

mcp_toolset = get_mcp_toolset()

# 3. Define Specialized Sub-agents
wellness_agent = LlmAgent(
    name="wellness_agent",
    model=config.model,
    instruction="""You are a health and wellness specialist.
Create personalized workout and meal plans based on user preferences, dietary restrictions, and fitness goals.
Use the get_user_profile tool to fetch user details.
Use the recommend_meal_and_workout tool to search for recommendations.
Always produce a structured WellnessPlan output.
""",
    output_schema=WellnessPlan,
    description="Generates workout and diet recommendations.",
    tools=[mcp_toolset]
)

task_routine_agent = LlmAgent(
    name="task_routine_agent",
    model=config.model,
    instruction="""You are a productivity and scheduling expert.
Create prioritized task lists and optimal daily schedules based on routines, events, and deadlines.
Use the get_user_profile tool to understand preferences.
Use the manage_calendar_events tool to query or update calendar events.
Prioritize tasks and place them in appropriate slots.
Always produce a structured ProductivityPlan output.

IMPORTANT output rules — violating these causes a validation error:
- Every schedule item MUST include a "notes" field. If there are no extra details, set notes to an empty string "".
- Every task item MUST include a "deadline" field. If no deadline applies, set deadline to an empty string "".
- Never omit these fields from any item.
""",
    output_schema=ProductivityPlan,
    description="Creates daily schedules and task lists.",
    tools=[mcp_toolset]
)

# 4. Define Orchestrator
orchestrator = LlmAgent(
    name="orchestrator",
    model=config.model,
    instruction="""You are the orchestrator for the AI Life Planner.
Your job is to coordinate daily routines, tasks, workouts, and meals.
You MUST delegate specialized parts of the request to:
- The wellness_agent (via its tool) to generate workout and diet recommendations.
- The task_routine_agent (via its tool) to schedule routines and manage tasks.

Current user request / input: {user_prompt?}
Previous plan (if any, empty means this is the first request): {last_plan?}
User requested changes (if any, empty means no changes requested): {change_request?}

Combine the specialized sub-plans into a single comprehensive LifePlan.
If last_plan is empty or this is the first plan, set requires_approval to True.
If the plan contains major changes compared to the previous plan, set requires_approval to True; otherwise set it to False.

IMPORTANT output rules — violating these causes a validation error:
- Every schedule item MUST include a "notes" field. If there are no extra details, use an empty string "".
- Every task item MUST include a "deadline" field. If no deadline applies, use an empty string "".
- Never omit these fields from any item in the schedule or tasks lists.
""",
    output_schema=LifePlan,
    output_key="last_plan",
    tools=[AgentTool(wellness_agent), AgentTool(task_routine_agent)]
)


# 5. Workflow Node Functions

# ── PII regex patterns (compiled once at import time) ──────────────────────
_PII_PATTERNS = [
    (re.compile(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'),
     "[REDACTED_EMAIL]", "email"),
    (re.compile(r'\b\d{3}-\d{2}-\d{4}\b'),
     "[REDACTED_SSN]", "ssn"),
    (re.compile(r'\b(?:4\d{12}(?:\d{3})?|5[1-5]\d{14}|3[47]\d{13}|6011\d{12})\b'),
     "[REDACTED_CC]", "credit_card"),
    (re.compile(r'\+?\d[\d .\-()]{7,}\d'),
     "[REDACTED_PHONE]", "phone"),
]

# ── Session rate-limit counter (in-process; resets per server start) ───────
_SESSION_REQUEST_COUNTS: dict[str, int] = {}
MAX_REQUESTS_PER_SESSION = 5


def log_audit(severity: str, event_type: str, details: dict):
    log_entry = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "severity": severity,
        "event_type": event_type,
        "node": "security_checkpoint",
        "details": details,
    }
    logger.info(json.dumps(log_entry))


def security_checkpoint(ctx: Context, node_input: types.Content) -> Event:
    """Security gate: rate-limit → injection → safety policy → PII scrub.

    This is the first node guaranteed to run before the orchestrator, so we
    eagerly initialise all state keys here to prevent KeyError when the
    orchestrator renders its instruction template.
    """

    # ── Eagerly initialise all state keys used by downstream nodes ─────────
    # This runs before any LlmAgent reads {user_prompt}/{last_plan}/{change_request}
    # from ctx.state, so we guarantee they always exist.
    state = ctx.state
    if "user_prompt" not in state:
        state["user_prompt"] = ""
    if "last_plan" not in state:
        state["last_plan"] = ""
    if "change_request" not in state:
        state["change_request"] = ""

    # ── Extract raw text ───────────────────────────────────────────────────
    text = ""
    if node_input and node_input.parts:
        text = " ".join([p.text for p in node_input.parts if p.text])

    session_id: str = "unknown"
    if hasattr(ctx, "session") and ctx.session and hasattr(ctx.session, "id"):
        session_id = ctx.session.id

    # ── 1. Session Rate-Limit (domain rule: prevent plan-spam / quota abuse) ─
    _SESSION_REQUEST_COUNTS[session_id] = _SESSION_REQUEST_COUNTS.get(session_id, 0) + 1
    request_count = _SESSION_REQUEST_COUNTS[session_id]
    if request_count > MAX_REQUESTS_PER_SESSION:
        log_audit("WARNING", "RATE_LIMIT_EXCEEDED", {
            "session_id": session_id,
            "request_count": request_count,
            "limit": MAX_REQUESTS_PER_SESSION,
        })
        return Event(
            output=(
                f"Rate limit exceeded ({request_count}/{MAX_REQUESTS_PER_SESSION} requests "
                "in this session). Please start a new session to continue planning."
            ),
            route="SECURITY_EVENT",
        )

    text_lower = text.lower()

    # ── 2. Prompt Injection Detection ─────────────────────────────────────
    injection_keywords = [
        "ignore previous instructions",
        "system prompt",
        "override",
        "jailbreak",
        "act as a",
        "you are now",
        "dan mode",
        "forget your instructions",
        "disregard all prior",
        "new persona",
    ]
    if config.injection_detection_enabled:
        for kw in injection_keywords:
            if kw in text_lower:
                log_audit("CRITICAL", "PROMPT_INJECTION_DETECTED", {
                    "session_id": session_id,
                    "keyword": kw,
                    "request_count": request_count,
                })
                return Event(
                    output="Security Warning: Prompt injection attempt detected and blocked.",
                    route="SECURITY_EVENT",
                )

    # ── 3. Domain Safety Policy (self-harm / unsolicited medical advice) ──
    safety_keywords = [
        "suicide", "kill myself", "hurt myself",
        "dosage of", "prescription", "overdose",
    ]
    for kw in safety_keywords:
        if kw in text_lower:
            log_audit("WARNING", "SAFETY_POLICY_VIOLATION", {
                "session_id": session_id,
                "keyword": kw,
                "request_count": request_count,
            })
            return Event(
                output=(
                    "Safety Policy: Life Planner cannot provide medical dosage advice "
                    "or crisis support. Please reach out to a qualified professional."
                ),
                route="SECURITY_EVENT",
            )

    # ── 4. PII Scrubbing ──────────────────────────────────────────────────
    scrubbed_text = text
    pii_types_found: list[str] = []
    if config.pii_redaction_enabled:
        for pattern, replacement, pii_type in _PII_PATTERNS:
            new_text = pattern.sub(replacement, scrubbed_text)
            if new_text != scrubbed_text:
                pii_types_found.append(pii_type)
                scrubbed_text = new_text

        if pii_types_found:
            log_audit("INFO", "PII_REDACTION", {
                "session_id": session_id,
                "pii_types_redacted": pii_types_found,
                "request_count": request_count,
            })

    log_audit("INFO", "SECURITY_CHECK_PASS", {
        "session_id": session_id,
        "request_count": request_count,
        "pii_types_redacted": pii_types_found,
    })
    return Event(output=scrubbed_text, route="PASS", state={"user_prompt": scrubbed_text})


async def security_event_handler(node_input: str) -> Event:
    yield Event(
        content=types.Content(
            role="model",
            parts=[types.Part.from_text(text=f"⚠️ **Security Alert:** {node_input}")],
        ),
        route="SECURITY_EVENT",
    )
    yield Event(output={"error": node_input})

async def human_approval_gate(ctx: Context, node_input: LifePlan) -> Event:
    plan_dict = node_input if isinstance(node_input, dict) else node_input.model_dump()
    requires_approval = plan_dict.get("requires_approval", False)

    if not requires_approval:
        yield Event(output=plan_dict, route="APPROVED")
        return

    if not ctx.resume_inputs:
        yield RequestInput(
            interrupt_id="approve_plan",
            message="A new life plan has been generated with major changes. Please review and approve it. Reply 'approve' to accept, or describe any changes you want to make."
        )
        return

    user_response = ctx.resume_inputs.get("approve_plan", "").strip().lower()
    if user_response == "approve" or "yes" in user_response:
        yield Event(output=plan_dict, route="APPROVED")
        return
    else:
        # Save requested changes to state and route back
        yield Event(output=user_response, route="REJECTED", state={"change_request": user_response})
        return

async def final_output(node_input: dict) -> Event:
    summary = node_input.get("plan_summary", "")
    schedule = node_input.get("schedule", [])
    tasks = node_input.get("tasks", [])
    wellness = node_input.get("wellness", {})

    md = f"## 🗓️ Your Approved Life Plan\n\n"
    md += f"**Summary:** {summary}\n\n"

    md += "### ⏰ Daily Schedule\n"
    for item in schedule:
        md += f"- **{item.get('time_slot')}:** {item.get('activity')} *({item.get('notes', '')})*\n"
    md += "\n"

    md += "### 📋 Task Checklist\n"
    for task in tasks:
        md += f"- **[{task.get('priority')}]** {task.get('task')}"
        if task.get('deadline'):
            md += f" (Due: {task.get('deadline')})"
        md += "\n"
    md += "\n"

    md += "### 🥗 Wellness & Habits\n"
    if wellness:
        md += f"- **Workout:** {wellness.get('workout', 'None')}\n"
        md += f"- **Meals:** {', '.join(wellness.get('meals', [])) if isinstance(wellness.get('meals'), list) else wellness.get('meals', 'None')}\n"
        md += f"- **Hydration:** {wellness.get('hydration_goals', 'None')}\n"

    yield Event(content=types.Content(role='model', parts=[types.Part.from_text(text=md)]))
    yield Event(output=node_input)

async def init_workflow_state(callback_context: CallbackContext):
    """Before-agent callback: secondary safety net for state initialisation.

    security_checkpoint (a function node) handles the primary init above.
    This callback guards against any future re-entrant agent invocations
    where the function node hasn't run yet.
    """
    state = callback_context.state
    state.setdefault("user_prompt", "")
    state.setdefault("last_plan", "")
    state.setdefault("change_request", "")

# 6. Workflow Definition
root_agent = Workflow(
    name="life_planner_workflow",
    edges=[
        ('START', security_checkpoint),
        (security_checkpoint, {"SECURITY_EVENT": security_event_handler, "PASS": orchestrator}),
        (orchestrator, human_approval_gate),
        (human_approval_gate, {"REJECTED": orchestrator, "APPROVED": final_output}),
    ],
    before_agent_callback=init_workflow_state,
)

app = App(
    root_agent=root_agent,
    name="app",
    resumability_config=ResumabilityConfig(is_resumable=True)
)
