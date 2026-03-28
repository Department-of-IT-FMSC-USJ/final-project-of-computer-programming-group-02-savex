
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any, Optional

from nicegui import app, ui

from database import execute_query, fetch_all, fetch_one

APP_NAME = "SaveX"
APP_TAGLINE = "Personal Financial Management System"

PRIMARY_COLOR = "#6D5DF6"
SECONDARY_COLOR = "#00C2FF"
ACCENT_COLOR = "#FF4D8D"

DARK_BG = "#091120"
SURFACE_BG = "#101A2E"
CARD_BG = "rgba(16, 26, 46, 0.88)"
CARD_BG_LIGHT = "rgba(21, 33, 58, 0.92)"

BORDER_COLOR = "rgba(120, 144, 196, 0.18)"
TEXT_PRIMARY = "#000308"
TEXT_SECONDARY = "#1E06F3"
TEXT_SOFT = "#F40909"

SUCCESS_COLOR = "#22C55E"
WARNING_COLOR = "#F59E0B"
DANGER_COLOR = "#EF4444"
INFO_COLOR = "#38BDF8"

CURRENCY_SYMBOL = "LKR"


def hash_password(password: str) -> str:
    return hashlib.sha256((password or "").encode("utf-8")).hexdigest()


def verify_password(password: str, password_hash: str) -> bool:
    return hash_password(password) == (password_hash or "")


def validate_email(email: str) -> bool:
    email = (email or "").strip()
    pattern = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"
    return re.match(pattern, email) is not None


def validate_full_name(full_name: str) -> tuple[bool, str]:
    value = " ".join((full_name or "").strip().split())
    if len(value) < 3:
        return False, "Full name must have at least 3 characters."
    if len(value.split()) < 2:
        return False, "Please enter your first and last name."
    if not re.match(r"^[A-Za-z .'-]+$", value):
        return False, "Full name can only include letters, spaces, apostrophes, dots, and hyphens."
    return True, ""


def validate_phone(phone: str) -> tuple[bool, str]:
    raw = re.sub(r"\s+", "", phone or "")
    if not raw:
        return False, "Phone number is required."
    if not re.match(r"^[+]?\d{9,15}$", raw):
        return False, "Please enter a valid phone number."
    return True, ""


def validate_birth_date(birth_date: str) -> tuple[bool, str]:
    value = (birth_date or "").strip()
    if not value:
        return False, "Birth date is required."
    try:
        dt = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return False, "Birth date must be in YYYY-MM-DD format."

    today = datetime.now().date()
    age = today.year - dt.year - ((today.month, today.day) < (dt.month, dt.day))
    if dt > today:
        return False, "Birth date cannot be in the future."
    if age < 16:
        return False, "User must be at least 16 years old."
    if age > 100:
        return False, "Please enter a realistic birth date."
    return True, ""


def validate_current_status(current_status: str) -> tuple[bool, str]:
    allowed = {
        "Student", "School Student", "Undergraduate", "Postgraduate", "Employed",
        "Self-Employed", "Business Owner", "Freelancer", "Unemployed", "Other",
    }
    value = (current_status or "").strip()
    if not value:
        return False, "Current status is required."
    if value not in allowed:
        return False, "Please choose a valid current status."
    return True, ""


def validate_password(password: str) -> tuple[bool, str]:
    password = password or ""
    if len(password) < 8:
        return False, "Password must contain at least 8 characters."
    return True, ""


def password_strength_label(password: str) -> str:
    password = password or ""
    if len(password) < 8:
        return "Too Short"
    score = 1
    if any(ch.isalpha() for ch in password) and any(ch.isdigit() for ch in password):
        score += 1
    if any(ch.islower() for ch in password) and any(ch.isupper() for ch in password):
        score += 1
    if any(ch in "!@#$%^&*()-_=+[]{};:,.?/\|" for ch in password):
        score += 1
    if score <= 1:
        return "Weak"
    if score == 2:
        return "Medium"
    return "Strong"


