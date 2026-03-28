from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Iterable

DB_PATH = Path("savex.db")


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# =========================================================
# LOW-LEVEL HELPERS
# =========================================================
def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = ?
        """,
        (table_name,),
    ).fetchone()
    return row is not None


def _get_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def _add_column_if_missing(
    conn: sqlite3.Connection,
    table_name: str,
    column_name: str,
    column_sql: str,
) -> None:
    columns = _get_columns(conn, table_name)
    if column_name not in columns:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_sql}")


def _safe_update(
    conn: sqlite3.Connection,
    query: str,
    params: Iterable | tuple = (),
) -> None:
    conn.execute(query, params)


def _hash_password(password: str) -> str:
    return hashlib.sha256((password or "").encode("utf-8")).hexdigest()


# =========================================================
# SCHEMA CREATION
# =========================================================
def _create_core_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL DEFAULT '',
            phone_number TEXT DEFAULT '',
            birth_date TEXT DEFAULT '',
            gender TEXT DEFAULT '',
            current_status TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS income (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            category TEXT DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            received_date TEXT,
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL DEFAULT '',
            subcategory TEXT DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            expense_date TEXT,
            payment_method TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL DEFAULT '',
            monthly_limit REAL NOT NULL DEFAULT 0,
            alert_percent REAL NOT NULL DEFAULT 80,
            month_key TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            asset_name TEXT NOT NULL DEFAULT '',
            asset_type TEXT DEFAULT '',
            value REAL NOT NULL DEFAULT 0,
            purchase_value REAL DEFAULT 0,
            purchase_date TEXT,
            location TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS savings_goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            goal_name TEXT NOT NULL DEFAULT '',
            target_amount REAL NOT NULL DEFAULT 0,
            current_amount REAL NOT NULL DEFAULT 0,
            monthly_target REAL DEFAULT 0,
            priority TEXT DEFAULT 'Medium',
            target_date TEXT,
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            loan_name TEXT NOT NULL DEFAULT '',
            outstanding_amount REAL NOT NULL DEFAULT 0,
            due_date TEXT,
            interest_rate REAL DEFAULT 0,
            monthly_payment REAL DEFAULT 0,
            status TEXT DEFAULT 'active',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            deposit_name TEXT NOT NULL DEFAULT '',
            principal REAL NOT NULL DEFAULT 0,
            interest_rate REAL DEFAULT 0,
            start_date TEXT,
            maturity_date TEXT,
            expected_value REAL DEFAULT 0,
            institution TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS government_investments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            investment_name TEXT NOT NULL DEFAULT '',
            instrument_type TEXT DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            start_date TEXT,
            maturity_date TEXT,
            expected_return REAL DEFAULT 0,
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT '',
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            message TEXT NOT NULL DEFAULT '',
            context TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_preferences (
            user_id INTEGER PRIMARY KEY,
            theme_mode TEXT DEFAULT 'dark',
            sidebar_collapsed INTEGER DEFAULT 0,
            default_dashboard TEXT DEFAULT '/dashboard/home',
            chatbot_mode TEXT DEFAULT 'teaching',
            dashboard_density TEXT DEFAULT 'comfortable',
            country TEXT DEFAULT 'Sri Lanka',
            currency_code TEXT DEFAULT 'LKR',
            notify_loan_reminders INTEGER DEFAULT 1,
            notify_savings_alerts INTEGER DEFAULT 1,
            notify_budget_alerts INTEGER DEFAULT 1,
            notify_financial_tips INTEGER DEFAULT 1,
            notify_cse_updates INTEGER DEFAULT 1,
            notify_system_updates INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            plan_type TEXT NOT NULL DEFAULT 'trial',
            status TEXT NOT NULL DEFAULT 'active',
            amount REAL NOT NULL DEFAULT 0,
            start_date TEXT NOT NULL DEFAULT '',
            end_date TEXT NOT NULL DEFAULT '',
            billing_cycle TEXT NOT NULL DEFAULT 'trial',
            auto_renew INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )


def _create_indexes(conn: sqlite3.Connection) -> None:
    index_statements = [
        "CREATE INDEX IF NOT EXISTS idx_users_email ON users(email)",
        "CREATE INDEX IF NOT EXISTS idx_income_user_id ON income(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_expenses_user_id ON expenses(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_budgets_user_month ON budgets(user_id, month_key)",
        "CREATE INDEX IF NOT EXISTS idx_assets_user_id ON assets(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_savings_goals_user_id ON savings_goals(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_loans_user_id ON loans(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_deposits_user_id ON deposits(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_gov_inv_user_id ON government_investments(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_notifications_user_id ON notifications(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_chat_history_user_id ON chat_history(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_subscriptions_user_id ON subscriptions(user_id)",
    ]
    for statement in index_statements:
        conn.execute(statement)


# =========================================================
# MIGRATION FOR OLD/WRONG SCHEMA
# =========================================================
def _migrate_users(conn: sqlite3.Connection) -> None:
    if not _table_exists(conn, "users"):
        return

    _add_column_if_missing(conn, "users", "password_hash", "password_hash TEXT DEFAULT ''")
    _add_column_if_missing(conn, "users", "phone_number", "phone_number TEXT DEFAULT ''")
    _add_column_if_missing(conn, "users", "birth_date", "birth_date TEXT DEFAULT ''")
    _add_column_if_missing(conn, "users", "gender", "gender TEXT DEFAULT ''")
    _add_column_if_missing(conn, "users", "current_status", "current_status TEXT DEFAULT ''")
    _add_column_if_missing(conn, "users", "updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP")
    _add_column_if_missing(conn, "users", "created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP")

    columns = _get_columns(conn, "users")
    if "password" in columns:
        rows = conn.execute(
            "SELECT id, password, password_hash FROM users"
        ).fetchall()
        for row in rows:
            plain_password = row["password"] if "password" in row.keys() else ""
            current_hash = row["password_hash"] or ""
            if plain_password and not current_hash:
                conn.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (_hash_password(plain_password), row["id"]),
                )


def _migrate_income(conn: sqlite3.Connection) -> None:
    if not _table_exists(conn, "income"):
        return

    _add_column_if_missing(conn, "income", "category", "category TEXT DEFAULT ''")
    _add_column_if_missing(conn, "income", "received_date", "received_date TEXT")
    _add_column_if_missing(conn, "income", "notes", "notes TEXT DEFAULT ''")
    _add_column_if_missing(conn, "income", "created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP")
    _add_column_if_missing(conn, "income", "updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP")

    columns = _get_columns(conn, "income")
    if "date" in columns:
        conn.execute(
            """
            UPDATE income
            SET received_date = COALESCE(NULLIF(received_date, ''), date)
            WHERE date IS NOT NULL
            """
        )
    if "note" in columns:
        conn.execute(
            """
            UPDATE income
            SET notes = COALESCE(NULLIF(notes, ''), note)
            WHERE note IS NOT NULL
            """
        )


def _migrate_expenses(conn: sqlite3.Connection) -> None:
    if not _table_exists(conn, "expenses"):
        return

    _add_column_if_missing(conn, "expenses", "subcategory", "subcategory TEXT DEFAULT ''")
    _add_column_if_missing(conn, "expenses", "expense_date", "expense_date TEXT")
    _add_column_if_missing(conn, "expenses", "payment_method", "payment_method TEXT DEFAULT ''")
    _add_column_if_missing(conn, "expenses", "notes", "notes TEXT DEFAULT ''")
    _add_column_if_missing(conn, "expenses", "created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP")
    _add_column_if_missing(conn, "expenses", "updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP")

    columns = _get_columns(conn, "expenses")
    if "date" in columns:
        conn.execute(
            """
            UPDATE expenses
            SET expense_date = COALESCE(NULLIF(expense_date, ''), date)
            WHERE date IS NOT NULL
            """
        )
    if "note" in columns:
        conn.execute(
            """
            UPDATE expenses
            SET notes = COALESCE(NULLIF(notes, ''), note)
            WHERE note IS NOT NULL
            """
        )


def _migrate_budgets(conn: sqlite3.Connection) -> None:
    if not _table_exists(conn, "budgets"):
        return

    _add_column_if_missing(conn, "budgets", "monthly_limit", "monthly_limit REAL NOT NULL DEFAULT 0")
    _add_column_if_missing(conn, "budgets", "alert_percent", "alert_percent REAL NOT NULL DEFAULT 80")
    _add_column_if_missing(conn, "budgets", "month_key", "month_key TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "budgets", "created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP")
    _add_column_if_missing(conn, "budgets", "updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP")

    columns = _get_columns(conn, "budgets")
    if "limit_amount" in columns:
        conn.execute(
            """
            UPDATE budgets
            SET monthly_limit = COALESCE(monthly_limit, limit_amount)
            WHERE limit_amount IS NOT NULL
            """
        )
    if "month" in columns:
        conn.execute(
            """
            UPDATE budgets
            SET month_key = COALESCE(NULLIF(month_key, ''), month)
            WHERE month IS NOT NULL
            """
        )


def _migrate_user_preferences(conn: sqlite3.Connection) -> None:
    if not _table_exists(conn, "user_preferences"):
        return

    needed_columns = [
        ("theme_mode", "theme_mode TEXT DEFAULT 'dark'"),
        ("sidebar_collapsed", "sidebar_collapsed INTEGER DEFAULT 0"),
        ("default_dashboard", "default_dashboard TEXT DEFAULT '/dashboard/home'"),
        ("chatbot_mode", "chatbot_mode TEXT DEFAULT 'teaching'"),
        ("dashboard_density", "dashboard_density TEXT DEFAULT 'comfortable'"),
        ("country", "country TEXT DEFAULT 'Sri Lanka'"),
        ("currency_code", "currency_code TEXT DEFAULT 'LKR'"),
        ("notify_loan_reminders", "notify_loan_reminders INTEGER DEFAULT 1"),
        ("notify_savings_alerts", "notify_savings_alerts INTEGER DEFAULT 1"),
        ("notify_budget_alerts", "notify_budget_alerts INTEGER DEFAULT 1"),
        ("notify_financial_tips", "notify_financial_tips INTEGER DEFAULT 1"),
        ("notify_cse_updates", "notify_cse_updates INTEGER DEFAULT 1"),
        ("notify_system_updates", "notify_system_updates INTEGER DEFAULT 1"),
        ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ("updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP"),
    ]

    for column_name, column_sql in needed_columns:
        _add_column_if_missing(conn, "user_preferences", column_name, column_sql)

    columns = _get_columns(conn, "user_preferences")
    if "theme" in columns:
        conn.execute(
            """
            UPDATE user_preferences
            SET theme_mode = COALESCE(NULLIF(theme_mode, ''), theme)
            WHERE theme IS NOT NULL
            """
        )


def _migrate_simple_table(
    conn: sqlite3.Connection,
    table_name: str,
    required_columns: list[tuple[str, str]],
) -> None:
    if not _table_exists(conn, table_name):
        return
    for column_name, column_sql in required_columns:
        _add_column_if_missing(conn, table_name, column_name, column_sql)


def _run_migrations(conn: sqlite3.Connection) -> None:
    _migrate_users(conn)
    _migrate_income(conn)
    _migrate_expenses(conn)
    _migrate_budgets(conn)
    _migrate_user_preferences(conn)

    _migrate_simple_table(
        conn,
        "assets",
        [
            ("asset_name", "asset_name TEXT DEFAULT ''"),
            ("asset_type", "asset_type TEXT DEFAULT ''"),
            ("value", "value REAL NOT NULL DEFAULT 0"),
            ("purchase_value", "purchase_value REAL DEFAULT 0"),
            ("purchase_date", "purchase_date TEXT"),
            ("location", "location TEXT DEFAULT ''"),
            ("notes", "notes TEXT DEFAULT ''"),
            ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
            ("updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ],
    )

    _migrate_simple_table(
        conn,
        "savings_goals",
        [
            ("goal_name", "goal_name TEXT DEFAULT ''"),
            ("target_amount", "target_amount REAL NOT NULL DEFAULT 0"),
            ("current_amount", "current_amount REAL NOT NULL DEFAULT 0"),
            ("monthly_target", "monthly_target REAL DEFAULT 0"),
            ("priority", "priority TEXT DEFAULT 'Medium'"),
            ("target_date", "target_date TEXT"),
            ("notes", "notes TEXT DEFAULT ''"),
            ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
            ("updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ],
    )

    _migrate_simple_table(
        conn,
        "loans",
        [
            ("loan_name", "loan_name TEXT DEFAULT ''"),
            ("outstanding_amount", "outstanding_amount REAL NOT NULL DEFAULT 0"),
            ("due_date", "due_date TEXT"),
            ("interest_rate", "interest_rate REAL DEFAULT 0"),
            ("monthly_payment", "monthly_payment REAL DEFAULT 0"),
            ("status", "status TEXT DEFAULT 'active'"),
            ("notes", "notes TEXT DEFAULT ''"),
            ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
            ("updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ],
    )

    _migrate_simple_table(
        conn,
        "deposits",
        [
            ("deposit_name", "deposit_name TEXT DEFAULT ''"),
            ("principal", "principal REAL NOT NULL DEFAULT 0"),
            ("interest_rate", "interest_rate REAL DEFAULT 0"),
            ("start_date", "start_date TEXT"),
            ("maturity_date", "maturity_date TEXT"),
            ("expected_value", "expected_value REAL DEFAULT 0"),
            ("institution", "institution TEXT DEFAULT ''"),
            ("notes", "notes TEXT DEFAULT ''"),
            ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
            ("updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ],
    )

    _migrate_simple_table(
        conn,
        "government_investments",
        [
            ("investment_name", "investment_name TEXT DEFAULT ''"),
            ("instrument_type", "instrument_type TEXT DEFAULT ''"),
            ("amount", "amount REAL NOT NULL DEFAULT 0"),
            ("start_date", "start_date TEXT"),
            ("maturity_date", "maturity_date TEXT"),
            ("expected_return", "expected_return REAL DEFAULT 0"),
            ("notes", "notes TEXT DEFAULT ''"),
            ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
            ("updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ],
    )

    _migrate_simple_table(
        conn,
        "notifications",
        [
            ("title", "title TEXT NOT NULL DEFAULT ''"),
            ("message", "message TEXT NOT NULL DEFAULT ''"),
            ("is_read", "is_read INTEGER NOT NULL DEFAULT 0"),
            ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ],
    )

    _migrate_simple_table(
        conn,
        "chat_history",
        [
            ("role", "role TEXT NOT NULL DEFAULT 'user'"),
            ("message", "message TEXT NOT NULL DEFAULT ''"),
            ("context", "context TEXT DEFAULT ''"),
            ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ],
    )

    _migrate_simple_table(
        conn,
        "subscriptions",
        [
            ("plan_type", "plan_type TEXT NOT NULL DEFAULT 'trial'"),
            ("status", "status TEXT NOT NULL DEFAULT 'active'"),
            ("amount", "amount REAL NOT NULL DEFAULT 0"),
            ("start_date", "start_date TEXT NOT NULL DEFAULT ''"),
            ("end_date", "end_date TEXT NOT NULL DEFAULT ''"),
            ("billing_cycle", "billing_cycle TEXT NOT NULL DEFAULT 'trial'"),
            ("auto_renew", "auto_renew INTEGER NOT NULL DEFAULT 0"),
            ("created_at", "created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
            ("updated_at", "updated_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ],
    )


# =========================================================
# PUBLIC INIT
# =========================================================
def init_database() -> None:
    conn = get_connection()
    try:
        _create_core_tables(conn)
        _run_migrations(conn)
        _create_indexes(conn)
        conn.commit()
    finally:
        conn.close()


# =========================================================
# GENERIC DATABASE HELPERS
# =========================================================
def execute_query(query: str, params: tuple = ()) -> None:
    conn = get_connection()
    try:
        conn.execute(query, params)
        conn.commit()
    finally:
        conn.close()


def _row_to_dict(row):
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    try:
        return dict(row)
    except Exception:
        return row


def fetch_all(query: str, params: tuple = ()):
    conn = get_connection()
    try:
        rows = conn.execute(query, params).fetchall()
        return [_row_to_dict(row) for row in rows]
    finally:
        conn.close()


def fetch_one(query: str, params: tuple = ()):
    conn = get_connection()
    try:
        row = conn.execute(query, params).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()