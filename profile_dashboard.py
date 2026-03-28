from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from nicegui import app, ui

import ui as savex_ui
from database import execute_query, fetch_all, fetch_one, get_connection
from utils import (
    PRIMARY_COLOR,
    SECONDARY_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
    DANGER_COLOR,
    INFO_COLOR,
    clear_current_user,
    format_date,
    hash_password,
    initials,
    safe_int,
    safe_float,
    validate_email,
    validate_password,
    verify_password,
)

COUNTRY_OPTIONS = ["Sri Lanka", "India", "Singapore", "UK", "UAE", "Australia", "Canada", "USA", "Other"]
CURRENCY_OPTIONS = ["LKR", "USD", "INR", "GBP", "EUR", "AUD", "AED", "SGD", "CAD"]
DEFAULT_DASHBOARD_OPTIONS = {
    "/dashboard/home": "Home Dashboard",
    "/dashboard/finance": "Finance Dashboard",
    "/dashboard/loan": "Loan Dashboard",
    "/dashboard/deposit": "Deposit Dashboard",
    "/dashboard/government": "Government Dashboard",
    "/dashboard/cse": "CSE Dashboard",
    "/dashboard/profile": "Profile Dashboard",
}
PLAN_DETAILS = {
    "trial": {"label": "30-Day Free Trial", "amount": 0, "days": 30, "badge": "info"},
    "monthly": {"label": "Monthly Pro", "amount": 100, "days": 30, "badge": "success"},
    "annual": {"label": "Annual Pro", "amount": 1000, "days": 365, "badge": "success"},
}


def _compact(value: Any) -> str:
    n = safe_float(value)
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(int(n)) if float(n).is_integer() else f"{n:.1f}"


