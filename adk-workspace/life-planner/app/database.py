import sqlite3
import os
import json
import secrets
from datetime import datetime, date

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "life_planner.db")

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Users table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        name TEXT NOT NULL,
        fitness_goal TEXT DEFAULT 'maintenance',
        dietary_preference TEXT DEFAULT 'balanced',
        wake_time TEXT DEFAULT '06:30',
        sleep_time TEXT DEFAULT '22:30',
        preferred_workout TEXT DEFAULT 'strength_training',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    # Sessions table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)
    
    # Plans table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        plan_summary TEXT,
        wellness_workout TEXT,
        wellness_meals TEXT, -- JSON array of strings
        wellness_hydration TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        UNIQUE(user_id, date)
    )
    """)
    
    # Schedule Items table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS schedule_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_id INTEGER NOT NULL,
        time_slot TEXT NOT NULL,
        activity TEXT NOT NULL,
        notes TEXT,
        completed INTEGER DEFAULT 0,
        FOREIGN KEY (plan_id) REFERENCES plans(id) ON DELETE CASCADE
    )
    """)
    
    # Task Items table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS task_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_id INTEGER NOT NULL,
        task TEXT NOT NULL,
        priority TEXT NOT NULL,
        deadline TEXT,
        completed INTEGER DEFAULT 0,
        FOREIGN KEY (plan_id) REFERENCES plans(id) ON DELETE CASCADE
    )
    """)
    
    # Mood Logs table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS mood_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        mood_score INTEGER NOT NULL,
        note TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        UNIQUE(user_id, date)
    )
    """)
    
    conn.commit()
    conn.close()

# --- Auth operations ---

def register_user(email, password, name):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (email, password, name) VALUES (?, ?, ?)",
            (email.strip().lower(), password, name.strip())
        )
        conn.commit()
        user_id = cursor.lastrowid
        return user_id
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()

def authenticate_user(email, password):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, password, name FROM users WHERE email = ?",
        (email.strip().lower(),)
    )
    row = cursor.fetchone()
    conn.close()
    if row and row['password'] == password: # Simple matching for dev
        return dict(row)
    return None

def create_session(user_id):
    token = secrets.token_hex(32)
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO sessions (token, user_id) VALUES (?, ?)",
        (token, user_id)
    )
    conn.commit()
    conn.close()
    return token

def get_user_by_token(token):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT u.* FROM users u 
        JOIN sessions s ON u.id = s.user_id 
        WHERE s.token = ?
    """, (token,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return dict(row)
    return None

def delete_session(token):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()
    conn.close()

def update_user_profile(user_id, name, fitness_goal, dietary_preference, wake_time, sleep_time, preferred_workout):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE users SET 
            name = ?, 
            fitness_goal = ?, 
            dietary_preference = ?, 
            wake_time = ?, 
            sleep_time = ?, 
            preferred_workout = ?
        WHERE id = ?
    """, (name, fitness_goal, dietary_preference, wake_time, sleep_time, preferred_workout, user_id))
    conn.commit()
    conn.close()

# --- Plan operations ---

