from __future__ import annotations

from typing import Optional

from nicegui import ui

from database import execute_query, fetch_all
from utils import (
    calculate_monthly_cashflow,
    calculate_net_worth,
    calculate_savings_ratio,
    first_name,
    format_currency,
    format_percent,
    get_total_deposits,
    get_total_expenses,
    get_total_government_investments,
    get_total_income,
    get_total_loans,
    get_total_savings,
)

try:
    from utils import calculate_available_monthly_cashflow  # type: ignore
except Exception:
    calculate_available_monthly_cashflow = None

try:
    from gemini_client import (
        gemini_available,
        gemini_status_message,
        get_financial_advice,
    )
except Exception:
    def gemini_available() -> bool:
        return False

    def gemini_status_message() -> str:
        return "Gemini is unavailable."

    def get_financial_advice(user_context: dict, question: str) -> str:
        return ""


ROUTE_GUIDE = {
    "home": "/dashboard/home",
    "finance": "/dashboard/finance",
    "loan": "/dashboard/loan",
    "deposit": "/dashboard/deposit",
    "government": "/dashboard/government",
    "cse": "/dashboard/cse",
    "profile": "/dashboard/profile",
}


def build_chatbot_widget(current_user: dict) -> None:
    _inject_styles()
    chat_column: Optional[ui.column] = None
    status_label: Optional[ui.label] = None

    def available_cashflow_value() -> float:
        try:
            if callable(calculate_available_monthly_cashflow):
                return float(calculate_available_monthly_cashflow(current_user["id"]))
        except Exception:
            pass
        return float(calculate_monthly_cashflow(current_user["id"]))

    def user_context() -> dict:
        return {
            "net_worth": format_currency(calculate_net_worth(current_user["id"])),
            "income": format_currency(get_total_income(current_user["id"])),
            "expenses": format_currency(get_total_expenses(current_user["id"])),
            "savings": format_currency(get_total_savings(current_user["id"])),
            "loans": format_currency(get_total_loans(current_user["id"])),
            "deposits": format_currency(get_total_deposits(current_user["id"])),
            "government": format_currency(get_total_government_investments(current_user["id"])),
            "cash_flow": format_currency(calculate_monthly_cashflow(current_user["id"])),
            "available_cash_flow": format_currency(available_cashflow_value()),
            "savings_ratio": format_percent(calculate_savings_ratio(current_user["id"])),
        }

    def append(role: str, message: str, save: bool = True) -> None:
        nonlocal chat_column
        clean = (message or "").strip()
        if not clean:
            return
        if save:
            execute_query(
                "INSERT INTO chat_history (user_id, role, message, context) VALUES (?, ?, ?, ?)",
                (current_user["id"], role, clean, "chatbot_widget"),
            )
        if chat_column is not None:
            with chat_column:
                _bubble(role, clean)

    def reload_history() -> None:
        nonlocal chat_column
        if chat_column is None:
            return
        chat_column.clear()
        rows = fetch_all(
            """
            SELECT role, message
            FROM chat_history
            WHERE user_id = ? AND context = 'chatbot_widget'
            ORDER BY id DESC
            LIMIT 18
            """,
            (current_user["id"],),
        ) or []
        if not rows:
            hello = (
                f"Hello {first_name(current_user['full_name'])}! I can help with SaveX navigation, "
                f"your finance summary, and Gemini-based advice when available."
            )
            append("assistant", hello, save=False)
            return
        for row in reversed(rows):
            with chat_column:
                _bubble(row["role"], row["message"])

    def _navigation_answer(q: str) -> str | None:
        if not any(token in q for token in ("where", "how", "navigate", "open", "go to")):
            return None
        if "loan" in q:
            return "Open Loan Dashboard from the left sidebar to check borrowing ability, EMI forecast, institution fit, and saved loans."
        if "deposit" in q or "saving" in q:
            return "Open Deposit Dashboard to compare deposit options, check suitability, and manage saved investment products."
        if "government" in q or "treasury" in q:
            return "Open Government Dashboard to review treasury-style options and your low-risk investment ability."
        if "cse" in q or "report" in q or "pdf" in q:
            return "Open CSE Dashboard to upload company report PDFs, analyze them, and ask report questions."
        if "profile" in q or "plan" in q or "subscription" in q:
            return "Open Profile Dashboard to update personal settings and review your trial or paid plan."
        if "finance" in q or "income" in q or "expense" in q or "budget" in q:
            return "Open Finance Dashboard to add income, expenses, payments, and savings goals."
        if "home" in q or "reminder" in q:
            return "Open Home Dashboard to see your summary, personal reminders, and quick actions."
        return None

    def _local_finance_answer(question: str) -> str:
        q = (question or "").lower()
        ctx = user_context()

        nav = _navigation_answer(q)
        if nav:
            return nav

        if "gemini" in q or "ai" in q or "key" in q:
            return gemini_status_message()
        if "net worth" in q:
            return f"Your current net worth is about {ctx['net_worth']}."
        if "income" in q and "expense" not in q:
            return f"Your total income is {ctx['income']}."
        if "expense" in q:
            return f"Your total expenses are {ctx['expenses']}."
        if "available cash" in q or "usable cash" in q:
            return f"Your available monthly cash flow is {ctx['available_cash_flow']}."
        if "cash flow" in q or "cashflow" in q:
            return f"Your current monthly cash flow is {ctx['cash_flow']}."
        if "saving ratio" in q or "savings ratio" in q:
            return f"Your savings ratio is {ctx['savings_ratio']}."
        if "saving" in q:
            return f"Your savings are {ctx['savings']}. Deposits are {ctx['deposits']}, and government investments are {ctx['government']}."
        if "loan" in q:
            return f"Your total loans are {ctx['loans']}."
        if "deposit" in q:
            return f"Your total deposits are {ctx['deposits']}."
        if "government investment" in q or "treasury" in q:
            return f"Your total government investments are {ctx['government']}."
        if "trial" in q or "subscription" in q or "plan" in q:
            return "Every new user gets a 30-day free trial. Check Profile Dashboard for plan details."
        if "what can you do" in q or "help" in q:
            return (
                "I can help with system navigation, finance summary questions, reminders, loans, savings, deposits, "
                "government investments, and Gemini-backed advice when the key is working."
            )
        return "Ask me about navigation, cash flow, loans, savings, deposits, government investing, or Gemini status."

    def answer(question: str) -> str:
        local = _local_finance_answer(question)
        if gemini_available():
            try:
                advice = get_financial_advice(user_context(), question)
                if advice and advice.strip() and "couldn't get a gemini answer" not in advice.lower():
                    return advice.strip()
            except Exception:
                pass
        return f"{local}\n\nAI status: {gemini_status_message()}"

    def send_message() -> None:
        text = (message_input.value or "").strip()
        if not text:
            return
        append("user", text, save=True)
        message_input.value = ""
        message_input.update()
        append("assistant", answer(text), save=True)

    with ui.dialog().props("persistent") as dialog:
        with ui.card().classes("savex-chat-card-wide"):
            with ui.row().classes("items-center justify-between w-full"):
                with ui.row().classes("items-center gap-3"):
                    with ui.element("div").classes("savex-chat-avatar"):
                        ui.icon("smart_toy").classes("text-white text-lg")
                    with ui.column().classes("gap-0"):
                        ui.label("SaveX Assistant").classes("text-base font-extrabold")
                        status_label = ui.label(gemini_status_message()).classes("text-xs text-slate-400")
                ui.button(icon="close", on_click=dialog.close).props("flat round dense")

            with ui.row().classes("w-full gap-2 flex-wrap"):
                _chip("Gemini status", lambda: _quick("What is Gemini status?"))
                _chip("My net worth", lambda: _quick("What is my net worth?"))
                _chip("Available cash flow", lambda: _quick("What is my available cash flow?"))
                _chip("Open finance dashboard", lambda: _quick("How do I open finance dashboard?"))
                _chip("Subscription plan", lambda: _quick("Explain my subscription plan"))

            with ui.column().classes("savex-chat-scroll w-full").style("height: 360px; overflow-y: auto; padding-right: 4px;") as chat_column:
                pass

            with ui.row().classes("items-end gap-2 w-full"):
                message_input = ui.textarea(label="Ask SaveX", placeholder="Ask about navigation, finance, or Gemini status...").props("autogrow outlined dense").classes("w-full")
                ui.button(icon="send", on_click=send_message).classes("savex-chat-send")

        def _quick(prompt: str) -> None:
            append("user", prompt, save=True)
            append("assistant", answer(prompt), save=True)

        reload_history()

    with ui.element("div").classes("savex-chat-float-wrap"):
        with ui.button(on_click=lambda: dialog.open()).classes("savex-chat-float-btn").props("round"):
            ui.icon("smart_toy").classes("text-white text-xl")
        with ui.element("div").classes("savex-chat-float-label"):
            ui.label("Ask SaveX").classes("text-white text-sm font-semibold")