def validate_required(value: Any, field_name: str) -> tuple[bool, str]:
    if value is None or str(value).strip() == "":
        return False, f"{field_name} is required."
    return True, ""


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value if value not in (None, "") else default)
    except (TypeError, ValueError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value if value not in (None, "") else default)
    except (TypeError, ValueError):
        return default


def format_currency(value: float | int | None, symbol: str = CURRENCY_SYMBOL) -> str:
    value = safe_float(value)
    return f"{symbol} {value:,.2f}"


def format_percent(value: float | int | None) -> str:
    value = safe_float(value)
    return f"{value:.2f}%"


def format_date(value: Optional[str]) -> str:
    if not value:
        return "-"
    text = str(value).strip()
    patterns = ["%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"]
    for fmt in patterns:
        try:
            return datetime.strptime(text, fmt).strftime("%d %b %Y")
        except ValueError:
            continue
    return text


def format_datetime_now() -> str:
    return datetime.now().strftime("%d %b %Y • %I:%M %p")


def first_name(full_name: str) -> str:
    name = (full_name or "").strip()
    return name.split()[0] if name else "User"


def initials(name: str) -> str:
    words = [w.strip() for w in (name or "").split() if w.strip()]
    if not words:
        return "U"
    if len(words) == 1:
        return words[0][:1].upper()
    return f"{words[0][:1]}{words[1][:1]}".upper()


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def notify_success(message: str) -> None:
    ui.notify(message, type="positive", position="top-right", timeout=2500)


def notify_error(message: str) -> None:
    ui.notify(message, type="negative", position="top-right", timeout=3000)


def notify_warning(message: str) -> None:
    ui.notify(message, type="warning", position="top-right", timeout=2800)


def notify_info(message: str) -> None:
    ui.notify(message, type="info", position="top-right", timeout=2200)


def set_current_user(user: dict) -> None:
    app.storage.user["current_user"] = {
        "id": safe_int(user.get("id")),
        "full_name": (user.get("full_name") or "").strip(),
        "email": (user.get("email") or "").strip().lower(),
        "created_at": user.get("created_at", ""),
    }


def get_current_user() -> Optional[dict]:
    user = app.storage.user.get("current_user")
    if not user:
        return None
    return {
        "id": safe_int(user.get("id")),
        "full_name": user.get("full_name", ""),
        "email": user.get("email", ""),
        "created_at": user.get("created_at", ""),
    }


def clear_current_user() -> None:
    app.storage.user.pop("current_user", None)


def require_user() -> Optional[dict]:
    user = get_current_user()
    if not user:
        ui.navigate.to("/login")
        return None
    return user


def get_user_by_email(email: str):
    email = (email or "").strip().lower()
    if not email:
        return None
    return fetch_one(
        "SELECT id, full_name, email, password_hash, created_at FROM users WHERE email = ?",
        (email,),
    )


def get_user_by_id(user_id: int):
    return fetch_one(
        "SELECT id, full_name, email, created_at, updated_at FROM users WHERE id = ?",
        (safe_int(user_id),),
    )


def get_user_preferences(user_id: int):
    return fetch_one("SELECT * FROM user_preferences WHERE user_id = ?", (safe_int(user_id),))


def ensure_user_preferences(user_id: int) -> None:
    execute_query(
        """
        INSERT OR IGNORE INTO user_preferences (
            user_id, theme_mode, sidebar_collapsed, default_dashboard,
            chatbot_mode, dashboard_density, country, currency_code
        )
        VALUES (?, 'light', 0, '/dashboard/home', 'teaching', 'comfortable', 'Sri Lanka', 'LKR')
        """,
        (safe_int(user_id),),
    )


def get_default_dashboard_route(user_id: int) -> str:
    ensure_user_preferences(user_id)
    row = fetch_one("SELECT default_dashboard FROM user_preferences WHERE user_id = ?", (safe_int(user_id),))
    route = (row or {}).get("default_dashboard", "/dashboard/home")
    allowed = {
        "/dashboard/home",
        "/dashboard/finance",
        "/dashboard/loan",
        "/dashboard/deposit",
        "/dashboard/government",
        "/dashboard/cse",
        "/dashboard/profile",
    }
    return route if route in allowed else "/dashboard/home"


