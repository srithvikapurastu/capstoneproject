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
"""
Unit tests for app/database.py — auth, profile, plan CRUD, and analytics.

All tests use an isolated in-memory/tmp SQLite database so they never
touch the production life_planner.db file.
"""

import os
import sqlite3
import tempfile
import pytest

# Patch DB_PATH before importing the module under test
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
TEST_DB = _tmp.name

import app.database as db_module

# Redirect database module to use the temp DB
db_module.DB_PATH = TEST_DB


@pytest.fixture(autouse=True)
def fresh_db():
    """Ensure tables exist and wipe all rows before every test."""
    # Always initialise schema (CREATE TABLE IF NOT EXISTS is idempotent)
    db_module.init_db()
    # Now clear all rows in dependency order
    conn = sqlite3.connect(TEST_DB)
    conn.execute("PRAGMA foreign_keys = OFF")
    for table in ["mood_logs", "task_items", "schedule_items", "plans", "sessions", "users"]:
        conn.execute(f"DELETE FROM {table}")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.commit()
    conn.close()
    yield


# ── User Registration & Auth ─────────────────────────────────────────────────

class TestUserAuth:
    def test_register_returns_user_id(self):
        uid = db_module.register_user("alice@test.com", "pass123", "Alice")
        assert uid is not None
        assert isinstance(uid, int)
        assert uid > 0

    def test_register_duplicate_email_returns_none(self):
        db_module.register_user("dup@test.com", "pass", "Dup")
        uid2 = db_module.register_user("dup@test.com", "other", "Dup2")
        assert uid2 is None

    def test_register_normalises_email_to_lowercase(self):
        db_module.register_user("Bob@Test.COM", "pw", "Bob")
        user = db_module.authenticate_user("bob@test.com", "pw")
        assert user is not None
        assert user["name"] == "Bob"

    def test_authenticate_valid_credentials(self):
        db_module.register_user("carol@test.com", "secret", "Carol")
        user = db_module.authenticate_user("carol@test.com", "secret")
        assert user is not None
        assert user["name"] == "Carol"

    def test_authenticate_wrong_password_returns_none(self):
        db_module.register_user("dave@test.com", "correct", "Dave")
        user = db_module.authenticate_user("dave@test.com", "wrong")
        assert user is None

    def test_authenticate_unknown_email_returns_none(self):
        user = db_module.authenticate_user("ghost@test.com", "pw")
        assert user is None


# ── Session Management ───────────────────────────────────────────────────────

class TestSessions:
    def test_create_session_returns_token(self):
        uid = db_module.register_user("e@test.com", "pw", "E")
        token = db_module.create_session(uid)
        assert token is not None
        assert len(token) == 64  # secrets.token_hex(32)

    def test_get_user_by_valid_token(self):
        uid = db_module.register_user("f@test.com", "pw", "F")
        token = db_module.create_session(uid)
        user = db_module.get_user_by_token(token)
        assert user is not None
        assert user["id"] == uid

    def test_get_user_by_invalid_token_returns_none(self):
        user = db_module.get_user_by_token("deadbeef" * 8)
        assert user is None

    def test_delete_session_invalidates_token(self):
        uid = db_module.register_user("g@test.com", "pw", "G")
        token = db_module.create_session(uid)
        db_module.delete_session(token)
        user = db_module.get_user_by_token(token)
        assert user is None


# ── Profile Update ───────────────────────────────────────────────────────────

class TestProfileUpdate:
    def test_update_profile_persists_fields(self):
        uid = db_module.register_user("h@test.com", "pw", "H")
        db_module.update_user_profile(uid, "Helena", "weight_loss", "vegan", "05:30", "21:00", "running")
        token = db_module.create_session(uid)
        user = db_module.get_user_by_token(token)
        assert user["name"] == "Helena"
        assert user["fitness_goal"] == "weight_loss"
        assert user["dietary_preference"] == "vegan"
        assert user["wake_time"] == "05:30"
        assert user["preferred_workout"] == "running"


# ── Plan CRUD ────────────────────────────────────────────────────────────────

SAMPLE_SCHEDULE = [
    {"time_slot": "07:00 - 07:45", "activity": "Morning Run", "notes": "Easy pace"},
    {"time_slot": "09:00 - 10:00", "activity": "Team Standup", "notes": ""},
]
SAMPLE_TASKS = [
    {"task": "Finish project report", "priority": "High", "deadline": "2026-07-03"},
    {"task": "Buy groceries", "priority": "Low", "deadline": ""},
]


