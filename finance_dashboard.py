from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from nicegui import ui

import ui as savex_ui
from database import execute_query, fetch_all, fetch_one, get_connection
from utils import (
    SUCCESS_COLOR,
    WARNING_COLOR,
    DANGER_COLOR,
    calculate_monthly_cashflow,
    calculate_net_worth,
    calculate_savings_ratio,
    get_financial_teaching_tip,
    get_next_best_action,
    get_total_expenses,
    get_total_income,
    get_total_savings,
    safe_float,
    safe_int,
)

EXPENSE_CATEGORIES = ["Food", "Transport", "Bills", "Rent", "Education", "Health", "Entertainment", "Shopping", "Family", "Insurance", "Investment", "Other"]
INCOME_CATEGORIES = ["Salary", "Business", "Freelance", "Commission", "Interest", "Dividend", "Gift", "Allowance", "Other"]
PAYMENT_METHODS = ["Cash", "Card", "Bank Transfer", "Mobile Wallet", "Other"]
GOAL_PRIORITIES = ["High", "Medium", "Low"]
PAYMENT_TYPES = ["Bill", "Subscription", "Loan Payment", "Insurance", "School Fee", "Rent", "Other"]
PAYMENT_FREQUENCIES = ["Monthly", "Weekly", "Quarterly", "Yearly", "One Time"]


def _ensure_payments_table() -> None:
    execute_query(
        """
        CREATE TABLE IF NOT EXISTS necessary_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            payment_type TEXT NOT NULL DEFAULT 'Bill',
            amount REAL NOT NULL DEFAULT 0,
            payment_date TEXT DEFAULT '',
            start_date TEXT DEFAULT '',
            end_date TEXT DEFAULT '',
            next_due_date TEXT DEFAULT '',
            frequency TEXT NOT NULL DEFAULT 'Monthly',
            status TEXT NOT NULL DEFAULT 'active',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    with get_connection() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(necessary_payments)").fetchall()}
        required = {
            "title": "TEXT NOT NULL DEFAULT ''",
            "payment_type": "TEXT NOT NULL DEFAULT 'Bill'",
            "amount": "REAL NOT NULL DEFAULT 0",
            "payment_date": "TEXT DEFAULT ''",
            "start_date": "TEXT DEFAULT ''",
            "end_date": "TEXT DEFAULT ''",
            "next_due_date": "TEXT DEFAULT ''",
            "frequency": "TEXT NOT NULL DEFAULT 'Monthly'",
            "status": "TEXT NOT NULL DEFAULT 'active'",
            "notes": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
        }
        for name, sql in required.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE necessary_payments ADD COLUMN {name} {sql}")
        conn.commit()


def _money(value: Any) -> str:
    return f"LKR {safe_float(value):,.2f}"


def _month_key() -> str:
    return datetime.now().strftime("%Y-%m")


def _today() -> str:
    return date.today().isoformat()


def _parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(str(value or '').strip(), "%Y-%m-%d").date()
    except Exception:
        return None


def _shift_due(current: date, frequency: str) -> date:
    freq = str(frequency or 'Monthly').strip().lower()
    if freq == 'weekly':
        return current + timedelta(days=7)
    if freq == 'quarterly':
        month = current.month + 3
        year = current.year + ((month - 1) // 12)
        month = ((month - 1) % 12) + 1
        day = min(current.day, 28)
        return date(year, month, day)
    if freq == 'yearly':
        return date(current.year + 1, current.month, min(current.day, 28))
    if freq == 'one time':
        return current
    month = current.month + 1
    year = current.year + (1 if month > 12 else 0)
    month = 1 if month > 12 else month
    day = min(current.day, 28)
    return date(year, month, day)


def _calculate_next_due(payment_date: str, start_date: str, end_date: str, frequency: str) -> str:
    anchor = _parse_date(payment_date) or _parse_date(start_date) or date.today()
    end_dt = _parse_date(end_date)
    due = anchor
    today = date.today()
    if str(frequency or '').strip().lower() != 'one time':
        while due < today:
            due = _shift_due(due, frequency)
            if end_dt and due > end_dt:
                return ''
    if end_dt and due > end_dt:
        return ''
    return due.isoformat()


def _month_income(user_id: int) -> float:
    row = fetch_one("SELECT COALESCE(SUM(amount), 0) AS total FROM income WHERE user_id = ? AND substr(received_date, 1, 7) = ?", (user_id, _month_key()))
    return safe_float((row or {}).get("total"))


def _month_expenses(user_id: int) -> float:
    row = fetch_one("SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE user_id = ? AND substr(expense_date, 1, 7) = ?", (user_id, _month_key()))
    return safe_float((row or {}).get("total"))


def _recent_transactions(user_id: int, limit: int = 8) -> list[dict]:
    return fetch_all(
        """
        SELECT id, 'income' AS table_name, 'Income' AS kind, COALESCE(NULLIF(category, ''), 'Income') AS title, category, amount, received_date AS tx_date, created_at
        FROM income WHERE user_id = ?
        UNION ALL
        SELECT id, 'expenses' AS table_name, 'Expense' AS kind, category AS title, category, amount, expense_date AS tx_date, created_at
        FROM expenses WHERE user_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        (user_id, user_id, limit),
    ) or []


