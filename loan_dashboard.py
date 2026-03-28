from __future__ import annotations

import json
import math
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
    from utils import (
        calculate_available_monthly_cashflow,
        calculate_borrowing_power_monthly,
        has_meaningful_financial_data,
    )
except Exception:
    def calculate_available_monthly_cashflow(user_id: int) -> float:
        user_id = safe_int(user_id)
        income = fetch_one("SELECT COALESCE(SUM(amount),0) AS total FROM income WHERE user_id = ?", (user_id,)) or {}
        expenses = fetch_one("SELECT COALESCE(SUM(amount),0) AS total FROM expenses WHERE user_id = ?", (user_id,)) or {}
        return safe_float(income.get("total")) - safe_float(expenses.get("total"))

    def calculate_borrowing_power_monthly(user_id: int) -> float:
        return max(calculate_available_monthly_cashflow(user_id) * 0.50, 0.0)

    def has_meaningful_financial_data(user_id: int) -> bool:
        return abs(calculate_available_monthly_cashflow(user_id)) > 0


CHAT_KEY = "savex_loan_dashboard_chat_v5"
CACHE_FILE = "data/loan_market_cache.json"
CACHE_TTL = 1800
REQUEST_TIMEOUT = 15
DEFAULT_CATEGORIES = {
    "Personal Loan": "Personal Loan",
    "Housing Loan": "Housing Loan",
    "Vehicle Loan": "Vehicle Loan",
    "Education Loan": "Education Loan",
    "Business Loan": "Business Loan",
    "Agriculture / Gurusetha Loan": "Agriculture / Gurusetha Loan",
}

OFFICIAL_MARKET_SOURCES: list[dict[str, Any]] = [
    {
        "institution": "People's Bank",
        "kind": "table_range_page",
        "url": "https://www.peoplesbank.lk/loan_rates/",
        "products": [
            (r"Business Loans", "Business Loan"),
            (r"Residential Housing", "Housing Loan"),
            (r"Personal Loans", "Personal Loan"),
            (r"Vehicle Loans", "Vehicle Loan"),
            (r"Education Loans", "Education Loan"),
            (r"Gurusetha Loan", "Agriculture / Gurusetha Loan"),
        ],
    },
    {
        "institution": "People's Bank",
        "kind": "single_range_page",
        "url": "https://www.peoplesbank.lk/housing-loans/",
        "name": "Housing Loan",
        "pattern": r"Interest rate\s*:\s*([0-9]+\.?[0-9]*)%\s*-\s*([0-9]+\.?[0-9]*)%",
    },
    {
        "institution": "BOC",
        "kind": "single_from_page",
        "url": "https://www.boc.lk/personal-banking/loans/housing-loan/boc-housing-loan-scheme",
        "name": "Housing Loan",
        "pattern": r"Annual Interest Rate from\s*([0-9]+\.?[0-9]*)%",
    },
    {
        "institution": "BOC",
        "kind": "table_fixed_page",
        "url": "https://www.boc.lk/rates-tariff",
        "products": [
            (r"Housing Loans", "Housing Loan"),
        ],
    },
    {
        "institution": "NSB",
        "kind": "table_range_page",
        "url": "https://www.nsb.lk/lending-rates/",
        "products": [
            (r"Housing Loans", "Housing Loan"),
            (r"Individual Group", "Personal Loan"),
            (r"NSB Auto Loan", "Vehicle Loan"),
            (r"NSB Buddhi", "Education Loan"),
        ],
    },
    {
        "institution": "Sampath Bank",
        "kind": "single_min_page",
        "url": "https://www.sampath.lk/personal-banking/loan/personal-loans/Sampath-Samachara?category=personal_banking",
        "name": "Personal Loan",
        "pattern": r"minimum interest of\s*([0-9]+\.?[0-9]*)%",
    },
    {
        "institution": "Sampath Bank",
        "kind": "single_fixed_page",
        "url": "https://www.sampath.lk/personal-banking/loan/refinance/Refinance-Credit-Lines?category=personal_banking",
        "name": "Business Loan",
        "pattern": r"Interest rate of\s*([0-9]+\.?[0-9]*)%\s*p\.a\.",
    },
]