def save_plan(user_id, plan_date, plan_summary, wellness_workout, wellness_meals, wellness_hydration, schedule_list, task_list):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Insert or replace plan
        cursor.execute("""
            INSERT OR REPLACE INTO plans 
            (user_id, date, plan_summary, wellness_workout, wellness_meals, wellness_hydration) 
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            user_id, 
            plan_date, 
            plan_summary, 
            wellness_workout, 
            json.dumps(wellness_meals), 
            wellness_hydration
        ))
        
        # Get the plan_id
        cursor.execute("SELECT id FROM plans WHERE user_id = ? AND date = ?", (user_id, plan_date))
        plan_id = cursor.fetchone()['id']
        
        # Clear existing schedule and tasks for this plan
        cursor.execute("DELETE FROM schedule_items WHERE plan_id = ?", (plan_id,))
        cursor.execute("DELETE FROM task_items WHERE plan_id = ?", (plan_id,))
        
        # Insert new schedule items
        for item in schedule_list:
            cursor.execute("""
                INSERT INTO schedule_items (plan_id, time_slot, activity, notes) 
                VALUES (?, ?, ?, ?)
            """, (plan_id, item.get('time_slot'), item.get('activity'), item.get('notes', '')))
            
        # Insert new task items
        for task in task_list:
            cursor.execute("""
                INSERT INTO task_items (plan_id, task, priority, deadline) 
                VALUES (?, ?, ?, ?)
            """, (plan_id, task.get('task'), task.get('priority'), task.get('deadline', '')))
            
        conn.commit()
        return plan_id
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def get_plan_by_date(user_id, plan_date):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM plans WHERE user_id = ? AND date = ?", (user_id, plan_date))
    plan_row = cursor.fetchone()
    
    if not plan_row:
        conn.close()
        return None
        
    plan = dict(plan_row)
    plan['wellness_meals'] = json.loads(plan['wellness_meals'] or "[]")
    
    # Get schedule items
    cursor.execute("SELECT * FROM schedule_items WHERE plan_id = ?", (plan['id'],))
    plan['schedule'] = [dict(r) for r in cursor.fetchall()]
    
    # Get task items
    cursor.execute("SELECT * FROM task_items WHERE plan_id = ?", (plan['id'],))
    plan['tasks'] = [dict(r) for r in cursor.fetchall()]
    
    conn.close()
    return plan

def get_previous_plans(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT date FROM plans WHERE user_id = ? ORDER BY date DESC LIMIT 30", (user_id,))
    dates = [row['date'] for row in cursor.fetchall()]
    conn.close()
    return dates

# --- Toggle Checkbox Status ---

def toggle_task(task_id, completed):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE task_items SET completed = ? WHERE id = ?", (1 if completed else 0, task_id))
    conn.commit()
    conn.close()

def toggle_schedule(item_id, completed):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE schedule_items SET completed = ? WHERE id = ?", (1 if completed else 0, item_id))
    conn.commit()
    conn.close()

# --- Mood Logging ---

def log_mood(user_id, mood_date, mood_score, note):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR REPLACE INTO mood_logs (user_id, date, mood_score, note) 
        VALUES (?, ?, ?, ?)
    """, (user_id, mood_date, mood_score, note))
    conn.commit()
    conn.close()

def get_moods(user_id, limit=30):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT date, mood_score, note FROM mood_logs WHERE user_id = ? ORDER BY date ASC LIMIT ?", (user_id, limit))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

# --- Analytics/Progress stats ---

def get_progress_stats(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Daily progress for the last 7 days with plans
    cursor.execute("""
        SELECT p.date, 
               COUNT(t.id) as total_tasks, 
               SUM(CASE WHEN t.completed = 1 THEN 1 ELSE 0 END) as completed_tasks
        FROM plans p
        LEFT JOIN task_items t ON p.id = t.plan_id
        WHERE p.user_id = ?
        GROUP BY p.date
        ORDER BY p.date DESC
        LIMIT 7
    """, (user_id,))
    
    daily_stats = [dict(r) for r in cursor.fetchall()]
    daily_stats.reverse() # Chronological
    
    # Weekly average stats (last 4 weeks)
    cursor.execute("""
        SELECT strftime('%W', p.date) as week_num,
               COUNT(t.id) as total_tasks, 
               SUM(CASE WHEN t.completed = 1 THEN 1 ELSE 0 END) as completed_tasks
        FROM plans p
        LEFT JOIN task_items t ON p.id = t.plan_id
        WHERE p.user_id = ?
        GROUP BY week_num
        ORDER BY week_num DESC
        LIMIT 4
    """, (user_id,))
    
    weekly_stats = [dict(r) for r in cursor.fetchall()]
    weekly_stats.reverse()
    
    conn.close()
    return {
        "daily": daily_stats,
        "weekly": weekly_stats
    }