def _budget_rows(user_id: int) -> list[dict]:
    return fetch_all(
        """
        SELECT b.id, b.category, b.monthly_limit, b.alert_percent, b.month_key, COALESCE(SUM(e.amount),0) AS spent
        FROM budgets b
        LEFT JOIN expenses e
          ON e.user_id = b.user_id AND e.category = b.category AND substr(e.expense_date,1,7)=b.month_key
        WHERE b.user_id = ? AND b.month_key = ?
        GROUP BY b.id, b.category, b.monthly_limit, b.alert_percent, b.month_key
        ORDER BY b.category
        """,
        (user_id, _month_key()),
    ) or []


def _goal_rows(user_id: int) -> list[dict]:
    return fetch_all(
        """
        SELECT id, goal_name, target_amount, current_amount, monthly_target, priority, target_date
        FROM savings_goals
        WHERE user_id = ?
        ORDER BY CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, id DESC
        """,
        (user_id,),
    ) or []


def _payment_rows(user_id: int) -> list[dict]:
    rows = fetch_all(
        """
        SELECT id, title, payment_type, amount, payment_date, start_date, end_date, next_due_date, frequency, status, notes
        FROM necessary_payments
        WHERE user_id = ?
        ORDER BY CASE WHEN status = 'active' THEN 0 ELSE 1 END,
                 COALESCE(NULLIF(next_due_date,''), NULLIF(payment_date,''), NULLIF(start_date,'')) ASC,
                 id DESC
        """,
        (user_id,),
    ) or []
    for row in rows:
        active_due = row.get('next_due_date') or row.get('payment_date') or row.get('start_date') or ''
        row['active_due_date'] = active_due
        due = _parse_date(active_due)
        row['days_until'] = None if not due else (due - date.today()).days
    return rows


def _expense_breakdown(user_id: int) -> list[dict]:
    return fetch_all(
        """
        SELECT category, COALESCE(SUM(amount), 0) AS total
        FROM expenses
        WHERE user_id = ? AND substr(expense_date, 1, 7) = ?
        GROUP BY category
        ORDER BY total DESC
        """,
        (user_id, _month_key()),
    ) or []


def _monthly_trend(user_id: int, months: int = 6) -> list[dict]:
    income_rows = fetch_all(
        "SELECT substr(received_date,1,7) AS month_key, COALESCE(SUM(amount),0) AS total FROM income WHERE user_id = ? GROUP BY substr(received_date,1,7)",
        (user_id,),
    ) or []
    expense_rows = fetch_all(
        "SELECT substr(expense_date,1,7) AS month_key, COALESCE(SUM(amount),0) AS total FROM expenses WHERE user_id = ? GROUP BY substr(expense_date,1,7)",
        (user_id,),
    ) or []
    income_map = {row["month_key"]: safe_float(row["total"]) for row in income_rows}
    expense_map = {row["month_key"]: safe_float(row["total"]) for row in expense_rows}

    labels = []
    base = date.today().replace(day=1)
    y, m = base.year, base.month
    for i in range(months - 1, -1, -1):
        year = y
        month = m - i
        while month <= 0:
            year -= 1
            month += 12
        labels.append(f"{year:04d}-{month:02d}")
    return [{"month": k, "income": income_map.get(k, 0.0), "expenses": expense_map.get(k, 0.0), "cashflow": income_map.get(k, 0.0) - expense_map.get(k, 0.0)} for k in labels]


