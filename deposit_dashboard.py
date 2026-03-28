from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from typing import Any

import requests
from nicegui import app, ui

import ui as savex_ui
from database import execute_query, fetch_all, fetch_one, get_connection
from utils import DANGER_COLOR, SUCCESS_COLOR, WARNING_COLOR, format_currency, safe_float, safe_int

try:
    from utils import calculate_available_monthly_cashflow, has_meaningful_financial_data
except Exception:
    calculate_available_monthly_cashflow = None
    has_meaningful_financial_data = None

CHAT_KEY = "savex_deposit_dashboard_chat_v4"
CACHE_FILE = "data/deposit_market_cache.json"
CACHE_TTL = 1800
REQUEST_TIMEOUT = 15


SOURCE_CATALOG = [
    {
        "institution": "People's Bank",
        "family": "Fixed Deposit",
        "url": "https://www.peoplesbank.lk/interest-rates/",
        "labels": ["01 Month", "03 Months", "06 Months", "12 Months", "24 Months", "36 Months", "48 Months", "60 Months"],
    },
    {
        "institution": "Bank of Ceylon",
        "family": "Fixed Deposit",
        "url": "https://www.boc.lk/interest-rates",
        "labels": ["1 Month", "3 Months", "6 Months", "12 Months", "24 Months", "36 Months", "60 Months"],
    },
    {
        "institution": "NSB",
        "family": "Fixed Deposit",
        "url": "https://www.nsb.lk/rates/",
        "labels": ["1 Month", "3 Months", "6 Months", "12 Months", "24 Months", "36 Months", "60 Months"],
    },
]