FALLBACK_MARKET_ROWS: list[dict[str, Any]] = [
    {"institution": "People's Bank", "name": "Personal Loan", "min_rate": 12.00, "max_rate": 16.50, "recommended_rate": 14.25, "source": "Indicative fallback dataset"},
    {"institution": "People's Bank", "name": "Housing Loan", "min_rate": 10.50, "max_rate": 14.50, "recommended_rate": 12.50, "source": "Indicative fallback dataset"},
    {"institution": "People's Bank", "name": "Vehicle Loan", "min_rate": 12.25, "max_rate": 15.75, "recommended_rate": 14.00, "source": "Indicative fallback dataset"},
    {"institution": "BOC", "name": "Personal Loan", "min_rate": 12.50, "max_rate": 16.75, "recommended_rate": 14.60, "source": "Indicative fallback dataset"},
    {"institution": "BOC", "name": "Housing Loan", "min_rate": 10.00, "max_rate": 14.00, "recommended_rate": 12.00, "source": "Indicative fallback dataset"},
    {"institution": "BOC", "name": "Vehicle Loan", "min_rate": 12.50, "max_rate": 16.00, "recommended_rate": 14.25, "source": "Indicative fallback dataset"},
    {"institution": "NSB", "name": "Personal Loan", "min_rate": 12.75, "max_rate": 16.50, "recommended_rate": 14.75, "source": "Indicative fallback dataset"},
    {"institution": "NSB", "name": "Housing Loan", "min_rate": 10.75, "max_rate": 14.25, "recommended_rate": 12.50, "source": "Indicative fallback dataset"},
    {"institution": "NSB", "name": "Education Loan", "min_rate": 11.00, "max_rate": 14.50, "recommended_rate": 12.75, "source": "Indicative fallback dataset"},
    {"institution": "Commercial Bank", "name": "Personal Loan", "min_rate": 12.25, "max_rate": 16.25, "recommended_rate": 14.25, "source": "Indicative fallback dataset"},
    {"institution": "Commercial Bank", "name": "Housing Loan", "min_rate": 10.25, "max_rate": 13.75, "recommended_rate": 12.00, "source": "Indicative fallback dataset"},
    {"institution": "Commercial Bank", "name": "Vehicle Loan", "min_rate": 12.25, "max_rate": 15.50, "recommended_rate": 13.90, "source": "Indicative fallback dataset"},
    {"institution": "Sampath Bank", "name": "Personal Loan", "min_rate": 11.75, "max_rate": 15.75, "recommended_rate": 13.75, "source": "Indicative fallback dataset"},
    {"institution": "Sampath Bank", "name": "Housing Loan", "min_rate": 10.25, "max_rate": 13.50, "recommended_rate": 11.85, "source": "Indicative fallback dataset"},
    {"institution": "Sampath Bank", "name": "Business Loan", "min_rate": 8.00, "max_rate": 14.50, "recommended_rate": 11.25, "source": "Indicative fallback dataset"},
    {"institution": "HNB", "name": "Personal Loan", "min_rate": 12.50, "max_rate": 16.50, "recommended_rate": 14.50, "source": "Indicative fallback dataset"},
    {"institution": "HNB", "name": "Housing Loan", "min_rate": 10.50, "max_rate": 14.00, "recommended_rate": 12.25, "source": "Indicative fallback dataset"},
    {"institution": "HNB", "name": "Vehicle Loan", "min_rate": 12.25, "max_rate": 15.75, "recommended_rate": 14.00, "source": "Indicative fallback dataset"},
    {"institution": "DFCC", "name": "Housing Loan", "min_rate": 10.25, "max_rate": 13.75, "recommended_rate": 11.90, "source": "Indicative fallback dataset"},
    {"institution": "Seylan Bank", "name": "Personal Loan", "min_rate": 12.50, "max_rate": 16.50, "recommended_rate": 14.50, "source": "Indicative fallback dataset"},
]