def create_user(
    full_name: str,
    email: str,
    password: str,
    phone_number: str = "",
    birth_date: str = "",
    gender: str = "",
    current_status: str = "",
) -> tuple[bool, str]:
    full_name = (full_name or "").strip()
    email = (email or "").strip().lower()
    password = password or ""
    phone_number = (phone_number or "").strip()
    birth_date = (birth_date or "").strip()
    gender = (gender or "").strip()
    current_status = (current_status or "").strip()

    ok, msg = validate_full_name(full_name)
    if not ok:
        return False, msg
    if not validate_email(email):
        return False, "Please enter a valid email address."
    ok, msg = validate_password(password)
    if not ok:
        return False, msg
    if phone_number:
        ok, msg = validate_phone(phone_number)
        if not ok:
            return False, msg
    if birth_date:
        ok, msg = validate_birth_date(birth_date)
        if not ok:
            return False, msg
    if current_status:
        ok, msg = validate_current_status(current_status)
        if not ok:
            return False, msg

    existing = get_user_by_email(email)
    if existing:
        return False, "An account already exists with this email."

    try:
        execute_query(
            """
            INSERT INTO users (full_name, email, password_hash, phone_number, birth_date, gender, current_status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (full_name, email, hash_password(password), phone_number, birth_date, gender, current_status),
        )
        created = get_user_by_email(email)
        if not created:
            return False, "Failed to create user account."

        ensure_user_preferences(created["id"])
        execute_query(
            """
            INSERT OR IGNORE INTO subscriptions (
                user_id, plan_type, status, amount, start_date, end_date, billing_cycle, auto_renew
            ) VALUES (?, 'trial', 'active', 0, DATE('now'), DATE('now', '+30 day'), 'trial', 0)
            """,
            (created["id"],),
        )
        ensure_welcome_notification(created["id"])
        return True, "Registration successful."
    except Exception as e:
        print(f"create_user error: {e}")
        return False, "Registration failed due to a system error. Please try again."


def authenticate_user(email: str, password: str) -> tuple[bool, Optional[dict], str]:
    email = (email or "").strip().lower()
    password = password or ""
    if not validate_email(email):
        return False, None, "Please enter a valid email address."
    if not password:
        return False, None, "Please enter your password."

    user = get_user_by_email(email)
    if not user:
        return False, None, "No account found for this email."
    if not verify_password(password, user["password_hash"]):
        return False, None, "Incorrect password."

    safe_user = {
        "id": user["id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "created_at": user["created_at"],
    }
    ensure_user_preferences(user["id"])
    ensure_welcome_notification(user["id"])
    return True, safe_user, "Login successful."


def ensure_welcome_notification(user_id: int) -> None:
    row = fetch_one("SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND title = 'Welcome to SaveX'", (safe_int(user_id),))
    if safe_int((row or {}).get("c")) == 0:
        execute_query(
            "INSERT INTO notifications (user_id, title, message, is_read) VALUES (?, ?, ?, 0)",
            (safe_int(user_id), "Welcome to SaveX", "Your account is ready. Start from the dashboard or profile page."),
        )


def get_recent_notifications(user_id: int, limit: int = 5) -> list[dict]:
    rows = fetch_all(
        """
        SELECT id, title, message, created_at, is_read
        FROM notifications
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (safe_int(user_id), safe_int(limit, 5)),
    )
    return rows or []


def _single_total(query: str, user_id: int) -> float:
    row = fetch_one(query, (safe_int(user_id),))
    if not row:
        return 0.0
    return safe_float(row["total"])


def get_total_income(user_id: int) -> float:
    return _single_total("SELECT COALESCE(SUM(amount), 0) AS total FROM income WHERE user_id = ?", user_id)


def _sum_first_existing_column(table_name: str, user_id: int, columns: list[str]) -> float:
    for column in columns:
        try:
            return _single_total(f"SELECT COALESCE(SUM({column}), 0) AS total FROM {table_name} WHERE user_id = ?", user_id)
        except Exception:
            continue
    return 0.0