def _save_income(user_id: int, category: str, amount: Any, received_date: str, notes: str) -> tuple[bool, str]:
    value = safe_float(amount)
    category = str(category or '').strip() or 'Other'
    if value <= 0:
        return False, "Income amount must be greater than zero."
    execute_query(
        "INSERT INTO income (user_id, source, category, amount, received_date, notes) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, category, category, value, str(received_date or '').strip(), str(notes or '').strip()),
    )
    return True, "Income saved successfully."


def _save_expense(user_id: int, category: str, amount: Any, expense_date: str, payment_method: str, notes: str) -> tuple[bool, str]:
    value = safe_float(amount)
    if not str(category or "").strip():
        return False, "Expense category is required."
    if value <= 0:
        return False, "Expense amount must be greater than zero."
    execute_query("INSERT INTO expenses (user_id, category, amount, expense_date, payment_method, notes) VALUES (?, ?, ?, ?, ?, ?)",
                  (user_id, str(category).strip(), value, str(expense_date or "").strip(), str(payment_method or "Cash").strip(), str(notes or "").strip()))
    return True, "Expense saved successfully."


def _save_budget(user_id: int, category: str, monthly_limit: Any, alert_percent: Any) -> tuple[bool, str]:
    limit_value = safe_float(monthly_limit)
    alert_value = safe_float(alert_percent, 80)
    if not str(category or "").strip():
        return False, "Budget category is required."
    if limit_value <= 0:
        return False, "Monthly budget must be greater than zero."
    existing = fetch_one("SELECT id FROM budgets WHERE user_id = ? AND category = ? AND month_key = ?", (user_id, category, _month_key()))
    if existing:
        execute_query("UPDATE budgets SET monthly_limit = ?, alert_percent = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                      (limit_value, alert_value, existing["id"]))
        return True, "Budget updated successfully."
    execute_query("INSERT INTO budgets (user_id, category, monthly_limit, alert_percent, month_key) VALUES (?, ?, ?, ?, ?)",
                  (user_id, category, limit_value, alert_value, _month_key()))
    return True, "Budget created successfully."


def _save_goal(
    user_id: int,
    goal_name: str,
    target_amount: Any,
    current_amount: Any,
    monthly_target: Any,
    priority: str,
    target_date: str,
    goal_id: Any = None,
) -> tuple[bool, str]:
    name = str(goal_name or "").strip()
    target = safe_float(target_amount)
    current = safe_float(current_amount)
    monthly = safe_float(monthly_target)
    row_id = safe_int(goal_id)

    if not name:
        return False, "Goal name is required."
    if target <= 0:
        return False, "Target amount must be greater than zero."

    if row_id > 0:
        execute_query(
            """
            UPDATE savings_goals
            SET goal_name = ?, target_amount = ?, current_amount = ?, monthly_target = ?, priority = ?, target_date = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (
                name,
                target,
                current,
                monthly,
                str(priority or "Medium").strip(),
                str(target_date or "").strip(),
                row_id,
                user_id,
            ),
        )
        return True, "Savings goal updated successfully."

    execute_query(
        """
        INSERT INTO savings_goals
        (user_id, goal_name, target_amount, current_amount, monthly_target, priority, target_date)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            name,
            target,
            current,
            monthly,
            str(priority or "Medium").strip(),
            str(target_date or "").strip(),
        ),
    )
    return True, "Savings goal saved successfully."


def _save_payment(user_id: int, title: str, payment_type: str, amount: Any, payment_date: str, start_date: str, end_date: str, frequency: str, notes: str) -> tuple[bool, str]:
    title = str(title or '').strip()
    if not title:
        return False, 'Payment title is required.'
    value = safe_float(amount)
    if value <= 0:
        return False, 'Payment amount must be greater than zero.'
    payment_date = str(payment_date or '').strip()
    start_date = str(start_date or '').strip() or payment_date
    next_due = _calculate_next_due(payment_date, start_date, str(end_date or '').strip(), frequency)
    execute_query(
        """
        INSERT INTO necessary_payments (user_id, title, payment_type, amount, payment_date, start_date, end_date, next_due_date, frequency, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
        """,
        (user_id, title, str(payment_type or 'Bill').strip(), value, payment_date, start_date, str(end_date or '').strip(), next_due, str(frequency or 'Monthly').strip(), str(notes or '').strip()),
    )
    return True, 'Necessary payment saved successfully.'