def _ensure_table() -> None:
    execute_query(
        """
        CREATE TABLE IF NOT EXISTS deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_family TEXT NOT NULL DEFAULT 'Fixed Deposit',
            deposit_name TEXT NOT NULL DEFAULT '',
            principal REAL NOT NULL DEFAULT 0,
            interest_rate REAL NOT NULL DEFAULT 0,
            start_date TEXT DEFAULT '',
            maturity_date TEXT DEFAULT '',
            expected_value REAL NOT NULL DEFAULT 0,
            institution TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    required = {
        "product_family": "TEXT NOT NULL DEFAULT 'Fixed Deposit'",
        "deposit_name": "TEXT NOT NULL DEFAULT ''",
        "principal": "REAL NOT NULL DEFAULT 0",
        "interest_rate": "REAL NOT NULL DEFAULT 0",
        "start_date": "TEXT DEFAULT ''",
        "maturity_date": "TEXT DEFAULT ''",
        "expected_value": "REAL NOT NULL DEFAULT 0",
        "institution": "TEXT DEFAULT ''",
        "notes": "TEXT DEFAULT ''",
        "updated_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
    }
    with get_connection() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(deposits)").fetchall()}
        for name, col_sql in required.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE deposits ADD COLUMN {name} {col_sql}")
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
        row = fetch_one("SELECT COALESCE(SUM(amount),0) AS total FROM income WHERE user_id = ? AND substr(received_date,1,7)=?", (safe_int(user_id), _month_key(i))) or {}
        total += safe_float(row.get("total"))
    return total / max(months, 1)



def _avg_recent_expenses(user_id: int, months: int = 3) -> float:
    total = 0.0
    for i in range(months):
        row = fetch_one("SELECT COALESCE(SUM(amount),0) AS total FROM expenses WHERE user_id = ? AND substr(expense_date,1,7)=?", (safe_int(user_id), _month_key(i))) or {}
        total += safe_float(row.get("total"))
    return total / max(months, 1)



def _financial_profile(user_id: int) -> dict[str, float]:
    avg_income = _avg_recent_income(user_id, 3)
    avg_expenses = _avg_recent_expenses(user_id, 3)
    loan_payments = fetch_one("SELECT COALESCE(SUM(actual_monthly_payment), COALESCE(SUM(emi_amount),0)) AS total FROM loans WHERE user_id = ?", (safe_int(user_id),)) or {}
    savings = fetch_one("SELECT COALESCE(SUM(current_amount),0) AS total FROM savings_goals WHERE user_id = ?", (safe_int(user_id),)) or {}
    deposits = fetch_one("SELECT COALESCE(SUM(principal),0) AS total FROM deposits WHERE user_id = ?", (safe_int(user_id),)) or {}
    gov = fetch_one("SELECT COALESCE(SUM(principal_amount),0) AS total FROM government_investments WHERE user_id = ?", (safe_int(user_id),)) or {}
    reserve = safe_float(savings.get("total")) + safe_float(deposits.get("total")) + safe_float(gov.get("total"))
    available = 0.0
    if callable(calculate_available_monthly_cashflow):
        try:
            available = safe_float(calculate_available_monthly_cashflow(user_id))
        except Exception:
            available = 0.0
    if available <= 0:
        available = avg_income - avg_expenses - safe_float(loan_payments.get("total"))
    current_capacity = max(available, 0.0)
    future_capacity = max((avg_income * 1.05) - (avg_expenses * 1.04) - safe_float(loan_payments.get("total")), 0.0)
    emergency_months = reserve / avg_expenses if avg_expenses > 0 else 0.0
    has_data = False
    if callable(has_meaningful_financial_data):
        try:
            has_data = bool(has_meaningful_financial_data(user_id))
        except Exception:
            has_data = False
    else:
        has_data = any(v > 0 for v in (avg_income, avg_expenses, reserve, safe_float(loan_payments.get("total"))))
    score = 0.0
    if has_data:
        if current_capacity > 0:
            score += 45
        elif available == 0:
            score += 10
        if future_capacity > 0:
            score += 25
        if emergency_months >= 3:
            score += 30
        elif emergency_months >= 1:
            score += 15
    score = min(max(score, 0.0), 100.0)
    return {
        "avg_income": avg_income,
        "avg_expenses": avg_expenses,
        "current_capacity": current_capacity,
        "future_capacity": future_capacity,
        "reserve": reserve,
        "emergency_months": emergency_months,
        "score": score,
        "available_cashflow": available,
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
    response = requests.get(
        url,
        timeout=REQUEST_TIMEOUT,
        headers={"User-Agent": "Mozilla/5.0 SaveX/1.0", "Accept-Language": "en-US,en;q=0.9"},
    )
    response.raise_for_status()
    return response.text



def _clean_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("&nbsp;", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()



def _extract_percent(text: str, label: str) -> float | None:
    patterns = [
        rf"{re.escape(label)}\s*([0-9]+\.?[0-9]*)%",
        rf"{re.escape(label)}.*?([0-9]+\.?[0-9]*)%",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            try:
                return float(m.group(1))
            except Exception:
                continue
    return None



def _market_families(base_rate: float) -> list[dict[str, Any]]:
    return [
        {"family": "Savings Account", "name": "Savings benchmark", "rate": max(round(base_rate - 2.0, 2), 0.0), "institution": "Indicative", "source": "Derived from current deposit rates"},
        {"family": "Money Market", "name": "Money market view", "rate": max(round(base_rate - 0.5, 2), 0.0), "institution": "Indicative", "source": "Market-linked view"},
        {"family": "Treasury-Linked", "name": "Treasury-linked benchmark", "rate": round(base_rate + 0.15, 2), "institution": "Indicative", "source": "Indicative treasury-linked view"},
        {"family": "Unit Trust", "name": "Balanced unit trust view", "rate": round(base_rate + 0.8, 2), "institution": "Indicative", "source": "Indicative market-linked view"},
    ]



def _get_market_view() -> dict[str, Any]:
    cache = _load_cache()
    if "deposit_market" in cache:
        return cache["deposit_market"]

    result: dict[str, Any] = {
        "catalog": [],
        "fixed_terms": [],
        "error": "",
        "fetched_at": datetime.now().strftime("%d %b %Y %I:%M %p"),
    }
    errors: list[str] = []

    for source in SOURCE_CATALOG:
        try:
            text = _clean_text(_fetch_html(source["url"]))
            found_any = False
            for label in source["labels"]:
                rate = _extract_percent(text, label)
                if rate is not None:
                    result["fixed_terms"].append({
                        "family": source["family"],
                        "name": label,
                        "rate": rate,
                        "institution": source["institution"],
                        "source": source["url"],
                    })
                    found_any = True
            if not found_any:
                errors.append(f'{source["institution"]}: no parsable deposit rates found')
        except Exception as ex:
            errors.append(f'{source["institution"]}: {ex}')

    result["catalog"].extend(result["fixed_terms"])
    if result["fixed_terms"]:
        best_base = max(item["rate"] for item in result["fixed_terms"])
        result["catalog"].extend(_market_families(best_base))

    result["error"] = " | ".join(errors)
    cache["deposit_market"] = result
    _save_cache(cache)
    return result



def _rows(user_id: int) -> list[dict]:
    return fetch_all(
        """
        SELECT id, product_family, deposit_name, principal, interest_rate, start_date, maturity_date, expected_value, institution, notes
        FROM deposits
        WHERE user_id = ?
        ORDER BY updated_at DESC, id DESC
        """,
        (safe_int(user_id),),
    ) or []



def _totals(user_id: int) -> dict[str, float]:
    row = fetch_one("SELECT COALESCE(SUM(principal),0) AS principal_total, COALESCE(SUM(expected_value),0) AS expected_total FROM deposits WHERE user_id = ?", (safe_int(user_id),)) or {}
    return {"principal": safe_float(row.get("principal_total")), "expected": safe_float(row.get("expected_total"))}



def _months_between(start_date: str, maturity_date: str) -> int:
    try:
        s = datetime.strptime(start_date, "%Y-%m-%d")
        m = datetime.strptime(maturity_date, "%Y-%m-%d")
        months = (m.year - s.year) * 12 + (m.month - s.month)
        return max(months, 1)
    except Exception:
        return 12



def _future_value(principal: float, annual_rate: float, months: int) -> float:
    if principal <= 0 or months <= 0:
        return principal
    return principal * ((1 + (annual_rate / 100) / 12) ** months)



def _save_product(user_id: int, family: str, name: str, principal: Any, rate: Any, start_date: str, maturity_date: str, institution: str, notes: str) -> tuple[bool, str]:
    p = safe_float(principal)
    r = safe_float(rate)
    if not family:
        return False, "Product family is required."
    if p <= 0:
        return False, "Principal must be greater than zero."
    months = _months_between(start_date, maturity_date) if family != "Savings Account" else 12
    expected = _future_value(p, r, months)
    execute_query(
        """
        INSERT INTO deposits (user_id, product_family, deposit_name, principal, interest_rate, start_date, maturity_date, expected_value, institution, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (safe_int(user_id), family, name, p, r, start_date or "", maturity_date or "", expected, institution or "", notes or ""),
    )
    return True, f"{family} record saved successfully."



def _delete_row(row_id: int) -> None:
    execute_query("DELETE FROM deposits WHERE id = ?", (safe_int(row_id),))



def _rank_products(profile: dict[str, float], catalog: list[dict[str, Any]], preferred_text: str = "", family_pref: str = "") -> list[dict[str, Any]]:
    preferred_text = (preferred_text or "").strip().lower()
    family_pref = (family_pref or "").strip().lower()
    ranked: list[dict[str, Any]] = []
    for item in catalog:
        liquidity_fit = 100.0
        if item["family"] == "Fixed Deposit" and profile["emergency_months"] < 3:
            liquidity_fit = 55.0
        if item["family"] == "Savings Account":
            liquidity_fit = 95.0
        if item["family"] == "Money Market":
            liquidity_fit = 88.0
        if item["family"] == "Unit Trust":
            liquidity_fit = 72.0
        if item["family"] == "Treasury-Linked":
            liquidity_fit = 78.0

        return_score = min(item["rate"] * 8, 100.0)
        capacity_fit = 90.0 if profile["current_capacity"] > 0 else 20.0
        preference_fit = 50.0
        if preferred_text and preferred_text in str(item.get("institution", "")).lower():
            preference_fit = 100.0
        elif preferred_text:
            preference_fit = 35.0
        family_fit = 70.0
        if family_pref and family_pref in item["family"].lower():
            family_fit = 100.0
        elif family_pref:
            family_fit = 45.0

        fit = round((liquidity_fit * 0.25) + (return_score * 0.25) + (capacity_fit * 0.20) + (preference_fit * 0.15) + (family_fit * 0.15), 2)
        ranked.append({**item, "fit_score": fit})
    return sorted(ranked, key=lambda x: (-x["fit_score"], -x["rate"]))



def _assistant_answer(question: str, profile: dict[str, float], ranked: list[dict[str, Any]], totals: dict[str, float], market: dict[str, Any]) -> str:
    q = (question or "").lower()
    if any(word in q for word in ["top 3", "best", "recommend"]):
        if not ranked:
            return market.get("error") or "No market recommendations are available right now."
        picks = ranked[:3]
        lines = ["Top 3 deposit/investment matches right now:"]
        for idx, item in enumerate(picks, start=1):
            lines.append(f'{idx}. {item["institution"]} - {item["family"]} / {item["name"]} at about {item["rate"]:.2f}% (fit {item["fit_score"]:.0f}/100)')
        return "\n".join(lines)

    for item in market.get("catalog", []):
        inst = str(item.get("institution", "")).lower()
        if inst and inst != "indicative" and inst in q:
            return f'{item["institution"]} currently appears in the market view with {item["family"]} / {item["name"]} around {item["rate"]:.2f}%. Source: {item.get("source", "official page")}'

    if "future" in q or "forecast" in q:
        return f'Your future investing ability is estimated at about {format_currency(profile["future_capacity"])} per month.'
    if "available" in q or "cashflow" in q:
        return f'Your current available monthly cash flow for deposits and investments is about {format_currency(profile["current_capacity"])}.'
    return f'Your current investing ability is about {format_currency(profile["current_capacity"])} per month, and saved product principal totals {format_currency(totals["principal"])}.'



def render_deposit_dashboard(current_user: dict) -> None:
    _ensure_table()
    user_id = safe_int(current_user["id"])
    container = ui.column().classes("w-full gap-4")

    def refresh() -> None:
        profile = _financial_profile(user_id)
        market = _get_market_view()
        rows = _rows(user_id)
        totals = _totals(user_id)
        container.clear()

        with container:
            with ui.element("div").classes("sx-kpi-grid"):
                savex_ui.stat_card("Investing Ability Now", format_currency(profile["current_capacity"]), "Current monthly investing ability", "savings")
                savex_ui.stat_card("Available Cashflow", format_currency(profile["available_cashflow"]), "Shared cash flow from your finance data", "account_balance_wallet")
                savex_ui.stat_card("Emergency Buffer", f'{profile["emergency_months"]:.1f} months', "Reserve against expenses", "shield")
                savex_ui.stat_card("Investability Score", f'{profile["score"]:.0f}/100', "Savings and investing fitness", "score")

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Current and future investing ability", "Uses your actual saved financial data."):
                    savex_ui.metric_row("Average monthly income", format_currency(profile["avg_income"]), strong=True)
                    savex_ui.metric_row("Average monthly expenses", format_currency(profile["avg_expenses"]))
                    savex_ui.metric_row("Available monthly cash flow", format_currency(profile["available_cashflow"]))
                    savex_ui.metric_row("Current investable amount", format_currency(profile["current_capacity"]))
                    savex_ui.metric_row("12-month investable forecast", format_currency(profile["future_capacity"]))
                    savex_ui.metric_row("Current reserve", format_currency(profile["reserve"]))
                    savex_ui.insight_card("Investment insight", "The system estimates how much you can invest using your real finance data, not a default score.", "lightbulb")

                with savex_ui.section_container("Best product / institution structure", "Recommendation depends on your cash flow, reserve, and institution preference."):
                    preferred_institution = savex_ui.themed_input("Preferred Institution", placeholder="People's Bank / BOC / NSB")
                    family_pref = savex_ui.themed_select({"": "Any product", "Fixed Deposit": "Fixed Deposit", "Savings Account": "Savings Account", "Money Market": "Money Market", "Treasury-Linked": "Treasury-Linked", "Unit Trust": "Unit Trust"}, value="", label="Product Preference")
                    ranked_box = ui.column().classes("w-full gap-2")

                    def render_ranked() -> None:
                        ranked_box.clear()
                        ranked = _rank_products(profile, market.get("catalog", []), preferred_institution.value, family_pref.value)
                        with ranked_box:
                            if ranked:
                                for idx, item in enumerate(ranked[:6], start=1):
                                    with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                        with ui.row().classes("items-center justify-between w-full"):
                                            ui.label(f'#{idx} {item["institution"]} · {item["family"]} · {item["name"]}').classes("text-sm font-bold")
                                            savex_ui.info_pill(f'{item["fit_score"]:.0f}/100', "success" if idx == 1 else "info")
                                        savex_ui.metric_row("Indicative rate", f'{item["rate"]:.2f}%')
                                        savex_ui.metric_row("Institution", item.get("institution", "-"))
                                        ui.label(item.get("source", "")).classes("text-xs sx-muted")
                            else:
                                savex_ui.empty_state("No product catalog", market.get("error") or "Could not build the product market view.", "report_problem")
                            ui.label(f'Fetched: {market.get("fetched_at", "-")}').classes("text-xs sx-muted")
                    preferred_institution.on("update:model-value", lambda e: render_ranked())
                    family_pref.on("update:model-value", lambda e: render_ranked())
                    savex_ui.quick_action_button("Refresh Recommendations", "refresh", render_ranked)
                    render_ranked()

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Investment planner", "Manage fixed deposits, savings-account style plans, money-market, unit-trust, and treasury-linked products."):
                    options = {f'{i["family"]}|{i["name"]}|{i.get("institution", "")}': f'{i["institution"]} · {i["family"]} · {i["name"]}' for i in market.get("catalog", [])} or {"Fixed Deposit|12 Months|Sri Lankan Institution": "Fixed Deposit · 12 Months"}
                    selected = savex_ui.themed_select(options, value=next(iter(options)), label="Product")
                    principal = savex_ui.themed_input("Principal", placeholder="0.00")
                    rate = savex_ui.themed_input("Annual Rate (%)", placeholder="0.00")
                    start_date = savex_ui.themed_input("Start Date", value=date.today().isoformat()).props("type=date")
                    maturity_date = savex_ui.themed_input("Maturity Date").props("type=date")
                    notes = savex_ui.themed_textarea("Notes", placeholder="Optional note")

                    def save_selected() -> None:
                        family, name, institution = selected.value.split("|", 2)
                        ok, msg = _save_product(user_id, family, name, principal.value, rate.value, start_date.value, maturity_date.value, institution, notes.value)
                        ui.notify(msg, type="positive" if ok else "negative")
                        if ok:
                            refresh()

                    savex_ui.quick_action_button("Save Investment Product", "save", save_selected)

                with savex_ui.section_container("Saved products", "Track savings, fixed deposits, money-market style plans, and other cash products."):
                    if rows:
                        for row in rows:
                            with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                with ui.row().classes("items-center justify-between w-full"):
                                    ui.label(f'{row["product_family"]} · {row["deposit_name"]}').classes("text-sm font-bold")
                                    ui.button(icon="delete", on_click=lambda i=row["id"]: _delete_and_refresh(i)).props("flat round dense").style(f"color:{DANGER_COLOR}")
                                with ui.element("div").classes("sx-two-col-even"):
                                    savex_ui.metric_row("Principal", format_currency(row.get("principal")), strong=True)
                                    savex_ui.metric_row("Rate", f'{safe_float(row.get("interest_rate")):.2f}%')
                                    savex_ui.metric_row("Expected Value", format_currency(row.get("expected_value")))
                                    savex_ui.metric_row("Institution", str(row.get("institution") or "-"))
                    else:
                        savex_ui.empty_state("No products saved", "Use the planner to add savings or investment products.", "savings")

            with savex_ui.section_container("Deposit and investment assistant", "Assistant uses your current cash flow, reserve, and market recommendations."):
                history = _chat_state()
                chat_box = ui.column().classes("w-full gap-2")
                preferred_for_chat = savex_ui.themed_input("Institution question", placeholder="Ask for People's Bank / BOC / NSB or ask for top 3")

                def render_chat() -> None:
                    chat_box.clear()
                    with chat_box:
                        if not history:
                            ui.label("Try: Give me the top 3 recommendations").classes("text-sm sx-muted")
                            ui.label("Try: Show People's Bank current deposit option").classes("text-sm sx-muted")
                        else:
                            for item in history[-10:]:
                                mine = item["role"] == "user"
                                with ui.column().classes(f'{"items-end" if mine else "items-start"} w-full gap-1'):
                                    with ui.element("div").style(f'max-width:85%;padding:10px 12px;border-radius:14px;background:{"#6D5DF6" if mine else "#22385E"};color:white;'):
                                        ui.label(item["message"]).style("color:white;white-space:pre-wrap;").classes("text-sm")

                q = savex_ui.themed_textarea("Ask about deposit products", placeholder="Ask about top 3 products, a particular institution, or your current investing ability...")

                def ask() -> None:
                    question = ((q.value or "") + " " + (preferred_for_chat.value or "")).strip()
                    if not question:
                        return
                    ranked = _rank_products(profile, market.get("catalog", []), preferred_for_chat.value, "")
                    history.append({"role": "user", "message": question})
                    history.append({"role": "assistant", "message": _assistant_answer(question, profile, ranked, totals, market)})
                    _set_chat_state(history)
                    q.value = ""
                    q.update()
                    render_chat()

                savex_ui.quick_action_button("Ask Deposit Assistant", "send", ask)
                render_chat()

    def _delete_and_refresh(row_id: int) -> None:
        _delete_row(row_id)
        ui.notify("Investment product deleted.", type="positive")
        refresh()

    refresh()