def _chip(text: str, on_click) -> None:
    ui.button(text, on_click=on_click).props("outline no-caps dense")


def _bubble(role: str, message: str) -> None:
    mine = role == "user"
    align = "items-end" if mine else "items-start"
    bg = "#1E88E5" if mine else "#162338"
    with ui.column().classes(f"w-full {align} gap-1"):
        with ui.element("div").style(
            f"max-width:85%; padding:10px 12px; border-radius:14px; background:{bg}; color:white; white-space:pre-wrap;"
        ):
            ui.label(message).classes("text-sm").style("color:white; white-space:pre-wrap;")


def _inject_styles() -> None:
    ui.add_head_html(
        """
        <style>
        .savex-chat-card-wide {
            width: min(96vw, 720px);
            max-width: 720px;
            border-radius: 18px;
        }
        .savex-chat-avatar {
            width: 38px;
            height: 38px;
            border-radius: 12px;
            display:flex;
            align-items:center;
            justify-content:center;
            background: linear-gradient(135deg, #6D5DF6, #00C2FF);
        }
        .savex-chat-send {
            background: linear-gradient(135deg, #6D5DF6, #00C2FF);
            color: white;
            border-radius: 12px;
        }
        .savex-chat-float-wrap {
            position: fixed;
            right: 24px;
            bottom: 24px;
            z-index: 1200;
            display: flex;
            flex-direction: column;
            align-items: end;
            gap: 8px;
        }
        .savex-chat-float-btn {
            width: 74px;
            height: 74px;
            border-radius: 999px;
            background: linear-gradient(135deg, #6D5DF6, #00C2FF);
            box-shadow: 0 16px 32px rgba(47,95,208,0.30);
        }
        .savex-chat-float-label {
            padding: 8px 12px;
            border-radius: 999px;
            background: rgba(7,16,31,0.92);
        }
        </style>
        """,
        shared=True,
    )