def _ensure_table() -> None:
    execute_query(
        """
        CREATE TABLE IF NOT EXISTS loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            loan_name TEXT NOT NULL DEFAULT '',
            loan_type TEXT NOT NULL DEFAULT '',
            institution TEXT NOT NULL DEFAULT '',
            principal_amount REAL NOT NULL DEFAULT 0,
            annual_rate REAL NOT NULL DEFAULT 0,
            tenure_months INTEGER NOT NULL DEFAULT 0,
            emi_amount REAL NOT NULL DEFAULT 0,
            actual_monthly_payment REAL NOT NULL DEFAULT 0,
            minimum_payment REAL NOT NULL DEFAULT 0,
            outstanding_amount REAL NOT NULL DEFAULT 0,
            due_day INTEGER NOT NULL DEFAULT 1,
            due_date TEXT DEFAULT '',
            next_due_date TEXT DEFAULT '',
            payment_start_date TEXT DEFAULT '',
            payment_end_date TEXT DEFAULT '',
            payment_status TEXT DEFAULT 'active',
            purpose TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    required = {
        "loan_name": "TEXT NOT NULL DEFAULT ''",
        "loan_type": "TEXT NOT NULL DEFAULT ''",
        "institution": "TEXT NOT NULL DEFAULT ''",
        "principal_amount": "REAL NOT NULL DEFAULT 0",
        "annual_rate": "REAL NOT NULL DEFAULT 0",
        "tenure_months": "INTEGER NOT NULL DEFAULT 0",
        "emi_amount": "REAL NOT NULL DEFAULT 0",
        "actual_monthly_payment": "REAL NOT NULL DEFAULT 0",
        "minimum_payment": "REAL NOT NULL DEFAULT 0",
        "outstanding_amount": "REAL NOT NULL DEFAULT 0",
        "due_day": "INTEGER NOT NULL DEFAULT 1",
        "due_date": "TEXT DEFAULT ''",
        "next_due_date": "TEXT DEFAULT ''",
        "payment_start_date": "TEXT DEFAULT ''",
        "payment_end_date": "TEXT DEFAULT ''",
        "payment_status": "TEXT DEFAULT 'active'",
        "purpose": "TEXT DEFAULT ''",
        "notes": "TEXT DEFAULT ''",
        "updated_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
    }
    with get_connection() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(loans)").fetchall()}
        for name, col_sql in required.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE loans ADD COLUMN {name} {col_sql}")
        conn.commit()


def _chat_state() -> list[dict]:
    raw = app.storage.user.get(CHAT_KEY)
    return raw if isinstance(raw, list) else []


def _set_chat_state(messages: list[dict]) -> None:
    app.storage.user[CHAT_KEY] = messages[-20:]


def _parse_date(value: str | None) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except Exception:
        return None


def _months_between(start_value: str | None, end_value: str | None) -> int:
    start = _parse_date(start_value)
    end = _parse_date(end_value)
    if not start or not end or end < start:
        return 0
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day >= start.day:
        months += 1
    return max(months, 1)


def _next_due_from_anchor(start_value: str | None, end_value: str | None) -> str:
    start = _parse_date(start_value)
    if not start:
        return ""
    end = _parse_date(end_value)
    today = date.today()
    cursor = start
    if cursor < today:
        total_months = max((today.year - cursor.year) * 12 + (today.month - cursor.month), 0)
        for i in range(total_months + 2):
            y = cursor.year + ((cursor.month - 1 + i) // 12)
            m = ((cursor.month - 1 + i) % 12) + 1
            d = min(cursor.day, 28)
            candidate = date(y, m, d)
            if candidate >= today:
                cursor = candidate
                break
    if end and cursor > end:
        return ""
    return cursor.isoformat()


def _avg_recent_income(user_id: int, months: int = 3) -> float:
    total = 0.0
    today = date.today()
    for i in range(months):
        y = today.year
        m = today.month - i
        while m <= 0:
            m += 12
            y -= 1
        month_key = f"{y:04d}-{m:02d}"
        row = fetch_one(
            "SELECT COALESCE(SUM(amount),0) AS total FROM income WHERE user_id = ? AND substr(received_date,1,7)=?",
            (safe_int(user_id), month_key),
        ) or {}
        total += safe_float(row.get("total"))
    return total / max(months, 1)


def _avg_recent_expenses(user_id: int, months: int = 3) -> float:
    total = 0.0
    today = date.today()
    for i in range(months):
        y = today.year
        m = today.month - i
        while m <= 0:
            m += 12
            y -= 1
        month_key = f"{y:04d}-{m:02d}"
        row = fetch_one(
            "SELECT COALESCE(SUM(amount),0) AS total FROM expenses WHERE user_id = ? AND substr(expense_date,1,7)=?",
            (safe_int(user_id), month_key),
        ) or {}
        total += safe_float(row.get("total"))
    return total / max(months, 1)


def _saved_rows(user_id: int) -> list[dict]:
    return fetch_all(
        """
        SELECT id, loan_name, loan_type, institution, principal_amount, annual_rate, tenure_months, emi_amount,
               actual_monthly_payment, minimum_payment, outstanding_amount, due_day, due_date, next_due_date,
               payment_start_date, payment_end_date, payment_status, purpose, notes
        FROM loans
        WHERE user_id = ?
        ORDER BY updated_at DESC, id DESC
        """,
        (safe_int(user_id),),
    ) or []


def _loan_totals(user_id: int) -> dict[str, float]:
    row = fetch_one(
        """
        SELECT COALESCE(SUM(principal_amount),0) AS principal_total,
               COALESCE(SUM(outstanding_amount),0) AS outstanding_total,
               COALESCE(SUM(actual_monthly_payment),0) AS payment_total
        FROM loans
        WHERE user_id = ? AND COALESCE(payment_status,'active') != 'closed'
        """,
        (safe_int(user_id),),
    ) or {}
    return {
        "principal": safe_float(row.get("principal_total")),
        "outstanding": safe_float(row.get("outstanding_total")),
        "payment_load": safe_float(row.get("payment_total")),
    }


def _financial_profile(user_id: int) -> dict[str, float]:
    avg_income = _avg_recent_income(user_id, 3)
    avg_expenses = _avg_recent_expenses(user_id, 3)
    loans = _loan_totals(user_id)
    row = fetch_one(
        "SELECT COALESCE(SUM(current_amount),0) AS total FROM savings_goals WHERE user_id = ?",
        (safe_int(user_id),),
    ) or {}
    savings_now = safe_float(row.get("total"))
    available_monthly = calculate_available_monthly_cashflow(user_id)
    existing_payment_load = loans["payment_load"]
    safe_emi_capacity = max(min(calculate_borrowing_power_monthly(user_id), max(available_monthly, 0.0) * 0.85), 0.0)
    safe_borrowing_now = max(safe_emi_capacity * 36, 0.0)
    emergency_months = (savings_now / avg_expenses) if avg_expenses > 0 else 0.0
    dsr = ((existing_payment_load / avg_income) * 100.0) if avg_income > 0 else 0.0
    score = 0.0
    if has_meaningful_financial_data(user_id):
        if available_monthly > 0:
            score += 40
        elif available_monthly == 0:
            score += 10
        if emergency_months >= 3:
            score += 25
        elif emergency_months >= 1:
            score += 10
        if dsr <= 25:
            score += 35
        elif dsr <= 40:
            score += 20
        elif dsr <= 50:
            score += 10
    score = min(max(score, 0.0), 100.0)
    return {
        "avg_income": avg_income,
        "avg_expenses": avg_expenses,
        "net_monthly": available_monthly,
        "active_payment_load": existing_payment_load,
        "emergency_months": emergency_months,
        "safe_emi_capacity": safe_emi_capacity,
        "safe_borrowing_now": safe_borrowing_now,
        "future_emi_capacity": max(safe_emi_capacity * 1.05, 0.0),
        "debt_service_ratio": dsr,
        "score": score,
    }


def _emi(principal: float, annual_rate: float, months: int) -> float:
    if principal <= 0 or months <= 0:
        return 0.0
    monthly = annual_rate / 12 / 100
    if monthly <= 0:
        return principal / months
    factor = (1 + monthly) ** months
    return principal * monthly * factor / (factor - 1)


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


def _category_aliases(label: str) -> list[str]:
    base = (label or "").strip().lower()
    aliases = {
        "housing loan": ["housing loan", "residential housing", "home owner", "home loan"],
        "personal loan": ["personal loan", "individual group", "samachara"],
        "vehicle loan": ["vehicle loan", "auto loan"],
        "education loan": ["education loan", "buddhi", "educational loan"],
        "business loan": ["business loan", "sme", "refinance", "credit line"],
        "agriculture / gurusetha loan": ["gurusetha", "agriculture"],
    }
    return aliases.get(base, [base])


def _matches_category(text: str, target: str) -> bool:
    hay = (text or "").lower()
    return any(alias in hay for alias in _category_aliases(target))


def _rate_item(institution: str, name: str, min_rate: float, max_rate: float, url: str) -> dict[str, Any]:
    lo = min(min_rate, max_rate)
    hi = max(min_rate, max_rate)
    return {
        "institution": institution,
        "name": name,
        "min_rate": round(lo, 2),
        "max_rate": round(hi, 2),
        "recommended_rate": round((lo + hi) / 2, 2),
        "source": url,
    }


def _extract_rate_near_label(text: str, label: str, window: int = 220) -> tuple[float, float] | None:
    pattern = re.compile(label, flags=re.IGNORECASE)
    for match in pattern.finditer(text):
        chunk = text[match.start(): match.start() + window]
        numbers = re.findall(r"([0-9]+\.?[0-9]*)%", chunk)
        if len(numbers) >= 2:
            vals = [float(numbers[0]), float(numbers[1])]
            return min(vals), max(vals)
        if len(numbers) == 1:
            value = float(numbers[0])
            return value, value
    return None


def _parse_market_source(source: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    text = _clean_text(_fetch_html(source["url"]))
    kind = source.get("kind")
    if kind == "table_range_page":
        for raw_label, product_name in source.get("products", []):
            parsed = _extract_rate_near_label(text, raw_label)
            if parsed:
                items.append(_rate_item(source["institution"], product_name, parsed[0], parsed[1], source["url"]))
    elif kind == "single_range_page":
        m = re.search(source["pattern"], text, flags=re.IGNORECASE)
        if m:
            items.append(_rate_item(source["institution"], source["name"], float(m.group(1)), float(m.group(2)), source["url"]))
    elif kind == "single_from_page":
        m = re.search(source["pattern"], text, flags=re.IGNORECASE)
        if m:
            value = float(m.group(1))
            items.append(_rate_item(source["institution"], source["name"], value, value, source["url"]))
    elif kind == "single_min_page":
        m = re.search(source["pattern"], text, flags=re.IGNORECASE)
        if m:
            value = float(m.group(1))
            items.append(_rate_item(source["institution"], source["name"], value, value, source["url"]))
    elif kind == "single_fixed_page":
        m = re.search(source["pattern"], text, flags=re.IGNORECASE)
        if m:
            value = float(m.group(1))
            items.append(_rate_item(source["institution"], source["name"], value, value, source["url"]))
    elif kind == "table_fixed_page":
        for raw_label, product_name in source.get("products", []):
            parsed = _extract_rate_near_label(text, raw_label, 420)
            if parsed:
                items.append(_rate_item(source["institution"], product_name, parsed[0], parsed[1], source["url"]))
    return items


def _dedupe_market_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[tuple[str, str], dict[str, Any]] = {}
    for item in items:
        key = (str(item.get("institution", "")).strip().lower(), str(item.get("name", "")).strip().lower())
        current = best.get(key)
        if current is None or safe_float(item.get("recommended_rate")) < safe_float(current.get("recommended_rate")):
            best[key] = item
    return list(best.values())


def _get_live_market() -> dict[str, Any]:
    cache = _load_cache()
    if "loan_market" in cache:
        return cache["loan_market"]
    categories: list[dict[str, Any]] = []
    source_errors: list[str] = []
    for source in OFFICIAL_MARKET_SOURCES:
        try:
            categories.extend(_parse_market_source(source))
        except Exception as ex:
            source_errors.append(f"{source['institution']}: {ex}")
    categories = _dedupe_market_items(categories)
    if len(categories) < 8:
        merged = _dedupe_market_items(categories + FALLBACK_MARKET_ROWS)
    else:
        merged = categories
    result = {
        "fetched_at": datetime.now().strftime("%d %b %Y %I:%M %p"),
        "categories": merged,
        "institutions": sorted({str(i.get("institution", "")).strip() for i in merged if str(i.get("institution", "")).strip()}),
        "error": " ; ".join(source_errors[:4]) if source_errors and not categories else "",
    }
    cache["loan_market"] = result
    _save_cache(cache)
    return result


def _rank_options(profile: dict[str, float], categories: list[dict[str, Any]], selected_category: str = "", institution_hint: str = "") -> list[dict[str, Any]]:
    ranked: list[dict[str, Any]] = []
    hint = (institution_hint or "").strip().lower()
    category = (selected_category or "").strip().lower()
    safe_principal = profile["safe_borrowing_now"]
    for item in categories:
        rate = safe_float(item.get("recommended_rate"))
        inst = str(item.get("institution", "")).lower()
        name = str(item.get("name", "")).lower()

        if category and not _matches_category(name, category):
            continue

        cost_score = max(0.0, 100 - (rate * 4.8))
        category_score = 100.0 if not category else 100.0
        capacity_score = 95.0 if profile["safe_emi_capacity"] > 0 else 15.0

        if hint and hint not in {"any", "all", "any institution"}:
            hint_score = 100.0 if hint in inst or hint in name else 15.0
        else:
            hint_score = 70.0

        fit = round((cost_score * 0.40) + (category_score * 0.25) + (capacity_score * 0.20) + (hint_score * 0.15), 2)
        ranked.append({**item, "fit_score": fit, "safe_principal_estimate": safe_principal})
    return sorted(ranked, key=lambda x: (-x["fit_score"], x.get("recommended_rate", 999), x.get("institution", "")))



def _institution_options(market: dict[str, Any]) -> dict[str, str]:
    values = ["Any institution"] + [i for i in market.get("institutions", []) if i]
    return {v: v for v in values}

def _find_specific_institution(categories: list[dict[str, Any]], query: str, selected_category: str = "") -> list[dict[str, Any]]:
    q = (query or "").strip().lower()
    category = (selected_category or "").strip().lower()
    if not q:
        return []
    found = []
    for item in categories:
        institution = str(item.get("institution", "")).lower()
        name = str(item.get("name", "")).lower()
        if q in institution or q in name:
            if not category or _matches_category(name, category):
                found.append(item)
    return sorted(found, key=lambda x: (x.get("recommended_rate", 999), x.get("institution", "")))


def _save_loan(
    user_id: int,
    loan_name: str,
    loan_type: str,
    institution: str,
    principal: Any,
    annual_rate: Any,
    payment_amount: Any,
    payment_start_date: str,
    payment_end_date: str,
    notes: str,
) -> tuple[bool, str]:
    p = safe_float(principal)
    r = safe_float(annual_rate)
    actual_payment = safe_float(payment_amount)
    payment_start_date = str(payment_start_date or "").strip()
    payment_end_date = str(payment_end_date or "").strip()
    if not loan_type:
        return False, "Loan category is required."
    if p <= 0:
        return False, "Principal amount must be greater than zero."
    if not payment_start_date:
        return False, "Payment start date is required."
    tenure_months = _months_between(payment_start_date, payment_end_date)
    if tenure_months <= 0 and actual_payment > 0:
        months_est = p / actual_payment
        tenure_months = max(int(math.ceil(months_est)), 1)
    elif tenure_months <= 0:
        tenure_months = 12
    emi = _emi(p, r, tenure_months)
    if actual_payment <= 0:
        actual_payment = emi if emi > 0 else round(p / max(tenure_months, 1), 2)
    next_due = _next_due_from_anchor(payment_start_date, payment_end_date)
    due_day = (_parse_date(payment_start_date) or date.today()).day
    execute_query(
        """
        INSERT INTO loans (
            user_id, loan_name, loan_type, institution, principal_amount, annual_rate, tenure_months,
            emi_amount, actual_monthly_payment, minimum_payment, outstanding_amount,
            due_day, due_date, next_due_date, payment_start_date, payment_end_date, payment_status, notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
        """,
        (
            safe_int(user_id),
            str(loan_name or loan_type).strip(),
            str(loan_type).strip(),
            str(institution or "People's Bank").strip(),
            p,
            r,
            tenure_months,
            emi,
            actual_payment,
            actual_payment,
            p,
            due_day,
            payment_start_date,
            next_due,
            payment_start_date,
            payment_end_date,
            str(notes or "").strip(),
        ),
    )
    return True, "Loan record saved successfully."


def _delete_loan(row_id: int) -> None:
    execute_query("DELETE FROM loans WHERE id = ?", (safe_int(row_id),))


def _assistant_answer(question: str, profile: dict[str, float], ranked: list[dict[str, Any]], categories: list[dict[str, Any]], selected_category: str = "") -> str:
    q = (question or "").strip().lower()
    if "emi" in q or "capacity" in q:
        return f"Your estimated extra safe EMI capacity is {format_currency(profile['safe_emi_capacity'])} per month."
    if "borrow" in q or "principal" in q or "amount" in q:
        return f"Based on your current data, a conservative borrowing estimate is about {format_currency(profile['safe_borrowing_now'])}."
    if "top 3" in q or "best" in q or "recommend" in q:
        top = ranked[:3]
        if top:
            lines = []
            for idx, item in enumerate(top, start=1):
                lines.append(f"{idx}. {item['institution']} - {item['name']} around {item['recommended_rate']:.2f}% (fit {item['fit_score']:.0f}/100)")
            return "Top current matches:\n" + "\n".join(lines)
        return "Official institution data is unavailable right now."
    for inst in {"people", "people's bank", "boc", "nsb", "sampath"}:
        if inst in q:
            matches = _find_specific_institution(categories, inst, selected_category)
            if matches:
                lines = []
                for item in matches[:3]:
                    lines.append(f"{item['institution']} - {item['name']}: about {item['recommended_rate']:.2f}% | Source: {item['source']}")
                return "Current matched institution details:\n" + "\n".join(lines)
            return "I could not find a currently loaded product for that institution and category. Try refreshing or changing the category."
    return "Ask for top 3 recommendations, a particular institution like BOC or People's Bank, safe EMI, or borrowing amount."


def render_loan_dashboard(current_user: dict) -> None:
    _ensure_table()
    user_id = safe_int(current_user["id"])
    container = ui.column().classes("w-full gap-4")
    selected_category = {"value": "Personal Loan"}
    institution_hint = {"value": ""}

    def refresh() -> None:
        profile = _financial_profile(user_id)
        market = _get_live_market()
        rows = _saved_rows(user_id)
        ranked = _rank_options(profile, market.get("categories", []), selected_category["value"], institution_hint["value"])
        totals = _loan_totals(user_id)
        container.clear()

        with container:
            with ui.element("div").classes("sx-kpi-grid"):
                savex_ui.stat_card("Current Loan Load", format_currency(totals["payment_load"]), "Current monthly loan payment commitment", "payments")
                savex_ui.stat_card("Borrowing Ability", format_currency(profile["safe_borrowing_now"]), "Current safe borrowing estimate", "request_quote")
                savex_ui.stat_card("Safe EMI Now", format_currency(profile["safe_emi_capacity"]), "Current extra EMI ability", "trending_up")
                savex_ui.stat_card("Borrowing Score", f"{profile['score']:.0f}/100", "Borrowing readiness score", "score")

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Current and future borrowing ability", "Uses your finance dashboard data and saved loan payments."):
                    savex_ui.metric_row("Average monthly income", format_currency(profile["avg_income"]), strong=True)
                    savex_ui.metric_row("Average monthly expenses", format_currency(profile["avg_expenses"]))
                    savex_ui.metric_row("Available monthly cash flow", format_currency(profile["net_monthly"]))
                    savex_ui.metric_row("Current monthly loan payments", format_currency(profile["active_payment_load"]))
                    savex_ui.metric_row("Emergency buffer", f"{profile['emergency_months']:.1f} months")
                    savex_ui.metric_row("Debt-service ratio", f"{profile['debt_service_ratio']:.1f}%")
                    savex_ui.insight_card(
                        "Borrowing insight",
                        "The system uses your real finance cash flow, upcoming commitments, and existing loan payments to estimate safe borrowing.",
                        "lightbulb",
                    )

                with savex_ui.section_container("Best institution finder", "Official-source-backed Sri Lankan loan matches based on your selected category, institution preference, and repayment ability."):
                    institution_options = _institution_options(market)
                    category_options = {v: v for v in DEFAULT_CATEGORIES.values()}
                    with ui.element("div").classes("sx-two-col-even"):
                        finder_category = savex_ui.themed_select(category_options, value=selected_category["value"] or "Personal Loan", label="Loan Category")
                        finder_institution = savex_ui.themed_select(institution_options, value=(institution_hint["value"] or "Any institution"), label="Institution Preference")

                    def _apply_finder_preferences() -> None:
                        selected_category["value"] = str(finder_category.value or "")
                        value = str(finder_institution.value or "")
                        institution_hint["value"] = "" if value == "Any institution" else value

                    savex_ui.quick_action_button("Apply Preference", "tune", lambda: ( _apply_finder_preferences(), refresh() ))

                    if ranked:
                        for idx, item in enumerate(ranked[:3], start=1):
                            with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                with ui.row().classes("items-center justify-between w-full"):
                                    ui.label(f"#{idx} {item['institution']} · {item['name']}").classes("text-sm font-bold")
                                    savex_ui.info_pill(f"{item['fit_score']:.0f}/100", "success" if idx == 1 else "info")
                                savex_ui.metric_row("Indicative rate", f"{item['recommended_rate']:.2f}%")
                                if item.get("min_rate") != item.get("max_rate"):
                                    savex_ui.metric_row("Published rate range", f"{item['min_rate']:.2f}% - {item['max_rate']:.2f}%")
                                savex_ui.metric_row("Safe principal estimate", format_currency(item["safe_principal_estimate"]))
                                savex_ui.metric_row("Source", item.get("source", "-"))
                    else:
                        savex_ui.empty_state("No matching institution data", "Try another institution or category preference.", "report_problem")
                    ui.label(f"Fetched: {market.get('fetched_at', '-')}").classes("text-xs sx-muted")
                    if market.get("institutions"):
                        ui.label("Loaded institutions: " + ", ".join(market.get("institutions", []))).classes("text-xs sx-muted")

            with ui.element("div").classes("sx-two-col"):
                with savex_ui.section_container("Loan planner", "Save only the details you really need. The system calculates the rest."):
                    category_options = {i["name"]: i["name"] for i in market.get("categories", [])} or DEFAULT_CATEGORIES
                    with ui.element("div").classes("sx-two-col-even"):
                        loan_name = savex_ui.themed_input("Loan Name", placeholder="Home Loan / Bike Loan")
                        loan_type = savex_ui.themed_select(category_options, value=selected_category["value"] or next(iter(category_options)), label="Loan Category")
                        institution = savex_ui.themed_input("Institution", value=institution_hint["value"] or "People's Bank")
                        principal = savex_ui.themed_input("Principal Amount", placeholder="0.00")
                        annual_rate = savex_ui.themed_input("Annual Rate (%)", placeholder="0.00")
                        payment_amount = savex_ui.themed_input("Monthly Payment Amount", placeholder="0.00")
                        payment_start_date = savex_ui.themed_input("Payment Start Date", value=date.today().isoformat()).props("type=date")
                        payment_end_date = savex_ui.themed_input("Payment End Date").props("type=date")
                    notes = savex_ui.themed_textarea("Notes", placeholder="Optional note")

                    def _save_clicked() -> None:
                        selected_category["value"] = str(loan_type.value or "")
                        institution_hint["value"] = str(institution.value or "")
                        _submit(
                            _save_loan(
                                user_id,
                                loan_name.value,
                                loan_type.value,
                                institution.value,
                                principal.value,
                                annual_rate.value,
                                payment_amount.value,
                                payment_start_date.value,
                                payment_end_date.value,
                                notes.value,
                            )
                        )

                    savex_ui.quick_action_button("Save Loan", "save", _save_clicked)

                    if profile["safe_emi_capacity"] <= 0:
                        ui.label("Your current money flow is tight, so the system does not recommend adding a new loan now.").classes("text-sm").style(f"color:{DANGER_COLOR};")
                    elif profile["score"] < 60:
                        ui.label("You can borrow, but stay within a conservative monthly payment range.").classes("text-sm").style(f"color:{WARNING_COLOR};")
                    else:
                        ui.label("Your current profile supports moderate borrowing. Compare the top-ranked institution options before applying.").classes("text-sm").style(f"color:{SUCCESS_COLOR};")

                with savex_ui.section_container("Saved borrowing records", "Track real payment dates while the system calculates the next due date."):
                    if rows:
                        for row in rows:
                            with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
                                with ui.row().classes("items-center justify-between w-full"):
                                    title = row.get("loan_name") or row.get("loan_type") or "Loan"
                                    ui.label(f"{title} · {row['institution']}").classes("text-sm font-bold")
                                    ui.button(icon="delete", on_click=lambda i=row["id"]: _delete_and_refresh(i)).props("flat round dense").style(f"color:{DANGER_COLOR}")
                                with ui.element("div").classes("sx-two-col-even"):
                                    savex_ui.metric_row("Principal", format_currency(row.get("principal_amount")), strong=True)
                                    savex_ui.metric_row("Outstanding", format_currency(row.get("outstanding_amount")))
                                    savex_ui.metric_row("Rate", f"{safe_float(row.get('annual_rate')):.2f}%")
                                    savex_ui.metric_row("Monthly Payment", format_currency(row.get("actual_monthly_payment")))
                                    savex_ui.metric_row("Payment Start", row.get("payment_start_date") or "-")
                                    savex_ui.metric_row("Payment End", row.get("payment_end_date") or "-")
                                    savex_ui.metric_row("Next Due", row.get("next_due_date") or "-")
                                    savex_ui.metric_row("Calculated EMI", format_currency(row.get("emi_amount")))
                    else:
                        savex_ui.empty_state("No loans saved", "Use the planner to add borrowing records.", "credit_score")

            with savex_ui.section_container("Loan assistant", "Ask for top 3 recommendations or a particular institution's current loaded rate details."):
                history = _chat_state()
                chat_box = ui.column().classes("w-full gap-2")

                def render_chat() -> None:
                    chat_box.clear()
                    with chat_box:
                        if not history:
                            ui.label("Try: Give me the top 3 personal loan options").classes("text-sm sx-muted")
                            ui.label("Try: Show People's Bank housing loan rates").classes("text-sm sx-muted")
                        else:
                            for item in history[-10:]:
                                mine = item["role"] == "user"
                                with ui.column().classes(f"{'items-end' if mine else 'items-start'} w-full gap-1"):
                                    with ui.element("div").style(f"max-width:85%;padding:10px 12px;border-radius:14px;background:{'#6D5DF6' if mine else '#22385E'};color:white;"):
                                        ui.label(item["message"]).style("color:white;white-space:pre-wrap;").classes("text-sm")

                q = savex_ui.themed_textarea("Ask about borrowing", placeholder="Ask for top 3 options, People's Bank, BOC, NSB, Sampath, EMI, or borrowing ability...")

                def ask() -> None:
                    question = (q.value or "").strip()
                    if not question:
                        return
                    history.append({"role": "user", "message": question})
                    history.append({
                        "role": "assistant",
                        "message": _assistant_answer(question, profile, ranked, market.get("categories", []), selected_category["value"]),
                    })
                    _set_chat_state(history)
                    q.value = ""
                    q.update()
                    render_chat()

                with ui.row().classes("gap-2"):
                    savex_ui.quick_action_button("Ask Loan Assistant", "send", ask)
                    ui.button("Refresh Market", on_click=refresh).props("outline")
                render_chat()

    def _submit(result: tuple[bool, str]) -> None:
        ok, msg = result
        ui.notify(msg, type="positive" if ok else "negative")
        if ok:
            refresh()

    def _delete_and_refresh(row_id: int) -> None:
        _delete_loan(row_id)
        ui.notify("Loan record deleted.", type="positive")
        refresh()

    refresh()
