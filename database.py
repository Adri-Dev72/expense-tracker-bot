import sqlite3
from datetime import datetime

DB_FILE = "expenses.db"   # the filing cabinet, saved next to your code


# ---------- Two small helpers that open and close the cabinet ----------

def connect():
    return sqlite3.connect(DB_FILE)


def execute(sql, params=()):
    """Runs one command that changes data. Returns how many rows it changed."""
    db = connect()
    cursor = db.execute(sql, params)
    db.commit()
    changed = cursor.rowcount
    db.close()
    return changed


def fetch_all(sql, params=()):
    """Runs one question and returns all the matching rows."""
    db = connect()
    rows = db.execute(sql, params).fetchall()
    db.close()
    return rows


def setup_database():
    """Creates the three lists (tables) if they don't exist yet."""
    execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            merchant TEXT NOT NULL,
            category TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            chat_id INTEGER NOT NULL
        )
    """)


# ---------- People (so the bot knows where to send reports later) ----------

def save_user(user_id, chat_id):
    execute("INSERT OR REPLACE INTO users (user_id, chat_id) VALUES (?, ?)",
            (user_id, chat_id))


def get_all_users():
    """Returns a list of (user_id, chat_id)."""
    return fetch_all("SELECT user_id, chat_id FROM users")


# ---------- Categories ----------

def get_categories(user_id):
    """Returns this person's category names as a list (empty if no setup yet)."""
    rows = fetch_all("SELECT name FROM categories WHERE user_id = ? ORDER BY id",
                     (user_id,))
    return [row[0] for row in rows]


def save_categories(user_id, names):
    """Replaces this person's category list with the new one."""
    db = connect()
    db.execute("DELETE FROM categories WHERE user_id = ?", (user_id,))
    db.executemany("INSERT INTO categories (user_id, name) VALUES (?, ?)",
                   [(user_id, name) for name in names])
    db.commit()
    db.close()


# ---------- Expenses ----------

def add_expense(user_id, amount, merchant, category):
    """Saves one expense. user_id keeps each person's data separate."""
    execute(
        "INSERT INTO expenses (user_id, amount, merchant, category, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, merchant, category,
         datetime.now().isoformat(timespec="seconds")),
    )


def get_last_expense(user_id):
    """Returns (amount, merchant, category, created_at) or None."""
    rows = fetch_all(
        "SELECT amount, merchant, category, created_at FROM expenses "
        "WHERE user_id = ? ORDER BY id DESC LIMIT 1",
        (user_id,),
    )
    return rows[0] if rows else None


def get_expense(user_id, expense_id):
    """Returns (amount, merchant, category, created_at) or None."""
    rows = fetch_all(
        "SELECT amount, merchant, category, created_at FROM expenses "
        "WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    )
    return rows[0] if rows else None


def get_recent_expenses(user_id, limit, offset=0):
    """Newest first. Each row is (id, amount, merchant, category, created_at)."""
    return fetch_all(
        "SELECT id, amount, merchant, category, created_at FROM expenses "
        "WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
        (user_id, limit, offset),
    )


def count_expenses(user_id):
    return fetch_all("SELECT COUNT(*) FROM expenses WHERE user_id = ?",
                     (user_id,))[0][0]


def get_expenses_between(user_id, start_iso, end_iso):
    """Oldest first: every expense from start (included) up to end (not included)."""
    return fetch_all(
        "SELECT id, amount, merchant, category, created_at FROM expenses "
        "WHERE user_id = ? AND created_at >= ? AND created_at < ? "
        "ORDER BY created_at, id",
        (user_id, start_iso, end_iso),
    )


def delete_expense(user_id, expense_id):
    """Deletes one expense. Returns True if something was deleted."""
    return execute("DELETE FROM expenses WHERE id = ? AND user_id = ?",
                   (expense_id, user_id)) > 0