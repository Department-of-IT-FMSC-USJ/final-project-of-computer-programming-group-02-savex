from __future__ import annotations

from datetime import date
from typing import Any

from nicegui import ui

import ui as savex_ui
from database import execute_query, fetch_all, get_connection
from utils import (
    ACCENT_COLOR,
    SUCCESS_COLOR,
    DANGER_COLOR,
    calculate_net_worth,
    calculate_monthly_cashflow,
    calculate_financial_health,
    calculate_savings_ratio,
    first_name,
    format_currency,
    format_percent,
    get_total_assets,
    get_total_deposits,
    get_total_expenses,
    get_total_government_investments,
    get_total_income,
    get_total_loans,
    get_total_savings,
    health_badge_color,
    risk_level,
    safe_float,
    safe_int,
    notify_error,
    notify_success,
    get_financial_teaching_tip,
    get_next_best_action,
)

REMINDER_TYPES = ["Bill Payment", "Loan Payment", "Savings Goal", "Deposit Maturity", "Government Investment", "General"]
PRIORITIES = ["High", "Medium", "Low"]


def _ensure_home_tables() -> None:
    execute_query(
        '''
        CREATE TABLE IF NOT EXISTS financial_reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            reminder_type TEXT NOT NULL DEFAULT 'General',
            due_date TEXT DEFAULT '',
            amount REAL NOT NULL DEFAULT 0,
            priority TEXT NOT NULL DEFAULT 'Medium',
            status TEXT NOT NULL DEFAULT 'pending',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        '''
    )
    with get_connection() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(financial_reminders)").fetchall()}
        for name, sql_type in {
            "title": "TEXT NOT NULL DEFAULT ''",
            "reminder_type": "TEXT NOT NULL DEFAULT 'General'",
            "due_date": "TEXT DEFAULT ''",
            "amount": "REAL NOT NULL DEFAULT 0",
            "priority": "TEXT NOT NULL DEFAULT 'Medium'",
            "status": "TEXT NOT NULL DEFAULT 'pending'",
            "notes": "TEXT DEFAULT ''",
            "created_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
            "updated_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
        }.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE financial_reminders ADD COLUMN {name} {sql_type}")
        conn.commit()



def _financial_profile(user_id: int) -> dict[str, float]:
    total_income = get_total_income(user_id)
    total_expenses = get_total_expenses(user_id)
    total_savings = get_total_savings(user_id)
    total_loans = get_total_loans(user_id)
    total_deposits = get_total_deposits(user_id)
    total_gov = get_total_government_investments(user_id)
    cashflow = calculate_monthly_cashflow(user_id)
    investable = max(cashflow * 0.60, 0.0)
    reserve = total_savings + total_deposits + total_gov
    expense_base = total_expenses if total_expenses > 0 else 1.0
    emergency_months = reserve / expense_base
    return {
        "income": total_income,
        "expenses": total_expenses,
        "savings": total_savings,
        "loans": total_loans,
        "deposits": total_deposits,
        "government": total_gov,
        "cashflow": cashflow,
        "investable": investable,
        "reserve": reserve,
        "emergency_months": emergency_months,
    }



def _reminder_rows(user_id: int) -> list[dict]:
    return fetch_all(
        '''
        SELECT id, title, reminder_type, due_date, amount, priority, status, notes
        FROM financial_reminders
        WHERE user_id = ?
        ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END,
                 CASE priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END,
                 due_date ASC, id DESC
        LIMIT 12
        ''',
        (safe_int(user_id),),
    ) or []



def _save_reminder(user_id: int, title: str, reminder_type: str, due_date: str, amount: Any, priority: str, notes: str) -> tuple[bool, str]:
    if not str(title or "").strip():
        return False, "Reminder title is required."
    execute_query(
        '''
        INSERT INTO financial_reminders (user_id, title, reminder_type, due_date, amount, priority, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        ''',
        (safe_int(user_id), str(title).strip(), str(reminder_type or "General"), str(due_date or ""), safe_float(amount), str(priority or "Medium"), str(notes or "")),
    )
    return True, "Personal reminder saved successfully."