def _ensure_tables() -> None:
    execute_query(
        """
        CREATE TABLE IF NOT EXISTS user_preferences (
            user_id INTEGER PRIMARY KEY,
            theme_mode TEXT DEFAULT 'light',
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
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    execute_query(
        """
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            plan_type TEXT NOT NULL DEFAULT 'trial',
            status TEXT NOT NULL DEFAULT 'active',
            amount REAL NOT NULL DEFAULT 0,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            billing_cycle TEXT NOT NULL DEFAULT 'trial',
            auto_renew INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    execute_query(
        """
        CREATE TABLE IF NOT EXISTS payment_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            plan_type TEXT NOT NULL DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            payment_method TEXT NOT NULL DEFAULT 'Card',
            card_holder TEXT DEFAULT '',
            card_last4 TEXT DEFAULT '',
            reference_no TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'success',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    required = {
        "theme_mode": "TEXT DEFAULT 'light'",
        "sidebar_collapsed": "INTEGER DEFAULT 0",
        "default_dashboard": "TEXT DEFAULT '/dashboard/home'",
        "chatbot_mode": "TEXT DEFAULT 'teaching'",
        "dashboard_density": "TEXT DEFAULT 'comfortable'",
        "country": "TEXT DEFAULT 'Sri Lanka'",
        "currency_code": "TEXT DEFAULT 'LKR'",
        "notify_loan_reminders": "INTEGER DEFAULT 1",
        "notify_savings_alerts": "INTEGER DEFAULT 1",
        "notify_budget_alerts": "INTEGER DEFAULT 1",
        "notify_financial_tips": "INTEGER DEFAULT 1",
        "notify_cse_updates": "INTEGER DEFAULT 1",
        "notify_system_updates": "INTEGER DEFAULT 1",
        "created_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
        "updated_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
    }
    with get_connection() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(user_preferences)").fetchall()}
        for name, sql_type in required.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE user_preferences ADD COLUMN {name} {sql_type}")

        sub_cols = {row[1] for row in conn.execute("PRAGMA table_info(subscriptions)").fetchall()}
        for name, sql_type in {
            "plan_type": "TEXT NOT NULL DEFAULT 'trial'",
            "status": "TEXT NOT NULL DEFAULT 'active'",
            "amount": "REAL NOT NULL DEFAULT 0",
            "start_date": "TEXT NOT NULL DEFAULT ''",
            "end_date": "TEXT NOT NULL DEFAULT ''",
            "billing_cycle": "TEXT NOT NULL DEFAULT 'trial'",
            "auto_renew": "INTEGER NOT NULL DEFAULT 0",
            "created_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
            "updated_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
        }.items():
            if name not in sub_cols:
                conn.execute(f"ALTER TABLE subscriptions ADD COLUMN {name} {sql_type}")

        pay_cols = {row[1] for row in conn.execute("PRAGMA table_info(payment_transactions)").fetchall()}
        for name, sql_type in {
            "plan_type": "TEXT NOT NULL DEFAULT ''",
            "amount": "REAL NOT NULL DEFAULT 0",
            "payment_method": "TEXT NOT NULL DEFAULT 'Card'",
            "card_holder": "TEXT DEFAULT ''",
            "card_last4": "TEXT DEFAULT ''",
            "reference_no": "TEXT NOT NULL DEFAULT ''",
            "status": "TEXT NOT NULL DEFAULT 'success'",
            "created_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
        }.items():
            if name not in pay_cols:
                conn.execute(f"ALTER TABLE payment_transactions ADD COLUMN {name} {sql_type}")
        conn.commit()


def _ensure_rows(user_id: int) -> None:
    execute_query(
        """
        INSERT OR IGNORE INTO user_preferences (
            user_id, theme_mode, sidebar_collapsed, default_dashboard, chatbot_mode,
            dashboard_density, country, currency_code,
            notify_loan_reminders, notify_savings_alerts, notify_budget_alerts,
            notify_financial_tips, notify_cse_updates, notify_system_updates
        )
        VALUES (?, 'light', 0, '/dashboard/home', 'teaching', 'comfortable', 'Sri Lanka', 'LKR', 1, 1, 1, 1, 1, 1)
        """,
        (user_id,),
    )

    latest = fetch_one("SELECT id FROM subscriptions WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,))
    if not latest:
        today = datetime.now().date()
        end_date = today + timedelta(days=30)
        execute_query(
            """
            INSERT INTO subscriptions (user_id, plan_type, status, amount, start_date, end_date, billing_cycle, auto_renew)
            VALUES (?, 'trial', 'active', 0, ?, ?, 'trial', 0)
            """,
            (user_id, today.isoformat(), end_date.isoformat()),
        )


def _sync_expired_subscription(user_id: int) -> None:
    latest = fetch_one("SELECT id, status, end_date FROM subscriptions WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,))
    if not latest:
        return
    status = str(latest.get("status", "active")).lower()
    end_date = str(latest.get("end_date", "") or "")
    if status != "active" or not end_date:
        return
    try:
        if datetime.strptime(end_date, "%Y-%m-%d").date() < datetime.now().date():
            execute_query("UPDATE subscriptions SET status = 'expired', auto_renew = 0, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (latest["id"],))
    except Exception:
        pass


def _user_row(user_id: int) -> dict[str, Any]:
    return fetch_one("SELECT id, full_name, email, password_hash, created_at FROM users WHERE id = ?", (user_id,)) or {}


def _prefs_row(user_id: int) -> dict[str, Any]:
    return fetch_one("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)) or {}


def _sub_row(user_id: int) -> dict[str, Any]:
    return fetch_one("SELECT * FROM subscriptions WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,)) or {}


def _payment_rows(user_id: int) -> list[dict]:
    return fetch_all("SELECT * FROM payment_transactions WHERE user_id = ? ORDER BY id DESC LIMIT 8", (user_id,)) or []


def _safe_count(table_name: str, user_id: int) -> int:
    try:
        row = fetch_one(f"SELECT COUNT(*) AS c FROM {table_name} WHERE user_id = ?", (user_id,))
        return safe_int((row or {}).get("c"))
    except Exception:
        return 0


def _recent_notifications(user_id: int) -> list[dict]:
    return fetch_all("SELECT title, message, created_at FROM notifications WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT 5", (user_id,)) or []


def _active_user_stats() -> dict[str, float]:
    active = fetch_all("SELECT plan_type FROM subscriptions WHERE status = 'active'") or []
    active_trial = sum(1 for r in active if str(r["plan_type"]).lower() == "trial")
    active_monthly = sum(1 for r in active if str(r["plan_type"]).lower() == "monthly")
    active_annual = sum(1 for r in active if str(r["plan_type"]).lower() == "annual")
    total_active = active_trial + active_monthly + active_annual
    return {
        "total_active": total_active,
        "active_trial": active_trial,
        "active_monthly": active_monthly,
        "active_annual": active_annual,
    }


def _subscription_payload(subscription: dict[str, Any]) -> dict[str, Any]:
    if not subscription:
        return {"label": "No plan", "status": "Inactive", "renewal": "-", "days_left": 0, "tone": "warning", "amount": 0, "plan_type": "trial"}
    days_left = 0
    try:
        days_left = max((datetime.strptime(str(subscription.get("end_date")), "%Y-%m-%d").date() - datetime.now().date()).days, 0)
    except Exception:
        pass
    plan_type = str(subscription.get("plan_type", "trial")).lower()
    tone = "success" if str(subscription.get("status", "")).lower() == "active" else "danger"
    if plan_type == "trial" and days_left <= 5 and tone == "success":
        tone = "warning"
    return {
        "label": PLAN_DETAILS.get(plan_type, PLAN_DETAILS["trial"])["label"],
        "status": str(subscription.get("status", "active")).title(),
        "renewal": str(subscription.get("end_date", "-")),
        "days_left": days_left,
        "tone": tone,
        "amount": safe_float(subscription.get("amount")),
        "plan_type": plan_type,
        "billing_cycle": str(subscription.get("billing_cycle", plan_type)).title(),
    }


def _save_profile(user_id: int, full_name: str, email: str, country: str, currency_code: str) -> tuple[bool, str]:
    full_name = " ".join((full_name or "").strip().split())
    email = (email or "").strip().lower()
    if len(full_name) < 3:
        return False, "Full name must contain at least 3 characters."
    if not validate_email(email):
        return False, "Please enter a valid email address."
    existing = fetch_one("SELECT id FROM users WHERE email = ? AND id != ?", (email, user_id))
    if existing:
        return False, "Another account already uses this email."
    execute_query("UPDATE users SET full_name = ?, email = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (full_name, email, user_id))
    execute_query("UPDATE user_preferences SET country = ?, currency_code = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (country, currency_code, user_id))
    current = app.storage.user.get("current_user", {})
    current["full_name"] = full_name
    current["email"] = email
    app.storage.user["current_user"] = current
    return True, "Profile saved successfully."


def _save_personalization(user_id: int, theme_mode: str, sidebar_mode: str, default_dashboard: str, chatbot_mode: str, density: str) -> tuple[bool, str]:
    execute_query(
        """
        UPDATE user_preferences
        SET theme_mode = ?, sidebar_collapsed = ?, default_dashboard = ?, chatbot_mode = ?, dashboard_density = ?, updated_at = CURRENT_TIMESTAMP
        WHERE user_id = ?
        """,
        (theme_mode, 1 if sidebar_mode == "collapsed" else 0, default_dashboard, chatbot_mode, density, user_id),
    )
    app.storage.user["theme_mode"] = theme_mode
    app.storage.user["sidebar_collapsed"] = (sidebar_mode == "collapsed")
    return True, "Appearance saved successfully."


def _save_notifications(user_id: int, payload: dict[str, bool]) -> tuple[bool, str]:
    execute_query(
        """
        UPDATE user_preferences
        SET notify_loan_reminders = ?, notify_savings_alerts = ?, notify_budget_alerts = ?,
            notify_financial_tips = ?, notify_cse_updates = ?, notify_system_updates = ?, updated_at = CURRENT_TIMESTAMP
        WHERE user_id = ?
        """,
        (
            1 if payload["loan"] else 0,
            1 if payload["savings"] else 0,
            1 if payload["budget"] else 0,
            1 if payload["tips"] else 0,
            1 if payload["cse"] else 0,
            1 if payload["system"] else 0,
            user_id,
        ),
    )
    return True, "Notification settings saved successfully."


def _change_password(user_id: int, current_password: str, new_password: str, confirm_password: str) -> tuple[bool, str]:
    user = _user_row(user_id)
    if not verify_password(current_password or "", user.get("password_hash", "")):
        return False, "Current password is incorrect."
    ok, msg = validate_password(new_password or "")
    if not ok:
        return False, msg
    if new_password != confirm_password:
        return False, "New password and confirmation do not match."
    execute_query("UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (hash_password(new_password), user_id))
    return True, "Password changed successfully."


def _activate_paid_plan(user_id: int, plan_type: str, payment_method: str, card_holder: str, card_number: str) -> tuple[bool, str]:
    if plan_type not in ("monthly", "annual"):
        return False, "Invalid plan type."
    plan = PLAN_DETAILS[plan_type]
    card_number = "".join(ch for ch in str(card_number or "") if ch.isdigit())
    if len(card_holder.strip()) < 3:
        return False, "Card holder name is required."
    if len(card_number) < 8:
        return False, "Enter a valid dummy card number."
    execute_query("UPDATE subscriptions SET status = 'expired', auto_renew = 0, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND status = 'active'", (user_id,))
    today = datetime.now().date()
    end_date = today + timedelta(days=plan["days"])
    execute_query(
        """
        INSERT INTO subscriptions (user_id, plan_type, status, amount, start_date, end_date, billing_cycle, auto_renew)
        VALUES (?, ?, 'active', ?, ?, ?, ?, 1)
        """,
        (user_id, plan_type, plan["amount"], today.isoformat(), end_date.isoformat(), plan_type),
    )
    ref = f"SX-{plan_type[:3].upper()}-{user_id}-{int(datetime.now().timestamp())}"
    execute_query(
        """
        INSERT INTO payment_transactions (user_id, plan_type, amount, payment_method, card_holder, card_last4, reference_no, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'success')
        """,
        (user_id, plan_type, plan["amount"], payment_method, card_holder.strip(), card_number[-4:], ref),
    )
    execute_query(
        "INSERT INTO notifications (user_id, title, message, is_read) VALUES (?, ?, ?, 0)",
        (user_id, "Subscription Activated", f"Your {PLAN_DETAILS[plan_type]['label']} has been activated successfully. Reference: {ref}"),
    )
    return True, f"{PLAN_DETAILS[plan_type]['label']} activated successfully."


def _cancel_plan(user_id: int) -> tuple[bool, str]:
    execute_query("UPDATE subscriptions SET status = 'cancelled', auto_renew = 0, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND status = 'active'", (user_id,))
    return True, "Current plan cancelled."


def _open_payment_gateway(user_id: int, plan_type: str, refresh_callback) -> None:
    plan = PLAN_DETAILS[plan_type]
    with ui.dialog() as dialog, ui.card().classes("sx-card p-5 w-[520px] max-w-full"):
        ui.label("Dummy Payment Gateway").classes("text-xl font-extrabold")
        ui.label(f"You are activating {plan['label']} for Rs. {int(plan['amount'])}.").classes("text-sm sx-muted")
        with ui.element("div").classes("sx-two-col-even"):
            method = savex_ui.themed_select({"Card": "Card", "Mobile Wallet": "Mobile Wallet", "Bank Transfer": "Bank Transfer"}, value="Card", label="Payment Method")
            card_holder = savex_ui.themed_input("Card Holder Name", placeholder="Name on card")
            card_number = savex_ui.themed_input("Dummy Card Number", placeholder="4111 1111 1111 1111")
            expiry = savex_ui.themed_input("Expiry", placeholder="12/30")
            cvv = savex_ui.themed_input("CVV", placeholder="123")
        ui.label("This is a demo gateway for project purposes. No real payment is processed.").classes("text-xs sx-muted")

        def pay_now() -> None:
            ok, msg = _activate_paid_plan(user_id, plan_type, method.value, card_holder.value, card_number.value)
            ui.notify(msg, type="positive" if ok else "negative")
            if ok:
                dialog.close()
                refresh_callback()

        with ui.row().classes("justify-end w-full gap-2"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Pay & Activate", on_click=pay_now).props("unelevated no-caps").style(f"background:linear-gradient(135deg,{PRIMARY_COLOR},{SECONDARY_COLOR});color:white;border-radius:12px;")
    dialog.open()


def render_profile_dashboard(current_user: dict) -> None:
    user_id = safe_int(current_user["id"])
    _ensure_tables()
    _ensure_rows(user_id)
    _sync_expired_subscription(user_id)
    box = ui.column().classes("w-full gap-4")

    def refresh() -> None:
        box.clear()
        user = _user_row(user_id)
        prefs = _prefs_row(user_id)
        sub = _subscription_payload(_sub_row(user_id))
        payments = _payment_rows(user_id)
        active_users = _active_user_stats()
        notifications = _recent_notifications(user_id)
        usage = {
            "income": _safe_count("income", user_id),
            "expenses": _safe_count("expenses", user_id),
            "loans": _safe_count("loans", user_id),
            "deposits": _safe_count("deposits", user_id),
            "government": _safe_count("government_investments", user_id),
            "chat": _safe_count("chat_history", user_id),
        }

        with box:
            with ui.element("div").classes("sx-kpi-grid"):
                savex_ui.stat_card("Current Plan", sub["label"], f'{sub["days_left"]} day(s) remaining', "workspace_premium", chip_text=sub["status"])
                savex_ui.stat_card("Lifetime Paid", f'Rs. {int(sum(safe_float(p.get("amount")) for p in payments)):,}', "Your total subscription contribution", "payments")
                savex_ui.stat_card("Active Users", _compact(active_users["total_active"]), "All active users in system", "groups")
                savex_ui.stat_card("Trial / Paid", f'{active_users["active_trial"]} / {active_users["active_monthly"] + active_users["active_annual"]}', "Active trial users vs active paid users", "insights")

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Account overview", "Profile identity, subscription status, and user progress."):
                    with ui.row().classes("items-center gap-4"):
                        with ui.element("div").style(
                            f"width:68px;height:68px;border-radius:20px;background:linear-gradient(135deg,{PRIMARY_COLOR},{SECONDARY_COLOR});display:flex;align-items:center;justify-content:center;color:white;font-weight:900;font-size:1.35rem;"
                        ):
                            ui.label(initials(user.get("full_name", "User")))
                        with ui.column().classes("gap-1"):
                            ui.label(user.get("full_name", "User")).classes("text-2xl font-extrabold")
                            ui.label(user.get("email", "-")).classes("text-sm sx-muted")
                            ui.label(f"Joined: {format_date(user.get('created_at', '-'))}").classes("text-xs sx-muted")
                    ui.separator()
                    savex_ui.metric_row("Plan", sub["label"], strong=True)
                    savex_ui.metric_row("Status", sub["status"])
                    savex_ui.metric_row("Renewal / expiry", sub["renewal"])
                    savex_ui.metric_row("Dashboard default", DEFAULT_DASHBOARD_OPTIONS.get(prefs.get("default_dashboard", "/dashboard/home"), "Home Dashboard"))
                    savex_ui.metric_row("Chatbot mode", str(prefs.get("chatbot_mode", "teaching")).title())

                with savex_ui.section_container("Platform activity", "Only the key system-wide user view is shown here."):
                    savex_ui.metric_row("Active users", _compact(active_users["total_active"]), strong=True)
                    savex_ui.metric_row("Active trial users", _compact(active_users["active_trial"]))
                    savex_ui.metric_row("Active monthly users", _compact(active_users["active_monthly"]))
                    savex_ui.metric_row("Active annual users", _compact(active_users["active_annual"]))
                    ui.label("This view avoids showing full platform revenue details to normal users and keeps the focus on visible active-user growth.").classes("text-xs sx-muted")

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Profile information", "Basic account and region settings."):
                    full_name = savex_ui.themed_input("Full Name", value=user.get("full_name", ""))
                    email = savex_ui.themed_input("Email Address", value=user.get("email", "")).props("type=email")
                    with ui.element("div").classes("sx-two-col-even"):
                        country = savex_ui.themed_select(COUNTRY_OPTIONS, value=prefs.get("country", "Sri Lanka"), label="Country")
                        currency_code = savex_ui.themed_select(CURRENCY_OPTIONS, value=prefs.get("currency_code", "LKR"), label="Currency")
                    savex_ui.quick_action_button("Save Profile", "save", lambda: _submit(_save_profile(user_id, full_name.value, email.value, country.value, currency_code.value)))

                with savex_ui.section_container("Appearance & personalization", "Theme, sidebar, default dashboard, and assistant mode."):
                    theme_mode = savex_ui.themed_select({"light": "Light mode", "dark": "Dark mode"}, value=prefs.get("theme_mode", "light"), label="Theme mode")
                    sidebar_mode = savex_ui.themed_select({"expanded": "Expanded", "collapsed": "Collapsed"}, value="collapsed" if safe_int(prefs.get("sidebar_collapsed", 0)) else "expanded", label="Sidebar behavior")
                    default_dashboard = savex_ui.themed_select(DEFAULT_DASHBOARD_OPTIONS, value=prefs.get("default_dashboard", "/dashboard/home"), label="Default dashboard")
                    chatbot_mode = savex_ui.themed_select({"simple": "Simple", "detailed": "Detailed", "teaching": "Teaching"}, value=prefs.get("chatbot_mode", "teaching"), label="Chatbot mode")
                    density = savex_ui.themed_select({"comfortable": "Comfortable", "compact": "Compact"}, value=prefs.get("dashboard_density", "comfortable"), label="Dashboard density")
                    savex_ui.quick_action_button("Save Appearance", "palette", lambda: _submit(_save_personalization(user_id, theme_mode.value, sidebar_mode.value, default_dashboard.value, chatbot_mode.value, density.value)))

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Subscription & billing", "Every new user gets 30 days free. After that, pay Rs.100 monthly or Rs.1000 yearly."):
                    savex_ui.metric_row("Current plan", sub["label"], strong=True)
                    savex_ui.metric_row("Billing cycle", sub["billing_cycle"])
                    savex_ui.metric_row("Amount", f'Rs. {int(sub["amount"]):,}')
                    savex_ui.metric_row("Days remaining", str(sub["days_left"]))
                    with ui.element("div").classes("sx-two-col-even"):
                        with ui.column().classes("sx-card-soft p-4 gap-2"):
                            ui.label("Monthly Pro").classes("text-base font-bold")
                            ui.label("Rs. 100 / month").classes("text-lg font-extrabold")
                            ui.label("Simple monthly subscription after trial.").classes("text-sm sx-muted")
                            savex_ui.quick_action_button("Activate Monthly", "calendar_view_month", lambda: _open_payment_gateway(user_id, "monthly", refresh))
                        with ui.column().classes("sx-card-soft p-4 gap-2"):
                            savex_ui.info_pill("Best Value", "success")
                            ui.label("Annual Pro").classes("text-base font-bold")
                            ui.label("Rs. 1000 / year").classes("text-lg font-extrabold")
                            ui.label("Discounted compared with paying monthly for 12 months.").classes("text-sm sx-muted")
                            savex_ui.quick_action_button("Activate Annual", "workspace_premium", lambda: _open_payment_gateway(user_id, "annual", refresh))
                    if sub["plan_type"] in ("monthly", "annual") and sub["status"].lower() == "active":
                        ui.button("Cancel Current Plan", on_click=lambda: _submit(_cancel_plan(user_id))).props("outline no-caps").style(f"color:{DANGER_COLOR};")

                with savex_ui.section_container("Payment history", "Dummy gateway payment records."):
                    if payments:
                        for row in payments:
                            with ui.column().classes("sx-card-soft p-3 gap-1"):
                                ui.label(f'{PLAN_DETAILS.get(str(row.get("plan_type")).lower(), PLAN_DETAILS["trial"])["label"]} · Rs. {int(safe_float(row.get("amount"))):,}').classes("text-sm font-bold")
                                ui.label(f'Method: {row.get("payment_method", "-")} · Ref: {row.get("reference_no", "-")}').classes("text-xs sx-muted")
                                ui.label(f'Card ending: {row.get("card_last4", "-")} · {format_date(row.get("created_at", ""))}').classes("text-[11px] sx-muted")
                    else:
                        savex_ui.empty_state("No payments yet", "Dummy payment gateway transactions will appear here.", "credit_card")

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Notifications", "Choose the alerts you want to keep."):
                    notify_loan = ui.switch("Loan reminders", value=bool(safe_int(prefs.get("notify_loan_reminders", 1)))).classes("sx-switch")
                    notify_savings = ui.switch("Savings alerts", value=bool(safe_int(prefs.get("notify_savings_alerts", 1)))).classes("sx-switch")
                    notify_budget = ui.switch("Budget warnings", value=bool(safe_int(prefs.get("notify_budget_alerts", 1)))).classes("sx-switch")
                    notify_tips = ui.switch("Financial tips", value=bool(safe_int(prefs.get("notify_financial_tips", 1)))).classes("sx-switch")
                    notify_cse = ui.switch("CSE updates", value=bool(safe_int(prefs.get("notify_cse_updates", 1)))).classes("sx-switch")
                    notify_system = ui.switch("System updates", value=bool(safe_int(prefs.get("notify_system_updates", 1)))).classes("sx-switch")
                    savex_ui.quick_action_button(
                        "Save Notifications",
                        "notifications_active",
                        lambda: _submit(_save_notifications(user_id, {
                            "loan": bool(notify_loan.value),
                            "savings": bool(notify_savings.value),
                            "budget": bool(notify_budget.value),
                            "tips": bool(notify_tips.value),
                            "cse": bool(notify_cse.value),
                            "system": bool(notify_system.value),
                        })),
                    )

                with savex_ui.section_container("Security & usage", "Password change and account usage summary."):
                    savex_ui.metric_row("Income records", _compact(usage["income"]))
                    savex_ui.metric_row("Expense records", _compact(usage["expenses"]))
                    savex_ui.metric_row("Loan records", _compact(usage["loans"]))
                    savex_ui.metric_row("Deposit records", _compact(usage["deposits"]))
                    savex_ui.metric_row("Government investments", _compact(usage["government"]))
                    savex_ui.metric_row("Assistant interactions", _compact(usage["chat"]))
                    ui.separator()
                    current_password = savex_ui.themed_input("Current Password", password=True, password_toggle_button=True)
                    new_password = savex_ui.themed_input("New Password", password=True, password_toggle_button=True)
                    confirm_password = savex_ui.themed_input("Confirm New Password", password=True, password_toggle_button=True)
                    savex_ui.quick_action_button("Change Password", "lock", lambda: _submit(_change_password(user_id, current_password.value, new_password.value, confirm_password.value)))

            with savex_ui.section_container("Recent notifications", "Latest account and system messages."):
                if notifications:
                    for item in notifications:
                        with ui.column().classes("sx-card-soft p-3 gap-1"):
                            ui.label(item.get("title", "-")).classes("text-sm font-bold")
                            ui.label(item.get("message", "")).classes("text-xs sx-muted")
                            ui.label(format_date(item.get("created_at", ""))).classes("text-[11px] sx-muted")
                else:
                    savex_ui.empty_state("No notifications", "You do not have recent notifications yet.", "notifications_off")

            with ui.row().classes("justify-end w-full gap-2"):
                ui.button("Logout", on_click=_logout).props("outline no-caps")
                ui.button("Delete Account", on_click=lambda: _delete_account(user_id)).props("outline no-caps").style(f"color:{DANGER_COLOR};")

    def _submit(result: tuple[bool, str]) -> None:
        ok, msg = result
        ui.notify(msg, type="positive" if ok else "negative")
        if ok:
            refresh()

    refresh()


def _logout() -> None:
    clear_current_user()
    ui.notify("Logged out successfully.", type="positive")
    ui.navigate.to("/login")


def _delete_account(user_id: int) -> None:
    for table in [
        "payment_transactions",
        "notifications",
        "chat_history",
        "budgets",
        "income",
        "expenses",
        "loans",
        "deposits",
        "government_investments",
        "subscriptions",
        "user_preferences",
    ]:
        try:
            execute_query(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
        except Exception:
            pass
    execute_query("DELETE FROM users WHERE id = ?", (user_id,))
    clear_current_user()
    ui.notify("Account deleted.", type="warning")
    ui.navigate.to("/register")