def _mark_payment_paid(row_id: int) -> None:
    row = fetch_one("SELECT payment_date, start_date, end_date, next_due_date, frequency FROM necessary_payments WHERE id = ?", (safe_int(row_id),)) or {}
    current = _parse_date(str(row.get('next_due_date') or row.get('payment_date') or row.get('start_date') or ''))
    frequency = str(row.get('frequency') or 'Monthly')
    end_dt = _parse_date(str(row.get('end_date') or ''))
    if not current or frequency.strip().lower() == 'one time':
        execute_query("UPDATE necessary_payments SET status = 'paid', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (safe_int(row_id),))
        return
    next_due = _shift_due(current, frequency)
    if end_dt and next_due > end_dt:
        execute_query("UPDATE necessary_payments SET status = 'paid', next_due_date = '', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (safe_int(row_id),))
        return
    execute_query("UPDATE necessary_payments SET next_due_date = ?, status = 'active', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (next_due.isoformat(), safe_int(row_id)))


def _delete_row(table_name: str, row_id: int) -> None:
    if table_name not in {"income", "expenses", "budgets", "savings_goals", "necessary_payments"}:
        return
    execute_query(f"DELETE FROM {table_name} WHERE id = ?", (row_id,))


def render_finance_dashboard(current_user: dict) -> None:
    _ensure_payments_table()
    user_id = safe_int(current_user["id"])
    container = ui.column().classes("w-full gap-4")

    def refresh() -> None:
        container.clear()
        month_income = _month_income(user_id)
        month_expense = _month_expenses(user_id)
        month_cashflow = month_income - month_expense
        budgets = _budget_rows(user_id)
        goals = _goal_rows(user_id)
        recent = _recent_transactions(user_id)
        payments = _payment_rows(user_id)
        trend = _monthly_trend(user_id, 6)

        with container:
            with ui.element("div").classes("sx-kpi-grid"):
                savex_ui.stat_card("This Month Income", _money(month_income), "Income added this month", "south_west")
                savex_ui.stat_card("This Month Expenses", _money(month_expense), "Expenses added this month", "north_east")
                savex_ui.stat_card("Monthly Cash Flow", _money(month_cashflow), "Income minus expenses", "account_balance_wallet")
                savex_ui.stat_card("Upcoming Payments", str(len([p for p in payments if p.get('status') == 'active'])), "Necessary payments being tracked", "event")

            with ui.element("div").classes("sx-two-col"):
                with ui.column().classes("gap-4 w-full"):
                    with savex_ui.section_container("Daily finance workspace", "Add income, expense, payments, budgets, and savings goals."):
                        tabs = ui.tabs().classes("w-full")
                        with tabs:
                            tab_income = ui.tab("Income")
                            tab_expense = ui.tab("Expense")
                            tab_payment = ui.tab("Payments")
                            tab_budget = ui.tab("Budget")
                            tab_goal = ui.tab("Savings Goal")

                        with ui.tab_panels(tabs, value=tab_income).classes("w-full"):
                            with ui.tab_panel(tab_income).classes("w-full px-0"):
                                with ui.element("div").classes("sx-two-col-even"):
                                    category = savex_ui.themed_select(INCOME_CATEGORIES, value="Salary", label="Income Type")
                                    amount = savex_ui.themed_input("Amount", placeholder="0.00")
                                    tx_date = savex_ui.themed_input("Date", value=_today()).props("type=date")
                                notes = savex_ui.themed_textarea("Notes", placeholder="Optional note")
                                savex_ui.quick_action_button("Save Income", "add", lambda: _submit(_save_income(user_id, category.value, amount.value, tx_date.value, notes.value)))

                            with ui.tab_panel(tab_expense).classes("w-full px-0"):
                                with ui.element("div").classes("sx-two-col-even"):
                                    category_e = savex_ui.themed_select(EXPENSE_CATEGORIES, value="Food", label="Category")
                                    amount_e = savex_ui.themed_input("Amount", placeholder="0.00")
                                    tx_date_e = savex_ui.themed_input("Date", value=_today()).props("type=date")
                                    payment = savex_ui.themed_select(PAYMENT_METHODS, value="Cash", label="Payment Method")
                                notes_e = savex_ui.themed_textarea("Notes", placeholder="Optional note")
                                savex_ui.quick_action_button("Save Expense", "remove", lambda: _submit(_save_expense(user_id, category_e.value, amount_e.value, tx_date_e.value, payment.value, notes_e.value)))

                            with ui.tab_panel(tab_payment).classes("w-full px-0"):
                                with ui.element("div").classes("sx-two-col-even"):
                                    title_p = savex_ui.themed_input("Payment Name", placeholder="Electricity bill / Netflix / Loan installment")
                                    type_p = savex_ui.themed_select(PAYMENT_TYPES, value="Bill", label="Type")
                                    amount_p = savex_ui.themed_input("Payment Amount", placeholder="0.00")
                                    payment_date = savex_ui.themed_input("Payment Date", value=_today()).props("type=date")
                                    start_date = savex_ui.themed_input("Start Date", value=_today()).props("type=date")
                                    end_date = savex_ui.themed_input("End Date").props("type=date")
                                    frequency = savex_ui.themed_select(PAYMENT_FREQUENCIES, value="Monthly", label="Frequency")
                                notes_p = savex_ui.themed_textarea("Notes", placeholder="Optional")
                                savex_ui.quick_action_button("Save Payment", "notifications_active", lambda: _submit(_save_payment(user_id, title_p.value, type_p.value, amount_p.value, payment_date.value, start_date.value, end_date.value, frequency.value, notes_p.value)))

                            with ui.tab_panel(tab_budget).classes("w-full px-0"):
                                with ui.element("div").classes("sx-two-col-even"):
                                    category_b = savex_ui.themed_select(EXPENSE_CATEGORIES, value="Food", label="Budget Category")
                                    monthly_limit = savex_ui.themed_input("Monthly Limit", placeholder="0.00")
                                    alert_percent = savex_ui.themed_input("Alert Percent", value="80")
                                savex_ui.quick_action_button("Save Budget", "flag", lambda: _submit(_save_budget(user_id, category_b.value, monthly_limit.value, alert_percent.value)))

                            with ui.tab_panel(tab_goal).classes("w-full px-0"):
                                with ui.element("div").classes("sx-two-col-even"):
                                    goal_name = savex_ui.themed_input("Goal Name", placeholder="Emergency Fund / Laptop")
                                    target_amount = savex_ui.themed_input("Target Amount", placeholder="0.00")
                                    current_amount = savex_ui.themed_input("Current Amount", placeholder="0.00")
                                    monthly_target = savex_ui.themed_input("Monthly Contribution", placeholder="0.00")
                                    priority = savex_ui.themed_select(GOAL_PRIORITIES, value="Medium", label="Priority")
                                    target_date = savex_ui.themed_input("Target Date").props("type=date")
                                savex_ui.quick_action_button(
                                    "Save New Goal",
                                    "savings",
                                    lambda: _submit(
                                        _save_goal(
                                            user_id,
                                            goal_name.value,
                                            target_amount.value,
                                            current_amount.value,
                                            monthly_target.value,
                                            priority.value,
                                            target_date.value,
                                        )
                                    ),
                                )

                    with savex_ui.section_container("Monthly trend", "Month-wise income, expenses, and cash flow."):
                        if trend:
                            ui.echart({
                                "tooltip": {"trigger": "axis"},
                                "legend": {"data": ["Income", "Expenses", "Cash Flow"]},
                                "grid": {"left": 40, "right": 20, "top": 40, "bottom": 30},
                                "xAxis": {"type": "category", "data": [r["month"] for r in trend]},
                                "yAxis": {"type": "value"},
                                "series": [
                                    {"name": "Income", "type": "bar", "data": [round(r["income"], 2) for r in trend]},
                                    {"name": "Expenses", "type": "bar", "data": [round(r["expenses"], 2) for r in trend]},
                                    {"name": "Cash Flow", "type": "line", "smooth": True, "data": [round(r["cashflow"], 2) for r in trend]},
                                ],
                            }).classes("w-full h-72")
                        else:
                            savex_ui.empty_state("No monthly data yet", "Add records to see monthly performance.", "trending_up")

                    with savex_ui.section_container("Recent transactions", "Latest daily money activity."):
                        if recent:
                            for row in recent:
                                tone = SUCCESS_COLOR if row["kind"] == "Income" else WARNING_COLOR
                                with ui.row().classes("sx-card-soft p-3 items-center justify-between w-full gap-3"):
                                    with ui.row().classes("items-center gap-3"):
                                        with ui.element("div").style(
                                            f"width:36px;height:36px;border-radius:12px;display:flex;align-items:center;justify-content:center;background:{tone}18;border:1px solid {tone}40;"
                                        ):
                                            ui.icon("south_west" if row["kind"] == "Income" else "north_east").style(f"color:{tone}")
                                        with ui.column().classes("gap-0"):
                                            ui.label(row.get("title", "-")).classes("text-sm font-bold")
                                            ui.label(f'{row["kind"]} • {row.get("tx_date", "-") or "-"}').classes("text-xs sx-muted")
                                    with ui.row().classes("items-center gap-2"):
                                        ui.label(_money(row.get("amount"))).classes("text-sm font-bold")
                                        ui.button(icon="delete", on_click=lambda t=row["table_name"], i=row["id"]: _delete_and_refresh(t, i)).props("flat round dense").style(f"color:{DANGER_COLOR}")
                        else:
                            savex_ui.empty_state("No transactions yet", "Add your first income or expense record.", "receipt_long")

                with ui.column().classes("gap-4 w-full"):
                    with savex_ui.section_container("Money summary", "Quick guidance from your real records."):
                        savex_ui.metric_row("Total income", _money(get_total_income(user_id)), strong=True)
                        savex_ui.metric_row("Total expenses", _money(get_total_expenses(user_id)), strong=True)
                        savex_ui.metric_row("Net worth", _money(calculate_net_worth(user_id)), strong=True)
                        savex_ui.metric_row("Savings ratio", f"{calculate_savings_ratio(user_id):.1f}%", strong=True)
                        savex_ui.metric_row("Monthly cash flow", _money(calculate_monthly_cashflow(user_id)))

                    savex_ui.insight_card("Teaching tip", get_financial_teaching_tip(user_id), "lightbulb")
                    savex_ui.insight_card("Next best action", get_next_best_action(user_id), "check_circle")

                    with savex_ui.section_container("Necessary payment tracker", "Track bills, subscriptions, rent, and loan payments here."):
                        active_rows = payments[:6]
                        if active_rows:
                            for row in active_rows:
                                days_until = row.get('days_until')
                                due_status = 'Date not set' if days_until is None else 'Overdue' if days_until < 0 else 'Due today' if days_until == 0 else f'Due in {days_until} day(s)'
                                with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                    with ui.row().classes("items-center justify-between w-full"):
                                        ui.label(str(row.get('title') or '-')).classes("text-sm font-bold")
                                        ui.label(str(row.get('payment_type') or '-')).classes("text-xs sx-muted")
                                    savex_ui.metric_row("Amount", _money(row.get('amount')), strong=True)
                                    savex_ui.metric_row("Next due", str(row.get('active_due_date') or '-'))
                                    savex_ui.metric_row("Frequency", str(row.get('frequency') or '-'))
                                    ui.label(due_status).classes("text-xs sx-muted")
                                    with ui.row().classes("gap-2"):
                                        ui.button("Paid", on_click=lambda i=row['id']: _paid_and_refresh(i)).props("outline no-caps")
                                        ui.button("Delete", on_click=lambda i=row['id']: _delete_and_refresh('necessary_payments', i)).props("outline no-caps").style(f"color:{DANGER_COLOR};")
                        else:
                            savex_ui.empty_state("No payment records yet", "Add your bills, subscriptions, rent, and loan payments from the Payments tab.", "payments")

                    with savex_ui.section_container("Budget watch", "Current month limits."):
                        if budgets:
                            for row in budgets:
                                spent = safe_float(row.get("spent"))
                                limit_value = safe_float(row.get("monthly_limit"))
                                used = 0 if limit_value <= 0 else min((spent / limit_value) * 100, 100)
                                with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                    with ui.row().classes("items-center justify-between w-full"):
                                        ui.label(row.get("category", "-")).classes("text-sm font-bold")
                                        ui.label(f"{used:.0f}% used").classes("text-xs sx-muted")
                                    ui.linear_progress(value=used / 100).props("rounded stripe")
                                    with ui.row().classes("items-center justify-between w-full"):
                                        ui.label(f"{_money(spent)} of {_money(limit_value)}").classes("text-xs sx-muted")
                        else:
                            savex_ui.empty_state("No budgets yet", "Set a monthly budget for important categories.", "flag")

                    with savex_ui.section_container("Savings goals", "Track the goals you are currently building."):
                        with ui.row().classes("items-center justify-end w-full"):
                            ui.button("Add New Goal", icon="add", on_click=lambda: _open_goal_editor()).props("outline no-caps")
                        if goals:
                            for row in goals[:6]:
                                target = safe_float(row.get("target_amount"))
                                current = safe_float(row.get("current_amount"))
                                monthly_target = safe_float(row.get("monthly_target"))
                                progress = 0 if target <= 0 else min(current / target, 1)
                                with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                    with ui.row().classes("items-center justify-between w-full"):
                                        ui.label(str(row.get("goal_name") or '-')).classes("text-sm font-bold")
                                        ui.label(str(row.get("priority") or '-')).classes("text-xs sx-muted")
                                    ui.linear_progress(value=progress).props("rounded")
                                    savex_ui.metric_row("Saved", _money(current))
                                    savex_ui.metric_row("Target", _money(target))
                                    savex_ui.metric_row("Monthly contribution", _money(monthly_target))
                                    with ui.row().classes("gap-2 justify-end w-full"):
                                        ui.button("Edit", icon="edit", on_click=lambda g=row: _open_goal_editor(g)).props("outline no-caps")
                                        ui.button("Delete", icon="delete", on_click=lambda i=row["id"]: _delete_and_refresh("savings_goals", i)).props("outline no-caps").style(f"color:{DANGER_COLOR};")
                        else:
                            savex_ui.empty_state("No savings goals yet", "Add a savings goal to track progress.", "savings")

    def _submit(result: tuple[bool, str]) -> None:
        ok, msg = result
        ui.notify(msg, type="positive" if ok else "negative")
        if ok:
            refresh()

    def _delete_and_refresh(table_name: str, row_id: int) -> None:
        _delete_row(table_name, row_id)
        ui.notify("Record deleted.", type="positive")
        refresh()

    def _paid_and_refresh(row_id: int) -> None:
        _mark_payment_paid(row_id)
        ui.notify("Payment marked successfully.", type="positive")
        refresh()

    def _open_goal_editor(goal: dict | None = None) -> None:
        goal = goal or {}
        with ui.dialog() as dialog, ui.card().classes("w-full max-w-2xl gap-4"):
            ui.label("Update Savings Goal" if goal else "Add Savings Goal").classes("text-lg font-bold")
            with ui.element("div").classes("sx-two-col-even"):
                goal_name = savex_ui.themed_input("Goal Name", value=str(goal.get("goal_name") or ""), placeholder="Emergency Fund / Laptop")
                target_amount = savex_ui.themed_input("Target Amount", value=str(goal.get("target_amount") or ""), placeholder="0.00")
                current_amount = savex_ui.themed_input("Current Amount", value=str(goal.get("current_amount") or ""), placeholder="0.00")
                monthly_target = savex_ui.themed_input("Monthly Contribution", value=str(goal.get("monthly_target") or ""), placeholder="0.00")
                priority = savex_ui.themed_select(GOAL_PRIORITIES, value=str(goal.get("priority") or "Medium"), label="Priority")
                target_date = savex_ui.themed_input("Target Date", value=str(goal.get("target_date") or "")).props("type=date")
            with ui.row().classes("gap-2 justify-end w-full"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
                ui.button(
                    "Save Goal",
                    on_click=lambda: (
                        _submit(
                            _save_goal(
                                user_id,
                                goal_name.value,
                                target_amount.value,
                                current_amount.value,
                                monthly_target.value,
                                priority.value,
                                target_date.value,
                                goal.get("id"),
                            )
                        ),
                        dialog.close(),
                    ),
                ).props("unelevated no-caps")
        dialog.open()

    refresh()
