# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
import logging
import os
import subprocess
import socket
import time
from typing import Any, Optional

# Load environment variables from .env file at runtime
from dotenv import load_dotenv
load_dotenv()

# --- GCP / Vertex AI imports (only needed in production) ---
try:
    import vertexai
    from google.adk.artifacts import GcsArtifactService, InMemoryArtifactService
    from google.cloud import logging as google_cloud_logging
    from vertexai.agent_engines.templates.adk import AdkApp
    _GCP_AVAILABLE = True
except ImportError:
    _GCP_AVAILABLE = False
    InMemoryArtifactService = None  # will be imported via conditional below

try:
    from google.adk.artifacts import InMemoryArtifactService as _InMem
    InMemoryArtifactService = _InMem
except Exception:
    InMemoryArtifactService = None

from app.agent import app as adk_app

try:
    from app.app_utils.telemetry import setup_telemetry
except Exception:
    def setup_telemetry(): pass

try:
    from app.app_utils.typing import Feedback
except Exception:
    Feedback = None


if _GCP_AVAILABLE:
    class AgentEngineApp(AdkApp):
        def set_up(self) -> None:
            """Initialize the agent engine app with logging and telemetry."""
            vertexai.init()
           # setup_telemetry()
            super().set_up()
            logging.basicConfig(level=logging.INFO)
            logging_client = google_cloud_logging.Client()
            self.logger = logging_client.logger(__name__)
            if gemini_location:
                os.environ["GOOGLE_CLOUD_LOCATION"] = gemini_location

        def register_feedback(self, feedback: dict[str, Any]) -> None:
            """Collect and log feedback."""
            if Feedback:
                feedback_obj = Feedback.model_validate(feedback)
                self.logger.log_struct(feedback_obj.model_dump(), severity="INFO")

        def register_operations(self) -> dict[str, list[str]]:
            """Registers the operations of the Agent."""
            operations = super().register_operations()
            operations[""] = [*operations.get("", []), "register_feedback"]
            return operations

        def clone(self) -> "AgentEngineApp":
            """Returns a clone of the Agent Runtime application."""
            return self
else:
    AgentEngineApp = None


gemini_location = os.environ.get("GOOGLE_CLOUD_LOCATION")
logs_bucket_name = os.environ.get("LOGS_BUCKET_NAME")
agent_runtime = None
if AgentEngineApp is not None:
    try:
        # Initialize vertexai with a project ID to avoid instantiation errors in local dev
        import vertexai
        gcp_project = os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("GCP_PROJECT") or "dummy-project"
        vertexai.init(project=gcp_project, location=gemini_location)
        
        agent_runtime = AgentEngineApp(
            app=adk_app,
            artifact_service_builder=lambda: (
                GcsArtifactService(bucket_name=logs_bucket_name)
                if logs_bucket_name and _GCP_AVAILABLE
                else (InMemoryArtifactService() if InMemoryArtifactService else None)
            ),
        )
    except Exception as e:
        print(f"Warning: Could not initialize Vertex AI AgentEngineApp (expected in local dev): {e}")




# ==============================================================================
# PRODUCTION WEB SERVER EXTENSION
# ==============================================================================
import httpx
import json
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException, Depends, Header, Cookie
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from app.database import (
    init_db, register_user, authenticate_user, create_session,
    get_user_by_token, delete_session, update_user_profile,
    save_plan, get_plan_by_date, get_previous_plans,
    toggle_task, toggle_schedule, log_mood, get_moods, get_progress_stats
)

# Setup database
init_db()

@asynccontextmanager
async def lifespan(application: FastAPI):
    ensure_adk_server()
    yield

app = FastAPI(title="AI Life Planner Web Portal", lifespan=lifespan)

# CORS setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Background ADK Server Check
def check_port(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((host, port)) == 0

def ensure_adk_server():
    if not check_port("127.0.0.1", 18081):
        print("Starting ADK Agent Server on 127.0.0.1:18081...")
        cmd = [
            "uv", "run", "adk", "web", "app", 
            "--host", "127.0.0.1", 
            "--port", "18081"
        ]
        # On Windows, we prevent the command window from popping up
        startupinfo = None
        if os.name == 'nt':
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
        )
        # Give the server a moment to start
        time.sleep(3)

