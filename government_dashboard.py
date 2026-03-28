from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from typing import Any

import requests
from nicegui import app, ui

import ui as savex_ui
import utils as savex_utils
from database import execute_query, fetch_all, fetch_one, get_connection
from utils import DANGER_COLOR, format_currency, safe_float, safe_int

CHAT_KEY = "savex_government_dashboard_chat_v3"
CACHE_FILE = "data/government_market_cache.json"
CACHE_TTL = 1800
REQUEST_TIMEOUT = 15


def _ensure_table() -> None:
    execute_query(
        """
        CREATE TABLE IF NOT EXISTS government_investments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            investment_type TEXT NOT NULL DEFAULT '',
            principal_amount REAL NOT NULL DEFAULT 0,
            annual_rate REAL NOT NULL DEFAULT 0,
            tenure_months INTEGER NOT NULL DEFAULT 0,
            expected_value REAL NOT NULL DEFAULT 0,
            source_name TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    required = {
        "investment_type": "TEXT NOT NULL DEFAULT ''",
        "principal_amount": "REAL NOT NULL DEFAULT 0",
        "annual_rate": "REAL NOT NULL DEFAULT 0",
        "tenure_months": "INTEGER NOT NULL DEFAULT 0",
        "expected_value": "REAL NOT NULL DEFAULT 0",
        "source_name": "TEXT DEFAULT ''",
        "notes": "TEXT DEFAULT ''",
        "updated_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
    }
    with get_connection() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(government_investments)").fetchall()}
        for name, col_sql in required.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE government_investments ADD COLUMN {name} {col_sql}")
        conn.commit()


def _chat_state() -> list[dict]:
    raw = app.storage.user.get(CHAT_KEY)
    return raw if isinstance(raw, list) else []


def _set_chat_state(messages: list[dict]) -> None:
    app.storage.user[CHAT_KEY] = messages[-20:]


def _month_key(months_back: int = 0) -> str:
    d = date.today().replace(day=1)
    year = d.year
    month = d.month - months_back
    while month <= 0:
        month += 12
        year -= 1
    return f"{year:04d}-{month:02d}"


def _avg_recent_income(user_id: int, months: int = 3) -> float:
    total = 0.0
    for i in range(months):
        row = fetch_one(
            "SELECT COALESCE(SUM(amount),0) AS total FROM income WHERE user_id = ? AND substr(received_date,1,7)=?",
            (safe_int(user_id), _month_key(i)),
        ) or {}
        total += safe_float(row.get("total"))
    return total / max(months, 1)


def _avg_recent_expenses(user_id: int, months: int = 3) -> float:
    total = 0.0
    for i in range(months):
        row = fetch_one(
            "SELECT COALESCE(SUM(amount),0) AS total FROM expenses WHERE user_id = ? AND substr(expense_date,1,7)=?",
            (safe_int(user_id), _month_key(i)),
        ) or {}
        total += safe_float(row.get("total"))
    return total / max(months, 1)


def _has_meaningful_data(user_id: int) -> bool:
    fn = getattr(savex_utils, "has_meaningful_financial_data", None)
    if callable(fn):
        try:
            return bool(fn(user_id))
        except Exception:
            pass
    checks = [_avg_recent_income(user_id, 3), _avg_recent_expenses(user_id, 3)]
    return any(safe_float(v) > 0 for v in checks)


def _available_cashflow(user_id: int) -> float:
    fn = getattr(savex_utils, "calculate_available_monthly_cashflow", None)
    if callable(fn):
        try:
            return safe_float(fn(user_id))
        except Exception:
            pass
    return max(_avg_recent_income(user_id, 3) - _avg_recent_expenses(user_id, 3), 0.0)


def _financial_profile(user_id: int) -> dict[str, float]:
    avg_income = _avg_recent_income(user_id, 3)
    avg_expenses = _avg_recent_expenses(user_id, 3)
    loans = fetch_one("SELECT COALESCE(SUM(emi_amount),0) AS total FROM loans WHERE user_id = ?", (safe_int(user_id),)) or {}
    savings = fetch_one("SELECT COALESCE(SUM(current_amount),0) AS total FROM savings_goals WHERE user_id = ?", (safe_int(user_id),)) or {}
    deposits = fetch_one("SELECT COALESCE(SUM(principal),0) AS total FROM deposits WHERE user_id = ?", (safe_int(user_id),)) or {}
    gov = fetch_one("SELECT COALESCE(SUM(principal_amount),0) AS total FROM government_investments WHERE user_id = ?", (safe_int(user_id),)) or {}

    available = _available_cashflow(user_id)
    loan_emi_total = safe_float(loans.get("total"))
    current_capacity = max(available * 0.60, 0.0)
    future_capacity = max((avg_income * 1.04) - (avg_expenses * 1.06) - loan_emi_total, 0.0) * 0.60
    reserve = safe_float(savings.get("total")) + safe_float(deposits.get("total")) + safe_float(gov.get("total"))

    score = 0.0
    if _has_meaningful_data(user_id):
        if available > 0:
            score += 45
        elif avg_income > 0:
            score += 15
        if reserve >= avg_expenses * 3 and avg_expenses > 0:
            score += 30
        elif reserve > 0:
            score += 15
        if future_capacity > 0:
            score += 25
        elif current_capacity > 0:
            score += 10

    score = min(max(score, 0.0), 100.0)
    return {
        "avg_income": avg_income,
        "avg_expenses": avg_expenses,
        "available_cashflow": available,
        "current_capacity": current_capacity,
        "future_capacity": future_capacity,
        "reserve": reserve,
        "score": score,
    }


def _save_cache(data: dict) -> None:
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({"timestamp": datetime.now().timestamp(), "data": data}, f)
    except Exception:
        pass


def _load_cache() -> dict:
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if datetime.now().timestamp() - payload.get("timestamp", 0) <= CACHE_TTL:
                return payload.get("data", {})
        except Exception:
            return {}
    return {}


def _fetch_html(url: str) -> str:
    response = requests.get(url, timeout=REQUEST_TIMEOUT, headers={"User-Agent": "Mozilla/5.0 SaveX/1.0", "Accept-Language": "en-US,en;q=0.9"})
    response.raise_for_status()
    return response.text


def _clean_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("&nbsp;", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _extract_number(text: str, label: str) -> float | None:
    pats = [rf"{re.escape(label)}\s*[:\-]?\s*([0-9]+\.?[0-9]*)", rf"{re.escape(label)}.*?([0-9]+\.?[0-9]*)"]
    for pat in pats:
        m = re.search(pat, text, flags=re.IGNORECASE | re.DOTALL)
        if m:
            try:
                return float(m.group(1))
            except Exception:
                continue
    return None


def _get_market_view() -> dict[str, Any]:
    cache = _load_cache()
    if "government_market" in cache:
        return cache["government_market"]
    result = {"policy_rates": {}, "auction_headlines": [], "products": [], "error": "", "fetched_at": datetime.now().strftime("%d %b %Y %I:%M %p")}
    errors = []
    sdfr = None
    try:
        url = "https://www.cbsl.gov.lk/en/rates-and-indicators/policy-rates"
        text = _clean_text(_fetch_html(url))
        sdfr = _extract_number(text, "Standing Deposit Facility Rate (SDFR)") or _extract_number(text, "SDFR")
        slfr = _extract_number(text, "Standing Lending Facility Rate (SLFR)") or _extract_number(text, "SLFR")
        if sdfr is not None:
            result["policy_rates"]["SDFR"] = sdfr
            result["products"].append({"name": "Treasury Bill 3M", "rate": sdfr, "tenure_months": 3})
            result["products"].append({"name": "Treasury Bill 6M", "rate": round(sdfr + 0.15, 2), "tenure_months": 6})
            result["products"].append({"name": "Treasury Bill 12M", "rate": round(sdfr + 0.35, 2), "tenure_months": 12})
            result["products"].append({"name": "Treasury Bond 2Y", "rate": round(sdfr + 0.85, 2), "tenure_months": 24})
            result["products"].append({"name": "Treasury Bond 5Y", "rate": round(sdfr + 1.30, 2), "tenure_months": 60})
        if slfr is not None:
            result["policy_rates"]["SLFR"] = slfr
    except Exception as ex:
        errors.append(f"policy-rates: {ex}")
    try:
        url = "https://www.cbsl.gov.lk/en/press/press-releases/government-securities"
        text = _clean_text(_fetch_html(url))
        headlines = re.findall(r"(\d{2}\.\d{2}\.\d{4}\s+(?:Treasury Bill|Treasury Bond)[A-Za-z0-9 /()\-]+)", text)
        result["auction_headlines"] = headlines[:6]
    except Exception as ex:
        errors.append(f"govt-securities: {ex}")
    result["error"] = " | ".join(errors)
    cache["government_market"] = result
    _save_cache(cache)
    return result


def _rank_products(profile: dict[str, float], products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ranked = []
    for item in products:
        stability = 95.0 if item["tenure_months"] <= 12 else 82.0 if profile["current_capacity"] > 0 else 60.0
        return_score = min(item["rate"] * 8, 100.0)
        capacity = 95.0 if profile["current_capacity"] > 0 else 35.0
        fit = round((stability * 0.40) + (return_score * 0.30) + (capacity * 0.30), 2)
        ranked.append({**item, "fit_score": fit})
    return sorted(ranked, key=lambda x: (-x["fit_score"], x["tenure_months"]))


def _rows(user_id: int) -> list[dict]:
    return fetch_all(
        """
        SELECT id, investment_type, principal_amount, annual_rate, tenure_months, expected_value, source_name, notes
        FROM government_investments
        WHERE user_id = ?
        ORDER BY updated_at DESC, id DESC
        """,
        (safe_int(user_id),),
    ) or []


def _totals(user_id: int) -> dict[str, float]:
    row = fetch_one("SELECT COALESCE(SUM(principal_amount),0) AS principal_total, COALESCE(SUM(expected_value),0) AS expected_total FROM government_investments WHERE user_id = ?", (safe_int(user_id),)) or {}
    return {"principal": safe_float(row.get("principal_total")), "expected": safe_float(row.get("expected_total"))}


def _future_value(principal: float, annual_rate: float, months: int) -> float:
    if principal <= 0 or months <= 0:
        return principal
    return principal * ((1 + (annual_rate / 100) / 12) ** months)


def _save_investment(user_id: int, investment_type: str, principal: Any, annual_rate: Any, tenure_months: Any, source_name: str, notes: str) -> tuple[bool, str]:
    p = safe_float(principal)
    r = safe_float(annual_rate)
    m = safe_int(tenure_months)
    if not investment_type:
        return False, "Government investment type is required."
    if p <= 0:
        return False, "Principal amount must be greater than zero."
    if m <= 0:
        return False, "Tenure must be greater than zero."
    expected = _future_value(p, r, m)
    execute_query(
        """
        INSERT INTO government_investments (user_id, investment_type, principal_amount, annual_rate, tenure_months, expected_value, source_name, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (safe_int(user_id), investment_type, p, r, m, expected, source_name or "", notes or ""),
    )
    return True, "Government investment saved successfully."


def _delete_row(row_id: int) -> None:
    execute_query("DELETE FROM government_investments WHERE id = ?", (safe_int(row_id),))


def _assistant_answer(question: str, profile: dict[str, float], ranked: list[dict[str, Any]], market: dict[str, Any], totals: dict[str, float]) -> str:
    q = (question or "").lower()
    if "best" in q and ("bill" in q or "bond" in q or "government" in q):
        if ranked:
            top = ranked[0]
            return f'The best current low-risk fit is {top["name"]} around {top["rate"]:.2f}% with fit score {top["fit_score"]:.0f}/100.'
        return "No ranked government products are available right now."
    if "policy" in q or "sdfr" in q or "slfr" in q:
        pr = market.get("policy_rates", {})
        return f'CBSL policy rates show SDFR {pr.get("SDFR", "Unavailable")}% and SLFR {pr.get("SLFR", "Unavailable")}%.'
    if "future" in q or "forecast" in q:
        return f'Your future low-risk investing ability is estimated at about {format_currency(profile["future_capacity"])} per month.'
    if "headline" in q or "auction" in q:
        heads = market.get("auction_headlines", [])
        if heads:
            return "Latest government-securities headlines include: " + " | ".join(heads[:3])
        return "No current auction headlines were loaded."
    return f'Your current low-risk investing ability is about {format_currency(profile["current_capacity"])} per month, and saved government-investment principal totals {format_currency(totals["principal"])}.'


def render_government_dashboard(current_user: dict) -> None:
    _ensure_table()
    user_id = safe_int(current_user["id"])
    container = ui.column().classes("w-full gap-4")

    def refresh() -> None:
        profile = _financial_profile(user_id)
        market = _get_market_view()
        ranked = _rank_products(profile, market.get("products", []))
        rows = _rows(user_id)
        totals = _totals(user_id)
        policy = market.get("policy_rates", {})
        container.clear()

        with container:
            with ui.element("div").classes("sx-kpi-grid"):
                savex_ui.stat_card("Low-Risk Ability Now", format_currency(profile["current_capacity"]), "Current low-risk investing ability", "shield")
                savex_ui.stat_card("12M Low-Risk Forecast", format_currency(profile["future_capacity"]), "Future low-risk investing ability", "trending_up")
                savex_ui.stat_card("SDFR", f'{policy.get("SDFR", "Unavailable")}% ' if policy.get("SDFR") is not None else "Unavailable", "CBSL policy rate", "account_balance")
                savex_ui.stat_card("Safety Score", f'{profile["score"]:.0f}/100', "Government-investment suitability", "score")

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Current and future government investing ability", "Uses your actual saved financial data for low-risk allocation planning."):
                    savex_ui.metric_row("Average monthly income", format_currency(profile["avg_income"]), strong=True)
                    savex_ui.metric_row("Average monthly expenses", format_currency(profile["avg_expenses"]))
                    savex_ui.metric_row("Available monthly cashflow", format_currency(profile["available_cashflow"]))
                    savex_ui.metric_row("Current low-risk capacity", format_currency(profile["current_capacity"]))
                    savex_ui.metric_row("12-month low-risk forecast", format_currency(profile["future_capacity"]))
                    savex_ui.metric_row("Current reserve", format_currency(profile["reserve"]))
                    savex_ui.insight_card("Government-market insight", "This page focuses on lower-risk treasury-style allocation and uses policy-rate data from CBSL when reachable.", "lightbulb")

                with savex_ui.section_container("Best government-market fit", "Ranks treasury-style options against your low-risk ability."):
                    if ranked:
                        for idx, item in enumerate(ranked[:5], start=1):
                            with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                with ui.row().classes("items-center justify-between w-full"):
                                    ui.label(f'#{idx} {item["name"]}').classes("text-sm font-bold")
                                    savex_ui.info_pill(f'{item["fit_score"]:.0f}/100', "success" if idx == 1 else "info")
                                savex_ui.metric_row("Indicative rate", f'{item["rate"]:.2f}%')
                                savex_ui.metric_row("Tenure", f'{item["tenure_months"]} months')
                    else:
                        savex_ui.empty_state("No government products", market.get("error") or "Could not load government-market products.", "report_problem")
                    ui.label(f'Fetched: {market.get("fetched_at", "-")}').classes("text-xs sx-muted")

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("CBSL market view and planner", "Live CBSL-linked data and treasury-style planner."):
                    headlines = market.get("auction_headlines", [])
                    if headlines:
                        for line in headlines[:5]:
                            ui.label(f"• {line}").classes("text-sm")
                    else:
                        ui.label("No current auction headlines were parsed.").classes("text-sm sx-muted")
                    if market.get("error"):
                        ui.label(market["error"]).classes("text-xs sx-muted")

                    options = {f'{i["name"]}|{i["rate"]}|{i["tenure_months"]}': i["name"] for i in market.get("products", [])} or {"Treasury Bill 12M|9.0|12": "Treasury Bill 12M"}
                    selected = savex_ui.themed_select(options, value=next(iter(options)), label="Government Product")
                    principal = savex_ui.themed_input("Principal Amount", placeholder="0.00")
                    source_name = savex_ui.themed_input("Source Name", value="CBSL")
                    notes = savex_ui.themed_textarea("Notes", placeholder="Optional note")

                    def save_selected() -> None:
                        name, rate, months = selected.value.split("|", 2)
                        ok, msg = _save_investment(user_id, name, principal.value, rate, months, source_name.value, notes.value)
                        ui.notify(msg, type="positive" if ok else "negative")
                        if ok:
                            refresh()

                    savex_ui.quick_action_button("Save Government Investment", "save", save_selected)

                with savex_ui.section_container("Saved government investments", "Track treasury-style positions practically."):
                    if rows:
                        for row in rows:
                            with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                with ui.row().classes("items-center justify-between w-full"):
                                    ui.label(f'{row["investment_type"]} · {row["source_name"]}').classes("text-sm font-bold")
                                    ui.button(icon="delete", on_click=lambda i=row["id"]: _delete_and_refresh(i)).props("flat round dense").style(f"color:{DANGER_COLOR}")
                                with ui.element("div").classes("sx-two-col-even"):
                                    savex_ui.metric_row("Principal", format_currency(row.get("principal_amount")), strong=True)
                                    savex_ui.metric_row("Rate", f'{safe_float(row.get("annual_rate")):.2f}%')
                                    savex_ui.metric_row("Tenure", f'{safe_int(row.get("tenure_months"))} months')
                                    savex_ui.metric_row("Expected Value", format_currency(row.get("expected_value")))
                    else:
                        savex_ui.empty_state("No government investments saved", "Use the planner to add treasury-style records.", "shield")

            with savex_ui.section_container("Government-market assistant", "Assistant for low-risk government investing using your current and future ability."):
                history = _chat_state()
                chat_box = ui.column().classes("w-full gap-2")

                def render_chat() -> None:
                    chat_box.clear()
                    with chat_box:
                        if not history:
                            ui.label("Try: What is the best government product now?").classes("text-sm sx-muted")
                            ui.label("Try: What is my future low-risk investing ability?").classes("text-sm sx-muted")
                        else:
                            for item in history[-10:]:
                                mine = item["role"] == "user"
                                with ui.column().classes(f'{"items-end" if mine else "items-start"} w-full gap-1'):
                                    with ui.element("div").style(f'max-width:85%;padding:10px 12px;border-radius:14px;background:{"#6D5DF6" if mine else "#22385E"};color:white;'):
                                        ui.label(item["message"]).style("color:white;white-space:pre-wrap;").classes("text-sm")

                q = savex_ui.themed_textarea("Ask about government-market investing", placeholder="Ask about best treasury product, policy rates, forecast, or current ability...")

                def ask() -> None:
                    question = (q.value or "").strip()
                    if not question:
                        return
                    history.append({"role": "user", "message": question})
                    history.append({"role": "assistant", "message": _assistant_answer(question, profile, ranked, market, totals)})
                    _set_chat_state(history)
                    q.value = ""
                    q.update()
                    render_chat()

                savex_ui.quick_action_button("Ask Government Assistant", "send", ask)
                render_chat()

    def _delete_and_refresh(row_id: int) -> None:
        _delete_row(row_id)
        ui.notify("Government investment deleted.", type="positive")
        refresh()

    refresh()