def _mark_reminder_done(row_id: int) -> None:
    execute_query("UPDATE financial_reminders SET status = 'done', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (safe_int(row_id),))



def _delete_reminder(row_id: int) -> None:
    execute_query("DELETE FROM financial_reminders WHERE id = ?", (safe_int(row_id),))



def _quick_insights(profile: dict[str, float]) -> list[str]:
    lines: list[str] = []
    if profile["cashflow"] < 0:
        lines.append("Your current cash flow is negative. Reduce avoidable spending before taking new borrowing or investment commitments.")
    else:
        lines.append(f"Your current monthly cash flow from entered records is about {format_currency(profile['cashflow'])}.")
    if profile["investable"] > 0:
        lines.append(f"Estimated investable amount right now is about {format_currency(profile['investable'])} per month.")
    if profile["emergency_months"] < 3:
        lines.append("Your emergency buffer looks limited. Strengthen savings before locking too much money into long-term plans.")
    else:
        lines.append(f"Your current reserve can cover about {profile['emergency_months']:.1f} months of expenses.")
    return lines[:4]



def render_home_dashboard(current_user: dict) -> None:
    _ensure_home_tables()
    user_id = int(current_user["id"])

    total_income = get_total_income(user_id)
    total_expenses = get_total_expenses(user_id)
    total_savings = get_total_savings(user_id)
    total_loans = get_total_loans(user_id)
    total_deposits = get_total_deposits(user_id)
    total_gov = get_total_government_investments(user_id)

    net_worth = calculate_net_worth(user_id)
    cashflow = calculate_monthly_cashflow(user_id)
    health_score = calculate_financial_health(user_id)
    savings_ratio = calculate_savings_ratio(user_id)
    risk = risk_level(user_id)
    profile = _financial_profile(user_id)
    reminders = _reminder_rows(user_id)

    container = ui.column().classes("w-full gap-6")

    def refresh() -> None:
        ui.navigate.reload()

    with container:
        with ui.row().classes("items-center justify-between w-full"):
            with ui.column().classes("gap-1"):
                ui.label(f"Welcome back, {first_name(current_user['full_name'])}").classes("sx-page-title")
                ui.label(f"Your net worth is {format_currency(net_worth)}").classes("sx-page-subtitle")
            savex_ui.info_pill(f"Risk: {risk}", "warning" if risk == "Medium" else "danger" if risk == "High" else "success")

        with ui.element("div").classes("sx-kpi-grid"):
            savex_ui.wealth_card("Current Assets", format_currency(cashflow), "Monthly cash flow position")
            savex_ui.wealth_card("Deposits + Govt.", format_currency(total_deposits + total_gov), "Low-risk holdings")
            savex_ui.wealth_card("Savings", format_currency(total_savings), "Goal savings")
            savex_ui.wealth_card("Loans", format_currency(total_loans), "Current borrowing")

        with ui.element("div").classes("sx-two-col"):
            with ui.column().classes("gap-6"):
                with savex_ui.section_container("Financial Pulse", "Your current overall position."):
                    with ui.row().classes("items-center gap-4"):
                        with ui.column().classes("items-center"):
                            ui.circular_progress(
                                value=health_score,
                                min=0,
                                max=100,
                                show_value=False,
                                size="90px",
                                color=health_badge_color(health_score),
                            )
                            ui.label(f"{health_score}/100").classes("text-sm font-bold")
                        with ui.column().classes("gap-2"):
                            savex_ui.metric_row("Income", format_currency(total_income))
                            savex_ui.metric_row("Expenses", format_currency(total_expenses))
                            savex_ui.metric_row("Cash Flow", format_currency(cashflow), SUCCESS_COLOR if cashflow >= 0 else ACCENT_COLOR)
                            savex_ui.metric_row("Savings Ratio", format_percent(savings_ratio))
                            savex_ui.metric_row("Investable Amount", format_currency(profile["investable"]))

                with savex_ui.section_container("Home intelligence", "Quick practical signals based on your current records."):
                    savex_ui.metric_row("Teaching tip", get_financial_teaching_tip(user_id))
                    savex_ui.metric_row("Next best action", get_next_best_action(user_id))
                    for line in _quick_insights(profile):
                        ui.label(f"• {line}").classes("text-sm sx-muted")

                with savex_ui.section_container("Quick Actions", "Fast entry points for your daily finance workflow."):
                    with ui.row().classes("gap-3 flex-wrap"):
                        savex_ui.quick_action_button("Add Income", "add_card", lambda: _open_income_dialog(user_id))
                        savex_ui.quick_action_button("Add Expense", "receipt", lambda: _open_expense_dialog(user_id))
                        savex_ui.quick_action_button("Add Asset", "inventory_2", lambda: _open_asset_dialog(user_id))
                        savex_ui.quick_action_button("Savings Goal", "flag", lambda: _open_savings_goal_dialog(user_id))
                        savex_ui.quick_action_button("Reminder", "notifications_active", lambda: _open_reminder_dialog(user_id))

                with savex_ui.section_container("Personal reminders", "Add your own reminders for any date, amount, or action."):
                    if reminders:
                        for item in reminders[:6]:
                            with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                with ui.row().classes("items-center justify-between w-full"):
                                    ui.label(f'{item["title"]}').classes("text-sm font-bold")
                                    savex_ui.info_pill(
                                        f'{item.get("priority","Medium")}',
                                        "danger" if item.get("priority") == "High" else "warning" if item.get("priority") == "Medium" else "info"
                                    )
                                savex_ui.metric_row("Type", str(item.get("reminder_type", "-")))
                                savex_ui.metric_row("Due date", str(item.get("due_date", "-")))
                                savex_ui.metric_row("Amount", format_currency(item.get("amount")))
                                with ui.row().classes("gap-2"):
                                    if item.get("status") != "done":
                                        ui.button("Mark Done", on_click=lambda i=item["id"]: _done_and_refresh(i)).props("outline no-caps")
                                    ui.button("Delete", on_click=lambda i=item["id"]: _delete_and_refresh(i)).props("outline no-caps").style(f"color:{DANGER_COLOR};")
                    else:
                        savex_ui.empty_state("No reminders yet", "Add personal reminders from the quick action button above.", "notifications")

                with savex_ui.section_container("Suggested opportunities", "Direct entry points to saving, investing, and borrowing decisions."):
                    with ui.row().classes("gap-4 flex-wrap"):
                        savex_ui.investment_card("Deposit Products", "Compare deposit options and monthly affordability from your real records.", "Open Deposit", lambda: ui.navigate.to("/dashboard/deposit"))
                        savex_ui.investment_card("Treasury Products", "Use government dashboard for low-risk investment planning and suitability.", "Open Government", lambda: ui.navigate.to("/dashboard/government"))
                        savex_ui.investment_card("Borrowing Review", "Check loan affordability and institution fit before taking a commitment.", "Open Loan", lambda: ui.navigate.to("/dashboard/loan"))

            with ui.column().classes("gap-6"):
                with savex_ui.section_container("System Activity", "Use the system modules that support your financial workflow."):
                    savex_ui.metric_row("Tracked assets", format_currency(get_total_assets(user_id)))
                    savex_ui.metric_row("Recorded savings", format_currency(total_savings))
                    savex_ui.metric_row("Deposits + govt.", format_currency(total_deposits + total_gov))
                    savex_ui.metric_row("Current borrowing", format_currency(total_loans))

                with savex_ui.section_container("SaveX special features", "Use the system’s strongest modules instead of basic dashboard shortcuts."):
                    with ui.row().classes("gap-4 flex-wrap"):
                        savex_ui.feature_card(
                            "smart_toy",
                            "Ask SaveX Assistant",
                            "Navigation help, system usage guidance, and financial Q&A from anywhere in the app.",
                            lambda: None,
                        )
                        savex_ui.feature_card(
                            "trending_up",
                            "CSE Report Analysis",
                            "Upload financial report PDFs, generate analysis, and ask questions from the report.",
                            lambda: ui.navigate.to("/dashboard/cse"),
                        )
                        savex_ui.feature_card(
                            "request_quote",
                            "Best Institution Finder",
                            "Use loan, deposit, and government dashboards to compare suitability and institution fit.",
                            lambda: ui.navigate.to("/dashboard/loan"),
                        )
                        savex_ui.feature_card(
                            "notifications_active",
                            "Personal Reminder Center",
                            "Track your own reminders, due dates, and follow-up actions from one place.",
                            lambda: _open_reminder_dialog(user_id),
                        )
                        savex_ui.feature_card(
                            "workspace_premium",
                            "Membership & Trial",
                            "Manage 30-day trial, upgrade plan, and account settings from profile dashboard.",
                            lambda: ui.navigate.to("/dashboard/profile"),
                        )
                        savex_ui.feature_card(
                            "school",
                            "Financial Learning Support",
                            "Use teaching tips, guided actions, and assistant explanations to improve decisions.",
                            lambda: None,
                        )

                with savex_ui.section_container("Assistant note", "Use the floating SaveX assistant for navigation help and finance questions."):
                    ui.label("The assistant can guide dashboard usage, subscription help, system navigation, and financial questions from any page.").classes("text-sm")

    def _done_and_refresh(row_id: int) -> None:
        _mark_reminder_done(row_id)
        notify_success("Reminder marked as done.")
        refresh()

    def _delete_and_refresh(row_id: int) -> None:
        _delete_reminder(row_id)
        notify_success("Reminder deleted.")
        refresh()



def _open_income_dialog(user_id: int) -> None:
    with ui.dialog() as dialog, ui.card().classes("w-[500px] max-w-full p-4"):
        ui.label("Add Income").classes("text-lg font-bold")
        category = ui.input("Category", placeholder="Salary / Freelance / Business").classes("w-full")
        amount = ui.number("Amount", value=0, min=0, step=100).classes("w-full")
        date_input = ui.input("Date", value=date.today().isoformat()).props("type=date").classes("w-full")
        notes = ui.textarea("Notes", placeholder="Optional").classes("w-full")

        def save():
            if (amount.value or 0) <= 0:
                notify_error("Amount must be positive")
                return
            with get_connection() as conn:
                cols = {row[1] for row in conn.execute("PRAGMA table_info(income)").fetchall()}
            if "source" in cols:
                execute_query(
                    "INSERT INTO income (user_id, source, category, amount, received_date, notes) VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, "", category.value or "Other", amount.value, date_input.value or "", notes.value or ""),
                )
            else:
                execute_query(
                    "INSERT INTO income (user_id, category, amount, received_date, notes) VALUES (?, ?, ?, ?, ?)",
                    (user_id, category.value or "Other", amount.value, date_input.value or "", notes.value or ""),
                )
            notify_success("Income added")
            dialog.close()
            ui.navigate.reload()

        with ui.row().classes("justify-end w-full gap-2 mt-4"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Save", on_click=save).props("unelevated").style(f"background:{SUCCESS_COLOR}; color:white")
    dialog.open()



def _open_expense_dialog(user_id: int) -> None:
    with ui.dialog() as dialog, ui.card().classes("w-[500px] max-w-full p-4"):
        ui.label("Add Expense").classes("text-lg font-bold")
        category = ui.input("Category", placeholder="Food / Transport / Bills").classes("w-full")
        amount = ui.number("Amount", value=0, min=0, step=100).classes("w-full")
        date_input = ui.input("Date", value=date.today().isoformat()).props("type=date").classes("w-full")
        payment_method = ui.input("Payment Method", placeholder="Cash / Card / Online").classes("w-full")
        notes = ui.textarea("Notes", placeholder="Optional").classes("w-full")

        def save():
            if not category.value:
                notify_error("Category is required")
                return
            if (amount.value or 0) <= 0:
                notify_error("Amount must be positive")
                return
            execute_query(
                "INSERT INTO expenses (user_id, category, amount, expense_date, payment_method, notes) VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, category.value, amount.value, date_input.value or "", payment_method.value or "Cash", notes.value or ""),
            )
            notify_success("Expense added")
            dialog.close()
            ui.navigate.reload()

        with ui.row().classes("justify-end w-full gap-2 mt-4"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Save", on_click=save).props("unelevated").style(f"background:{SUCCESS_COLOR}; color:white")
    dialog.open()



def _open_asset_dialog(user_id: int) -> None:
    with ui.dialog() as dialog, ui.card().classes("w-[500px] max-w-full p-4"):
        ui.label("Add Asset").classes("text-lg font-bold")
        name = ui.input("Asset Name", placeholder="Car / Land / Gold").classes("w-full")
        asset_type = ui.input("Asset Type", placeholder="Vehicle / Property / Gold").classes("w-full")
        value = ui.number("Current Value", value=0, min=0, step=100).classes("w-full")
        purchase_value = ui.number("Purchase Value", value=0, min=0, step=100).classes("w-full")
        purchase_date = ui.input("Purchase Date", value=date.today().isoformat()).props("type=date").classes("w-full")
        location = ui.input("Location", placeholder="Optional").classes("w-full")
        notes = ui.textarea("Notes", placeholder="Optional").classes("w-full")

        def save():
            if not name.value:
                notify_error("Asset name is required")
                return
            if not asset_type.value:
                notify_error("Asset type is required")
                return
            if (value.value or 0) <= 0:
                notify_error("Current value must be positive")
                return
            execute_query(
                "INSERT INTO assets (user_id, asset_name, asset_type, value, purchase_value, purchase_date, location, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (user_id, name.value, asset_type.value, value.value, purchase_value.value or 0, purchase_date.value or "", location.value or "", notes.value or ""),
            )
            notify_success("Asset added")
            dialog.close()
            ui.navigate.reload()

        with ui.row().classes("justify-end w-full gap-2 mt-4"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Save", on_click=save).props("unelevated").style(f"background:{SUCCESS_COLOR}; color:white")
    dialog.open()



def _open_savings_goal_dialog(user_id: int) -> None:
    with ui.dialog() as dialog, ui.card().classes("w-[500px] max-w-full p-4"):
        ui.label("Add or Update Savings Goal").classes("text-lg font-bold")
        goal_name = ui.input("Goal Name", placeholder="Emergency Fund / Laptop").classes("w-full")
        target = ui.number("Target Amount", value=0, min=0, step=100).classes("w-full")
        current = ui.number("Current Amount", value=0, min=0, step=100).classes("w-full")
        monthly = ui.number("Monthly Contribution", value=0, min=0, step=100).classes("w-full")
        priority = ui.select(["High", "Medium", "Low"], value="Medium", label="Priority").classes("w-full")
        target_date = ui.input("Target Date").props("type=date").classes("w-full")
        notes = ui.textarea("Notes", placeholder="Optional").classes("w-full")

        def save():
            if not goal_name.value:
                notify_error("Goal name is required")
                return
            if (target.value or 0) <= 0:
                notify_error("Target amount must be positive")
                return
            existing = fetch_all(
                "SELECT id FROM savings_goals WHERE user_id = ? AND LOWER(goal_name) = LOWER(?) ORDER BY id DESC LIMIT 1",
                (user_id, goal_name.value.strip()),
            )
            if existing:
                execute_query(
                    "UPDATE savings_goals SET target_amount = ?, current_amount = ?, monthly_target = ?, priority = ?, target_date = ?, notes = ? WHERE id = ?",
                    (target.value, current.value or 0, monthly.value or 0, priority.value, target_date.value or "", notes.value or "", int(existing[0]["id"])),
                )
                notify_success("Savings goal updated")
            else:
                execute_query(
                    "INSERT INTO savings_goals (user_id, goal_name, target_amount, current_amount, monthly_target, priority, target_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (user_id, goal_name.value, target.value, current.value or 0, monthly.value or 0, priority.value, target_date.value or "", notes.value or ""),
                )
                notify_success("Savings goal added")
            dialog.close()
            ui.navigate.reload()

        with ui.row().classes("justify-end w-full gap-2 mt-4"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Save", on_click=save).props("unelevated").style(f"background:{SUCCESS_COLOR}; color:white")
    dialog.open()



def _open_reminder_dialog(user_id: int) -> None:
    with ui.dialog() as dialog, ui.card().classes("w-[520px] max-w-full p-4"):
        ui.label("Add Personal Reminder").classes("text-lg font-bold")
        title = ui.input("Reminder Title", placeholder="Pay electricity bill / follow up / call bank").classes("w-full")
        reminder_type = ui.select(REMINDER_TYPES, value="General", label="Reminder Type").classes("w-full")
        due_date = ui.input("Due Date", value=date.today().isoformat()).props("type=date").classes("w-full")
        amount = ui.number("Amount", value=0, min=0, step=100).classes("w-full")
        priority = ui.select(PRIORITIES, value="Medium", label="Priority").classes("w-full")
        notes = ui.textarea("Notes", placeholder="Optional").classes("w-full")

        def save():
            ok, msg = _save_reminder(user_id, title.value, reminder_type.value, due_date.value, amount.value, priority.value, notes.value)
            if not ok:
                notify_error(msg)
                return
            notify_success(msg)
            dialog.close()
            ui.navigate.reload()

        with ui.row().classes("justify-end w-full gap-2 mt-4"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Save Reminder", on_click=save).props("unelevated").style(f"background:{SUCCESS_COLOR}; color:white")
    dialog.open()