# Startup is now handled by the lifespan context manager above

# --- Auth Dependency ---
async def get_current_user(
    authorization: Optional[str] = Header(None),
    session_token: Optional[str] = Cookie(None)
):
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ")[1]
    elif session_token:
        token = session_token
        
    if not token:
        raise HTTPException(status_code=401, detail="Authentication token missing")
        
    user = get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token or session expired")
    return user

# --- Pydantic Request Models ---
class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str

class LoginRequest(BaseModel):
    email: str
    password: str

class ProfileUpdateRequest(BaseModel):
    name: str
    fitness_goal: str
    dietary_preference: str
    wake_time: str
    sleep_time: str
    preferred_workout: str

class PlanGenerateRequest(BaseModel):
    prompt: str
    date: str
    resume_input: Optional[str] = None
    interrupt_id: Optional[str] = None

class PlanSaveRequest(BaseModel):
    date: str
    plan_summary: str
    wellness_workout: str
    wellness_meals: list[str]
    wellness_hydration: str
    schedule: list[dict]
    tasks: list[dict]

class MoodLogRequest(BaseModel):
    date: str
    mood_score: int
    note: Optional[str] = None

class ToggleRequest(BaseModel):
    completed: bool

# --- REST APIs ---

@app.post("/api/auth/register")
def auth_register(req: RegisterRequest):
    user_id = register_user(req.email, req.password, req.name)
    if not user_id:
        raise HTTPException(status_code=400, detail="Email is already registered")
    token = create_session(user_id)
    return {"token": token, "user": {"id": user_id, "email": req.email, "name": req.name}}