def _table_exists(table_name: str) -> bool:
    try:
        row = fetch_one("SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (table_name,))
        return bool(row)
    except Exception:
        return False


def _month_key(value: Optional[datetime] = None) -> str:
    return (value or datetime.now()).strftime("%Y-%m")


def get_month_income(user_id: int, month_key: Optional[str] = None) -> float:
    month_key = month_key or _month_key()
    row = fetch_one(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM income WHERE user_id = ? AND substr(COALESCE(received_date, ''), 1, 7) = ?",
        (safe_int(user_id), month_key),
    )
    return safe_float((row or {}).get("total"))


def get_month_expenses(user_id: int, month_key: Optional[str] = None) -> float:
    month_key = month_key or _month_key()
    row = fetch_one(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE user_id = ? AND substr(COALESCE(expense_date, ''), 1, 7) = ?",
        (safe_int(user_id), month_key),
    )
    return safe_float((row or {}).get("total"))


def get_monthly_savings_commitment(user_id: int) -> float:
    if not _table_exists("savings_goals"):
        return 0.0
    row = fetch_one(
        "SELECT COALESCE(SUM(COALESCE(monthly_target, 0)), 0) AS total FROM savings_goals WHERE user_id = ?",
        (safe_int(user_id),),
    )
    return safe_float((row or {}).get("total"))


def get_monthly_loan_commitment(user_id: int) -> float:
    if not _table_exists("loans"):
        return 0.0
    return _sum_first_existing_column("loans", user_id, ["monthly_payment", "emi_amount"])


def get_upcoming_necessary_payments_total(user_id: int, month_key: Optional[str] = None) -> float:
    month_key = month_key or _month_key()
    if not _table_exists("necessary_payments"):
        return 0.0
    queries = [
        "SELECT COALESCE(SUM(amount), 0) AS total FROM necessary_payments WHERE user_id = ? AND status != 'completed' AND substr(COALESCE(next_due_date, ''), 1, 7) = ?",
        "SELECT COALESCE(SUM(amount), 0) AS total FROM necessary_payments WHERE user_id = ? AND substr(COALESCE(next_due_date, ''), 1, 7) = ?",
        "SELECT COALESCE(SUM(amount), 0) AS total FROM necessary_payments WHERE user_id = ? AND substr(COALESCE(payment_date, ''), 1, 7) = ?",
        "SELECT COALESCE(SUM(amount), 0) AS total FROM necessary_payments WHERE user_id = ? AND substr(COALESCE(start_date, ''), 1, 7) = ?",
    ]
    for query in queries:
        try:
            row = fetch_one(query, (safe_int(user_id), month_key))
            if row is not None:
                return safe_float((row or {}).get("total"))
        except Exception:
            continue
    return 0.0


def has_meaningful_financial_data(user_id: int) -> bool:
    checks = [
        get_total_income(user_id),
        get_total_expenses(user_id),
        get_total_assets(user_id),
        get_total_savings(user_id),
        get_total_loans(user_id),
        get_total_deposits(user_id),
        get_total_government_investments(user_id),
        get_monthly_savings_commitment(user_id),
        get_upcoming_necessary_payments_total(user_id),
    ]
    return any(abs(safe_float(value)) > 0 for value in checks)


def get_total_expenses(user_id: int) -> float:
    return _single_total("SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE user_id = ?", user_id)


def get_total_assets(user_id: int) -> float:
    return _single_total("SELECT COALESCE(SUM(value), 0) AS total FROM assets WHERE user_id = ?", user_id)


def get_total_savings(user_id: int) -> float:
    return _single_total("SELECT COALESCE(SUM(current_amount), 0) AS total FROM savings_goals WHERE user_id = ?", user_id)


def get_total_loans(user_id: int) -> float:
    return _single_total("SELECT COALESCE(SUM(outstanding_amount), 0) AS total FROM loans WHERE user_id = ?", user_id)


def get_total_deposits(user_id: int) -> float:
    return _single_total("SELECT COALESCE(SUM(principal), 0) AS total FROM deposits WHERE user_id = ?", user_id)


def get_total_government_investments(user_id: int) -> float:
    return _sum_first_existing_column("government_investments", user_id, ["principal_amount", "amount"])


def calculate_net_worth(user_id: int) -> float:
    return (
        get_total_assets(user_id)
        + get_total_savings(user_id)
        + get_total_deposits(user_id)
        + get_total_government_investments(user_id)
        - get_total_loans(user_id)
    )


def calculate_monthly_cashflow(user_id: int) -> float:
    return get_month_income(user_id) - get_month_expenses(user_id)


def calculate_available_monthly_cashflow(user_id: int) -> float:
    gross_cashflow = calculate_monthly_cashflow(user_id)
    upcoming_payments = get_upcoming_necessary_payments_total(user_id)
    savings_commitment = get_monthly_savings_commitment(user_id)
    return gross_cashflow - upcoming_payments - savings_commitment


def calculate_investable_monthly_amount(user_id: int) -> float:
    return max(calculate_available_monthly_cashflow(user_id), 0.0)


def calculate_borrowing_power_monthly(user_id: int) -> float:
    return max(calculate_available_monthly_cashflow(user_id) * 0.50, 0.0)


def calculate_savings_ratio(user_id: int) -> float:
    income = get_month_income(user_id)
    if income <= 0:
        return 0.0
    available = calculate_available_monthly_cashflow(user_id)
    return max(0.0, (available / income) * 100.0)


def calculate_debt_ratio(user_id: int) -> float:
    assets = (
        get_total_assets(user_id)
        + get_total_savings(user_id)
        + get_total_deposits(user_id)
        + get_total_government_investments(user_id)
    )
    if assets <= 0:
        return 0.0
    return max(0.0, (get_total_loans(user_id) / assets) * 100.0)


def calculate_financial_health(user_id: int) -> int:
    if not has_meaningful_financial_data(user_id):
        return 0

    score = 0
    monthly_income = get_month_income(user_id)
    available_cashflow = calculate_available_monthly_cashflow(user_id)
    savings_ratio = calculate_savings_ratio(user_id)
    debt_ratio = calculate_debt_ratio(user_id)

    if monthly_income > 0:
        score += 20

    if available_cashflow > 0:
        score += 35
    elif available_cashflow == 0 and monthly_income > 0:
        score += 10

    if savings_ratio >= 20:
        score += 25
    elif savings_ratio >= 10:
        score += 15
    elif savings_ratio > 0:
        score += 5

    if get_total_loans(user_id) <= 0:
        score += 20
    elif debt_ratio <= 20:
        score += 20
    elif debt_ratio <= 35:
        score += 15
    elif debt_ratio <= 50:
        score += 10

    return max(0, min(100, score))


def health_badge_color(score: int | float) -> str:
    score = safe_int(score)
    if score >= 75:
        return SUCCESS_COLOR
    if score >= 50:
        return WARNING_COLOR
    return DANGER_COLOR


def risk_level(user_id: int) -> str:
    debt = calculate_debt_ratio(user_id)
    if debt >= 60:
        return "High"
    if debt >= 30:
        return "Medium"
    return "Low"


def get_financial_teaching_tip(user_id: int) -> str:
    if not has_meaningful_financial_data(user_id):
        return "Start by adding income, expenses, assets, or savings records. SaveX will calculate your score after you enter real data."
    if calculate_available_monthly_cashflow(user_id) < 0:
        return "Your upcoming commitments are higher than your monthly cash flow. Reduce non-essential costs or lower savings commitments first."
    if calculate_savings_ratio(user_id) < 20:
        return "Try to keep a healthy monthly buffer after expenses, payments, and savings commitments."
    return "Your money flow looks stable. Keep tracking and improve gradually."


def get_next_best_action(user_id: int) -> str:
    if get_month_income(user_id) == 0:
        return "Add your first income record."
    if get_month_expenses(user_id) == 0:
        return "Add your expense records to see a clearer financial picture."
    if get_upcoming_necessary_payments_total(user_id) == 0:
        return "Add your necessary monthly payments to improve cash-flow planning."
    if get_monthly_savings_commitment(user_id) == 0:
        return "Create a savings goal to start planning ahead."
    return "Open Profile and set your default dashboard and preferences."