class TestPlanCrud:
    def _make_user_and_plan(self, date="2026-07-03"):
        uid = db_module.register_user("plan@test.com", "pw", "Planner")
        db_module.save_plan(
            uid, date,
            "Great productive day",
            "30-min strength training",
            ["Oats + protein", "Chicken salad", "Greek yogurt"],
            "2.5 L water",
            SAMPLE_SCHEDULE,
            SAMPLE_TASKS,
        )
        return uid

    def test_save_plan_and_retrieve(self):
        uid = self._make_user_and_plan()
        plan = db_module.get_plan_by_date(uid, "2026-07-03")
        assert plan is not None
        assert plan["plan_summary"] == "Great productive day"
        assert plan["wellness_workout"] == "30-min strength training"
        assert isinstance(plan["wellness_meals"], list)
        assert len(plan["wellness_meals"]) == 3

    def test_plan_schedule_items_saved(self):
        uid = self._make_user_and_plan()
        plan = db_module.get_plan_by_date(uid, "2026-07-03")
        assert len(plan["schedule"]) == 2
        assert plan["schedule"][0]["activity"] == "Morning Run"

    def test_plan_task_items_saved(self):
        uid = self._make_user_and_plan()
        plan = db_module.get_plan_by_date(uid, "2026-07-03")
        assert len(plan["tasks"]) == 2
        assert plan["tasks"][0]["task"] == "Finish project report"
        assert plan["tasks"][0]["priority"] == "High"

    def test_no_plan_returns_none(self):
        uid = db_module.register_user("noplan@test.com", "pw", "NoPlan")
        result = db_module.get_plan_by_date(uid, "2026-01-01")
        assert result is None

    def test_save_plan_overwrites_previous_for_same_date(self):
        uid = self._make_user_and_plan()
        db_module.save_plan(
            uid, "2026-07-03",
            "Revised plan",
            "Yoga session",
            ["Smoothie"],
            "3L",
            [{"time_slot": "08:00 - 09:00", "activity": "Yoga", "notes": ""}],
            [{"task": "Meditate", "priority": "Medium", "deadline": ""}],
        )
        plan = db_module.get_plan_by_date(uid, "2026-07-03")
        assert plan["plan_summary"] == "Revised plan"
        assert len(plan["schedule"]) == 1
        assert len(plan["tasks"]) == 1

    def test_get_previous_plans_lists_dates(self):
        uid = db_module.register_user("hist@test.com", "pw", "History")
        for d in ["2026-07-01", "2026-07-02", "2026-07-03"]:
            db_module.save_plan(uid, d, "Plan", "Workout", [], "2L", [], [])
        dates = db_module.get_previous_plans(uid)
        assert "2026-07-01" in dates
        assert "2026-07-02" in dates
        assert "2026-07-03" in dates


# ── Toggle Completion ────────────────────────────────────────────────────────

class TestToggleCompletion:
    def _make_plan_with_items(self):
        uid = db_module.register_user("tog@test.com", "pw", "Toggler")
        db_module.save_plan(
            uid, "2026-07-03", "Plan", "Workout", [], "2L",
            [{"time_slot": "09:00", "activity": "Standup", "notes": ""}],
            [{"task": "Write tests", "priority": "High", "deadline": ""}],
        )
        plan = db_module.get_plan_by_date(uid, "2026-07-03")
        return uid, plan

    def test_toggle_task_to_completed(self):
        uid, plan = self._make_plan_with_items()
        task_id = plan["tasks"][0]["id"]
        db_module.toggle_task(task_id, True)
        refreshed = db_module.get_plan_by_date(uid, "2026-07-03")
        assert refreshed["tasks"][0]["completed"] == 1

    def test_toggle_task_back_to_incomplete(self):
        uid, plan = self._make_plan_with_items()
        task_id = plan["tasks"][0]["id"]
        db_module.toggle_task(task_id, True)
        db_module.toggle_task(task_id, False)
        refreshed = db_module.get_plan_by_date(uid, "2026-07-03")
        assert refreshed["tasks"][0]["completed"] == 0

    def test_toggle_schedule_item_to_completed(self):
        uid, plan = self._make_plan_with_items()
        sched_id = plan["schedule"][0]["id"]
        db_module.toggle_schedule(sched_id, True)
        refreshed = db_module.get_plan_by_date(uid, "2026-07-03")
        assert refreshed["schedule"][0]["completed"] == 1


# ── Mood Logging ─────────────────────────────────────────────────────────────

class TestMoodLogging:
    def test_log_mood_and_retrieve(self):
        uid = db_module.register_user("mood@test.com", "pw", "Moody")
        db_module.log_mood(uid, "2026-07-03", 8, "Feeling great today!")
        moods = db_module.get_moods(uid)
        assert len(moods) == 1
        assert moods[0]["mood_score"] == 8
        assert moods[0]["note"] == "Feeling great today!"

    def test_log_multiple_moods(self):
        uid = db_module.register_user("mood2@test.com", "pw", "Multi")
        db_module.log_mood(uid, "2026-07-01", 5, "Okay day")
        db_module.log_mood(uid, "2026-07-02", 9, "Amazing day")
        moods = db_module.get_moods(uid)
        assert len(moods) == 2

    def test_log_mood_overwrites_same_date(self):
        uid = db_module.register_user("mood3@test.com", "pw", "Overwrite")
        db_module.log_mood(uid, "2026-07-03", 3, "Rough start")
        db_module.log_mood(uid, "2026-07-03", 7, "Got better!")
        moods = db_module.get_moods(uid)
        assert len(moods) == 1
        assert moods[0]["mood_score"] == 7


# ── Progress Analytics ───────────────────────────────────────────────────────

class TestProgressStats:
    def test_progress_stats_returns_daily_and_weekly(self):
        uid = db_module.register_user("stats@test.com", "pw", "Stats")
        db_module.save_plan(
            uid, "2026-07-03", "Plan", "Workout", [], "2L",
            [],
            [
                {"task": "Task A", "priority": "High", "deadline": ""},
                {"task": "Task B", "priority": "Low", "deadline": ""},
            ],
        )
        plan = db_module.get_plan_by_date(uid, "2026-07-03")
        db_module.toggle_task(plan["tasks"][0]["id"], True)

        stats = db_module.get_progress_stats(uid)
        assert "daily" in stats
        assert "weekly" in stats
        today = next((d for d in stats["daily"] if d["date"] == "2026-07-03"), None)
        assert today is not None
        assert today["total_tasks"] == 2
        assert today["completed_tasks"] == 1
