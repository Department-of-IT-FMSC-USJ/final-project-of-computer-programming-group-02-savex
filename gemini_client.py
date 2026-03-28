from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

try:
    from google import genai
except Exception:
    genai = None


DEFAULT_MODEL = (os.getenv("GEMINI_MODEL") or "gemini-2.0-flash").strip()
_KEY_CACHE: Optional[str] = None
_STATUS_CACHE: Optional[dict] = None


def _candidate_key_paths() -> list[Path]:
    base = Path.cwd()
    return [
        base / "gemini_api_key.txt",
        base / "gemini_key.txt",
        base / "gemini_config.json",
        base / ".env",
        Path(__file__).resolve().parent / "gemini_api_key.txt",
        Path(__file__).resolve().parent / "gemini_key.txt",
        Path(__file__).resolve().parent / "gemini_config.json",
        Path(__file__).resolve().parent / ".env",
    ]


def _extract_key_from_text(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""

    if raw.startswith("{"):
        try:
            data = json.loads(raw)
            for key_name in ("GEMINI_API_KEY", "gemini_api_key", "api_key", "key"):
                value = str(data.get(key_name, "")).strip()
                if value:
                    return value
        except Exception:
            pass

    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            if k.strip() in {"GEMINI_API_KEY", "GOOGLE_API_KEY", "API_KEY", "KEY"}:
                return v.strip().strip('"').strip("'")

    return raw.strip().strip('"').strip("'")


def _read_key_from_file() -> str:
    for path in _candidate_key_paths():
        try:
            if path.exists() and path.is_file():
                value = _extract_key_from_text(path.read_text(encoding="utf-8", errors="ignore"))
                if value:
                    return value
        except Exception:
            continue
    return ""


def get_gemini_api_key() -> str:
    global _KEY_CACHE
    if _KEY_CACHE is not None:
        return _KEY_CACHE

    env_key = (
        os.getenv("GEMINI_API_KEY", "").strip()
        or os.getenv("GOOGLE_API_KEY", "").strip()
    )
    if env_key:
        _KEY_CACHE = env_key
        return _KEY_CACHE

    file_key = _read_key_from_file()
    _KEY_CACHE = file_key
    return _KEY_CACHE


def clear_gemini_key_cache() -> None:
    global _KEY_CACHE, _STATUS_CACHE
    _KEY_CACHE = None
    _STATUS_CACHE = None


def gemini_status() -> dict:
    global _STATUS_CACHE
    if _STATUS_CACHE is not None:
        return dict(_STATUS_CACHE)

    key = get_gemini_api_key()
    if genai is None:
        _STATUS_CACHE = {
            "available": False,
            "message": "Gemini SDK is not installed.",
            "has_key": bool(key),
            "model": DEFAULT_MODEL,
        }
        return dict(_STATUS_CACHE)

    if not key:
        _STATUS_CACHE = {
            "available": False,
            "message": "Gemini API key not found.",
            "has_key": False,
            "model": DEFAULT_MODEL,
        }
        return dict(_STATUS_CACHE)

    try:
        client = genai.Client(api_key=key)
        _STATUS_CACHE = {
            "available": True,
            "message": "Gemini is ready.",
            "has_key": True,
            "model": DEFAULT_MODEL,
            "client": client,
        }
    except Exception as e:
        _STATUS_CACHE = {
            "available": False,
            "message": f"Gemini client init failed: {e}",
            "has_key": True,
            "model": DEFAULT_MODEL,
        }
    return dict(_STATUS_CACHE)


def gemini_available() -> bool:
    return bool(gemini_status().get("available"))


def gemini_status_message() -> str:
    return str(gemini_status().get("message", "Gemini status unknown."))


def _get_client():
    status = gemini_status()
    return status.get("client") if status.get("available") else None


def _normalize_response(response) -> Optional[str]:
    if response is None:
        return None

    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()

    try:
        candidates = getattr(response, "candidates", None) or []
        parts: list[str] = []
        for candidate in candidates:
            content = getattr(candidate, "content", None)
            if not content:
                continue
            for part in getattr(content, "parts", []) or []:
                part_text = getattr(part, "text", None)
                if isinstance(part_text, str) and part_text.strip():
                    parts.append(part_text.strip())
        if parts:
            return "\n".join(parts).strip()
    except Exception:
        pass
    return None


def get_gemini_response(
    prompt: str,
    system_instruction: str = "",
    temperature: float = 0.7,
    max_tokens: int = 800,
) -> Optional[str]:
    if not prompt or not prompt.strip():
        return None

    client = _get_client()
    if client is None:
        return None

    try:
        full_prompt = prompt.strip()
        if system_instruction.strip():
            full_prompt = f"{system_instruction.strip()}\n\nUser request:\n{prompt.strip()}"

        response = client.models.generate_content(
            model=DEFAULT_MODEL,
            contents=full_prompt,
        )
        return _normalize_response(response)
    except Exception as e:
        print(f"Gemini error: {e}")
        return None


def get_financial_advice(user_context: dict, question: str) -> str:
    prompt = f"""
User financial data:
- Net worth: {user_context.get('net_worth', 'N/A')}
- Income: {user_context.get('income', 'N/A')}
- Expenses: {user_context.get('expenses', 'N/A')}
- Savings: {user_context.get('savings', 'N/A')}
- Loans: {user_context.get('loans', 'N/A')}
- Deposits: {user_context.get('deposits', 'N/A')}
- Government investments: {user_context.get('government', 'N/A')}
- Cash flow: {user_context.get('cash_flow', 'N/A')}
- Available cash flow: {user_context.get('available_cash_flow', 'N/A')}
- Savings ratio: {user_context.get('savings_ratio', 'N/A')}
- Risk level: {user_context.get('risk', 'Medium')}

Question:
{question}

Provide practical, actionable advice in a friendly tone for a Sri Lankan personal finance app user.
If data is missing, say so clearly.
""".strip()

    return (
        get_gemini_response(
            prompt=prompt,
            system_instruction="You are a personal finance advisor for SaveX.",
            temperature=0.7,
            max_tokens=800,
        )
        or "I couldn't get a Gemini answer right now."
    )


def analyze_report(report_data: dict, question: str) -> str:
    ratios = report_data.get("ratios", {}) or {}
    ratio_items = []

    for k, v in ratios.items():
        if v is None:
            continue
        try:
            ratio_items.append(f"{k}: {float(v):.2f}")
        except Exception:
            ratio_items.append(f"{k}: {v}")

    ratio_str = ", ".join(ratio_items) if ratio_items else "No ratios available"
    prompt = f"""
Financial report data:
- Company: {report_data.get('company_name', 'Unknown')}
- Revenue: {report_data.get('revenue', 'N/A')}
- Net Profit: {report_data.get('net_profit', 'N/A')}
- Assets: {report_data.get('total_assets', 'N/A')}
- Liabilities: {report_data.get('total_liabilities', 'N/A')}
- Equity: {report_data.get('equity', 'N/A')}
- Ratios: {ratio_str}

User question:
{question}

Provide an insightful analysis, highlighting strengths, weaknesses, and red flags.
""".strip()

    return (
        get_gemini_response(
            prompt=prompt,
            system_instruction="You are a financial analyst specializing in company reports.",
            temperature=0.5,
            max_tokens=1000,
        )
        or "I need more report data to answer."
    )


def get_market_insight(query: str) -> str:
    return (
        get_gemini_response(
            prompt=query,
            system_instruction="You are a market analyst for Sri Lankan financial markets.",
            temperature=0.6,
            max_tokens=700,
        )
        or "Unable to fetch market insight right now."
    )