@app.post("/api/auth/login")
def auth_login(req: LoginRequest):
    user = authenticate_user(req.email, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_session(user["id"])
    return {
        "token": token, 
        "user": {
            "id": user["id"], 
            "email": req.email, 
            "name": user["name"]
        }
    }

@app.post("/api/auth/logout")
def auth_logout(authorization: Optional[str] = Header(None), session_token: Optional[str] = Cookie(None)):
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ")[1]
    elif session_token:
        token = session_token
    if token:
        delete_session(token)
    return {"detail": "Logged out successfully"}

@app.get("/api/auth/me")
def auth_me(user: dict = Depends(get_current_user)):
    # Remove sensitive fields
    user.pop("password", None)
    return user

@app.put("/api/profile")
def update_profile(req: ProfileUpdateRequest, user: dict = Depends(get_current_user)):
    update_user_profile(
        user["id"], req.name, req.fitness_goal, req.dietary_preference,
        req.wake_time, req.sleep_time, req.preferred_workout
    )
    return {"detail": "Profile updated successfully"}

# --- Planner integration ---

@app.post("/api/planner/generate")
async def generate_plan_stream(req: PlanGenerateRequest, user: dict = Depends(get_current_user)):
    # Build the RunAgentRequest payload for the ADK Server.
    # IMPORTANT: app_name MUST match App(name="app") defined in agent.py.
    # The ADK web server registers the app under the name given to App(), which is "app".
    user_id_str = f"user_{user['id']}"
    session_id_str = f"session_{user['id']}"
    adk_app_name = "app"  # Must match App(name="app", ...) in agent.py
    adk_base_url = "http://127.0.0.1:18081"

    payload = {
        "app_name": adk_app_name,
        "user_id": user_id_str,
        "session_id": session_id_str,
        "streaming": True
    }

    if req.resume_input and req.interrupt_id:
        # User is responding to a HITL approval pause
        # ADK runner expects function responses in parts
        payload["new_message"] = {
            "role": "user",
            "parts": [
                {
                    "function_response": {
                        "name": req.interrupt_id,
                        "id": req.interrupt_id,
                        "response": {"response": req.resume_input}
                    }
                }
            ]
        }
    else:
        # Fresh query — include message and reset state
        payload["new_message"] = {
            "role": "user",
            "parts": [
                {"text": req.prompt}
            ]
        }
        payload["state_delta"] = {
            "user_prompt": req.prompt,
            "change_request": ""
        }

    async def event_generator():
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream("POST", f"{adk_base_url}/run_sse", json=payload) as r:
                    if r.status_code != 200:
                        body = await r.aread()
                        error_data = {"error": f"ADK agent returned HTTP {r.status_code}: {body.decode()[:300]}"}
                        yield f"data: {json.dumps(error_data)}\n\n"
                        return
                    async for line in r.aiter_lines():
                        if line.strip():
                            yield f"{line}\n\n"
        except Exception as e:
            import traceback
            traceback.print_exc()
            error_data = {
                "error": f"Connection to AI Planner Agent failed: {str(e)}"
            }
            yield f"data: {json.dumps(error_data)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.post("/api/planner/approve")
def approve_plan(req: PlanSaveRequest, user: dict = Depends(get_current_user)):
    try:
        save_plan(
            user["id"], req.date, req.plan_summary, req.wellness_workout,
            req.wellness_meals, req.wellness_hydration, req.schedule, req.tasks
        )
        return {"detail": "Plan approved and saved successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save plan: {str(e)}")

@app.get("/api/planner/history")
def plan_history(user: dict = Depends(get_current_user)):
    dates = get_previous_plans(user["id"])
    return {"dates": dates}

@app.get("/api/planner/plan/{plan_date}")
def get_plan(plan_date: str, user: dict = Depends(get_current_user)):
    plan = get_plan_by_date(user["id"], plan_date)
    if not plan:
        raise HTTPException(status_code=404, detail="No plan found for this date")
    return plan

@app.post("/api/planner/tasks/{task_id}/toggle")
def toggle_task_completion(task_id: int, req: ToggleRequest, user: dict = Depends(get_current_user)):
    toggle_task(task_id, req.completed)
    return {"detail": "Task completion toggled"}

# Support raw dict toggle for tasks
@app.post("/api/planner/tasks/{task_id}/toggle_raw")
async def toggle_task_completion_raw(task_id: int, request: Request, user: dict = Depends(get_current_user)):
    body = await request.json()
    completed = body.get("completed", False)
    toggle_task(task_id, completed)
    return {"detail": "Task completion toggled"}

@app.post("/api/planner/schedule/{item_id}/toggle")
def toggle_schedule_completion(item_id: int, req: ToggleRequest, user: dict = Depends(get_current_user)):
    toggle_schedule(item_id, req.completed)
    return {"detail": "Schedule item completion toggled"}

@app.post("/api/planner/schedule/{item_id}/toggle_raw")
async def toggle_schedule_completion_raw(item_id: int, request: Request, user: dict = Depends(get_current_user)):
    body = await request.json()
    completed = body.get("completed", False)
    toggle_schedule(item_id, completed)
    return {"detail": "Schedule item completion toggled"}

# --- Progress & Mood Logs ---

@app.post("/api/progress/mood")
def log_user_mood(req: MoodLogRequest, user: dict = Depends(get_current_user)):
    log_mood(user["id"], req.date, req.mood_score, req.note)
    return {"detail": "Mood logged successfully"}

@app.get("/api/progress/moods")
def get_user_moods(user: dict = Depends(get_current_user)):
    moods = get_moods(user["id"])
    return {"moods": moods}

@app.get("/api/progress/stats")
def get_user_progress(user: dict = Depends(get_current_user)):
    stats = get_progress_stats(user["id"])
    return stats

# --- Serve Static Website ---
static_dir = os.path.join(os.path.dirname(__file__), "static")
if not os.path.exists(static_dir):
    os.makedirs(static_dir, exist_ok=True)
    os.makedirs(os.path.join(static_dir, "css"), exist_ok=True)
    os.makedirs(os.path.join(static_dir, "js"), exist_ok=True)

app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/", response_class=HTMLResponse)
def serve_index():
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return f.read()
    return """
    <html>
        <head><title>Life Planner Loading...</title></head>
        <body style="background:#0a0e1a; color:#fff; font-family:sans-serif; text-align:center; padding-top:100px;">
            <h1>Life Planner Frontend Assets Missing</h1>
            <p>Please wait, the assistant is building the frontend...</p>
        </body>
    </html>
    """
