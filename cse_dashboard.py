
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from datetime import date, datetime
from io import BytesIO
import csv
import io
import os
import re
import json
import time
import urllib.parse
from typing import Any, Optional

from nicegui import app, ui

import ui as savex_ui
from database import execute_query, fetch_all, fetch_one, get_connection
from gemini_client import gemini_available, get_gemini_response
from utils import format_currency, notify_error, notify_info, notify_success, safe_float, safe_int, notify_warning

try:
    import requests  # type: ignore
except Exception:
    requests = None  # type: ignore

try:
    from bs4 import BeautifulSoup  # type: ignore
except Exception:
    BeautifulSoup = None  # type: ignore

try:
    from pypdf import PdfReader  # type: ignore
except Exception:
    try:
        from PyPDF2 import PdfReader  # type: ignore
    except Exception:
        PdfReader = None  # type: ignore

try:
    import openpyxl  # type: ignore
except Exception:
    openpyxl = None  # type: ignore

try:
    from docx import Document  # type: ignore
except Exception:
    Document = None  # type: ignore

SESSION_KEY = "savex_cse_ai_state_v5"
MARKET_CACHE_KEY = "savex_market_cache_v5"
MARKET_CACHE_TTL = 300

TRADINGVIEW_ALL_STOCKS_URL = "https://www.tradingview.com/markets/stocks-sri-lanka/market-movers-all-stocks/"
TRADINGVIEW_ACTIVE_URL = "https://www.tradingview.com/markets/stocks-sri-lanka/market-movers-active/"
TRADINGVIEW_GAINERS_URL = "https://www.tradingview.com/markets/stocks-sri-lanka/market-movers-gainers/"
TRADINGVIEW_LOSERS_URL = "https://www.tradingview.com/markets/stocks-sri-lanka/market-movers-losers/"

YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"

INVESTING_SRI_LANKA_URL = "https://www.investing.com/equities/sri-lanka"
INVESTING_ACTIVE_URL = "https://www.investing.com/equities/sri-lanka/most-active-stocks"
INVESTING_GAINERS_URL = "https://www.investing.com/equities/sri-lanka/top-stock-gainers"
INVESTING_LOSERS_URL = "https://www.investing.com/equities/sri-lanka/top-stock-losers"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.google.com/",
}

QUESTION_HINTS = [
    "Give me the latest market summary",
    "Find the latest price of JKH.N0000",
    "Explain my portfolio risk",
    "Summarize the uploaded file",
    "What are the main red flags in this file?",
]


@dataclass
class MarketData:
    status: str = "Not loaded"
    market_date: str = "-"
    market_time: str = "-"
    aspi: Optional[float] = None
    sl20: Optional[float] = None
    turnover: Optional[float] = None
    volume: Optional[float] = None
    trades: Optional[float] = None
    direction: str = "Refresh latest market to load data."
    updated_at: str = "-"
    source_name: str = ""
    active_rows: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "MarketData":
        return MarketData(**data)


@dataclass
class CompanyData:
    query: str = ""
    symbol: str = ""
    company_name: str = ""
    last_price: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    turnover: Optional[float] = None
    volume: Optional[float] = None
    trades: Optional[float] = None
    day_range: str = "-"
    summary: str = ""
    source_url: str = ""
    source_name: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "CompanyData":
        return CompanyData(**data)


@dataclass
class FileAttachment:
    file_name: str = ""
    file_type: str = ""
    extracted_text: str = ""
    warnings: list[str] = field(default_factory=list)
    uploaded_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "FileAttachment":
        return FileAttachment(**data)


@dataclass
class CSEAIState:
    market: MarketData
    company: CompanyData
    chat: list[dict[str, str]]
    file: FileAttachment

    def to_dict(self) -> dict[str, Any]:
        return {
            "market": self.market.to_dict(),
            "company": self.company.to_dict(),
            "chat": self.chat,
            "file": self.file.to_dict(),
        }

    @staticmethod
    def blank() -> "CSEAIState":
        return CSEAIState(market=MarketData(), company=CompanyData(), chat=[], file=FileAttachment())

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "CSEAIState":
        try:
            return CSEAIState(
                market=MarketData.from_dict(data.get("market", {}) or {}),
                company=CompanyData.from_dict(data.get("company", {}) or {}),
                chat=list(data.get("chat", [])),
                file=FileAttachment.from_dict(data.get("file", {}) or {}),
            )
        except Exception:
            return CSEAIState.blank()


def _now_label() -> str:
    return datetime.now().strftime("%d %b %Y · %I:%M %p")


def _get_state() -> CSEAIState:
    raw = app.storage.user.get(SESSION_KEY)
    if isinstance(raw, dict):
        return CSEAIState.from_dict(raw)
    state = CSEAIState.blank()
    app.storage.user[SESSION_KEY] = state.to_dict()
    return state


def _save_state(state: CSEAIState) -> None:
    app.storage.user[SESSION_KEY] = state.to_dict()


def _ensure_tables() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cse_portfolio (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                symbol TEXT NOT NULL DEFAULT '',
                company_name TEXT DEFAULT '',
                quantity REAL NOT NULL DEFAULT 0,
                average_buy_price REAL NOT NULL DEFAULT 0,
                buy_date TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        columns = [row[1] for row in conn.execute("PRAGMA table_info(cse_portfolio)").fetchall()]
        migrations = [
            ("company_name", "ALTER TABLE cse_portfolio ADD COLUMN company_name TEXT DEFAULT ''"),
            ("quantity", "ALTER TABLE cse_portfolio ADD COLUMN quantity REAL NOT NULL DEFAULT 0"),
            ("average_buy_price", "ALTER TABLE cse_portfolio ADD COLUMN average_buy_price REAL NOT NULL DEFAULT 0"),
            ("buy_date", "ALTER TABLE cse_portfolio ADD COLUMN buy_date TEXT DEFAULT ''"),
            ("notes", "ALTER TABLE cse_portfolio ADD COLUMN notes TEXT DEFAULT ''"),
            ("created_at", "ALTER TABLE cse_portfolio ADD COLUMN created_at TEXT DEFAULT CURRENT_TIMESTAMP"),
            ("updated_at", "ALTER TABLE cse_portfolio ADD COLUMN updated_at TEXT DEFAULT CURRENT_TIMESTAMP"),
        ]
        for col, sql in migrations:
            if col not in columns:
                conn.execute(sql)
        conn.commit()


def _session():
    if requests is None:
        raise RuntimeError("requests library is not available")
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def _http_get(url: str, timeout: int = 20) -> str:
    r = _session().get(url, timeout=timeout)
    r.raise_for_status()
    return r.text


def _http_get_json(url: str, timeout: int = 20) -> dict:
    r = _session().get(url, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _clean_text(text: str) -> str:
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    s = s.replace(",", "").replace("LKR", "").replace("Rs.", "").replace("%", "").strip()
    s = re.sub(r"[^\d.\-]", "", s)
    if not s:
        return None
    try:
        num = float(s)
        return -num if negative else num
    except Exception:
        return None


def _read_cache_entry(cache: dict[str, Any], key: str, ttl: int) -> Any:
    entry = cache.get(key)
    if not isinstance(entry, dict):
        return None
    ts = _to_float(entry.get("ts"))
    if ts is None or time.time() - ts > ttl:
        return None
    return entry.get("value")


def _write_cache_entry(cache_key: str, key: str, value: Any) -> None:
    cache = app.storage.general.get(cache_key)
    if not isinstance(cache, dict):
        cache = {}
    cache[key] = {"ts": time.time(), "value": value}
    app.storage.general[cache_key] = cache


def _parse_tradingview_rows(html: str, limit: int = 20) -> list[dict[str, Any]]:
    if BeautifulSoup is None:
        return []
    text = _normalize_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    patterns = [
        re.compile(
            r"\b([A-Z]{2,12}\.N0000)\b\s*([A-Za-z0-9&().,'/\- ]{2,120}?)\s+([0-9][0-9,]*\.?[0-9]*)\s+LKR\s+([+\-−]?[0-9][0-9,]*\.?[0-9]*)%",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b([A-Z]{2,12}\.N0000)\b\s+([0-9][0-9,]*\.?[0-9]*)\s+([+\-−]?[0-9][0-9,]*\.?[0-9]*)%",
            re.IGNORECASE,
        ),
    ]
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pattern in patterns:
        for m in pattern.finditer(text):
            symbol = m.group(1).upper()
            if symbol in seen:
                continue
            seen.add(symbol)
            company = _normalize_text(m.group(2)) if pattern is patterns[0] else symbol
            price = _to_float(m.group(3 if pattern is patterns[0] else 2)) or 0.0
            change = _to_float((m.group(4 if pattern is patterns[0] else 3) or "").replace("−", "-")) or 0.0
            if price <= 0:
                continue
            rows.append({"symbol": symbol, "company": company, "last_price": float(price), "change": float(change), "volume": 0.0, "source": "TradingView"})
            if len(rows) >= limit:
                return rows
    return rows


def _parse_investing_rows(html: str, limit: int = 20) -> list[dict[str, Any]]:
    if BeautifulSoup is None:
        return []
    text = _normalize_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    pattern = re.compile(
        r"([A-Za-z0-9&().,'/\- ]{3,120})\s+([0-9][0-9,]*\.?[0-9]*)\s+([+\-−]?[0-9][0-9,]*\.?[0-9]*)%",
        re.IGNORECASE,
    )
    rows: list[dict[str, Any]] = []
    for m in pattern.finditer(text):
        company = _normalize_text(m.group(1))
        price = _to_float(m.group(2)) or 0.0
        change = _to_float(m.group(3).replace("−", "-")) or 0.0
        if len(company) < 3 or price <= 0:
            continue
        rows.append({"symbol": company[:12].upper(), "company": company, "last_price": float(price), "change": float(change), "volume": 0.0, "source": "Investing.com"})
        if len(rows) >= limit:
            break
    return rows


def _fetch_yahoo_quote(symbol: str) -> dict[str, Any]:
    symbol = (symbol or "").strip().upper()
    if not symbol:
        return {}
    candidates = [symbol]
    if "." in symbol:
        base = symbol.split(".")[0]
        candidates += [f"{base}.CM", f"{base}.LK"]
    else:
        candidates += [f"{symbol}.CM", f"{symbol}.LK"]
    for candidate in candidates:
        try:
            data = _http_get_json(YAHOO_CHART_URL.format(symbol=urllib.parse.quote(candidate)), timeout=15)
            result = (((data or {}).get("chart") or {}).get("result") or [None])[0]
            if not result:
                continue
            meta = result.get("meta") or {}
            price = _to_float(meta.get("regularMarketPrice"))
            prev = _to_float(meta.get("previousClose"))
            vol = meta.get("regularMarketVolume")
            if price is None or price <= 0:
                continue
            change = (price - prev) if prev not in (None, 0) else 0.0
            pct = (change / prev * 100.0) if prev not in (None, 0) else None
            return {
                "symbol": symbol,
                "company": meta.get("symbol") or symbol,
                "last_price": float(price),
                "price_range": "-",
                "market_cap": "-",
                "volume": f"{float(vol):,.0f}" if isinstance(vol, (int, float)) else "-",
                "change": float(change),
                "change_pct": pct,
                "turnover": None,
                "trades": None,
                "day_range": "-",
                "summary": f"Latest visible price from Yahoo fallback is {format_currency(price)}.",
                "source_url": "",
                "source_name": f"Yahoo ({candidate})",
                "error": "",
            }
        except Exception:
            continue
    return {}


def _fetch_yahoo_index(symbol: str) -> Optional[float]:
    try:
        data = _http_get_json(YAHOO_CHART_URL.format(symbol=urllib.parse.quote(symbol)), timeout=15)
        result = (((data or {}).get("chart") or {}).get("result") or [None])[0]
        if not result:
            return None
        meta = result.get("meta") or {}
        price = _to_float(meta.get("regularMarketPrice"))
        return price if price and price > 0 else None
    except Exception:
        return None


def _fetch_latest_market() -> MarketData:
    errors: list[str] = []
    cache = app.storage.general.get(MARKET_CACHE_KEY)
    if not isinstance(cache, dict):
        cache = {}
    cached = _read_cache_entry(cache, "snapshot", MARKET_CACHE_TTL)
    if isinstance(cached, dict):
        return MarketData.from_dict(cached)

    aspi = _fetch_yahoo_index("^CSE")
    sl20 = _fetch_yahoo_index("^SPLK20LP") or _fetch_yahoo_index("S&PSL20.CM")
    if aspi is not None or sl20 is not None:
        active = get_live_cse_active_stocks(limit=8)
        market = MarketData(
            status="Latest market data loaded",
            market_date=datetime.now().strftime("%d %b %Y"),
            market_time=datetime.now().strftime("%I:%M %p"),
            aspi=aspi,
            sl20=sl20,
            turnover=None,
            volume=None,
            trades=float(len(active)) if active else None,
            direction="Latest index values loaded from alternative market sources. Review company and portfolio details before investing.",
            updated_at=_now_label(),
            source_name="Yahoo indexes",
            active_rows=active,
            error="",
        )
        _write_cache_entry(MARKET_CACHE_KEY, "snapshot", market.to_dict())
        return market
    errors.append("Yahoo indexes unavailable")

    for url, label in [
        (TRADINGVIEW_ACTIVE_URL, "TradingView active"),
        (TRADINGVIEW_GAINERS_URL, "TradingView gainers"),
        (TRADINGVIEW_ALL_STOCKS_URL, "TradingView all stocks"),
        (INVESTING_ACTIVE_URL, "Investing.com active"),
        (INVESTING_GAINERS_URL, "Investing.com gainers"),
        (INVESTING_SRI_LANKA_URL, "Investing.com Sri Lanka"),
    ]:
        try:
            html = _http_get(url)
            rows = _parse_tradingview_rows(html, 8) if "tradingview" in url.lower() else _parse_investing_rows(html, 8)
            if rows:
                market = MarketData(
                    status="Latest market data partially loaded",
                    market_date=datetime.now().strftime("%d %b %Y"),
                    market_time=datetime.now().strftime("%I:%M %p"),
                    aspi=None,
                    sl20=None,
                    turnover=None,
                    volume=None,
                    trades=float(len(rows)),
                    direction="Latest market values were partially loaded from visible alternative sources.",
                    updated_at=_now_label(),
                    source_name=label,
                    active_rows=rows,
                    error="ASPI and S&P SL20 were not available from the current source.",
                )
                _write_cache_entry(MARKET_CACHE_KEY, "snapshot", market.to_dict())
                return market
            errors.append(f"{label}: no rows")
        except Exception as ex:
            errors.append(f"{label}: {ex}")

    return MarketData(
        status="Could not load market data",
        market_date=datetime.now().strftime("%d %b %Y"),
        market_time=datetime.now().strftime("%I:%M %p"),
        updated_at=_now_label(),
        source_name="None",
        error=" | ".join(errors[:3]) if errors else "No market source responded.",
        direction="Could not reach latest market data right now.",
    )


def get_live_cse_active_stocks(limit: int = 8) -> list[dict[str, Any]]:
    cache = app.storage.general.get(MARKET_CACHE_KEY)
    if not isinstance(cache, dict):
        cache = {}
    cached = _read_cache_entry(cache, f"active_{limit}", MARKET_CACHE_TTL)
    if isinstance(cached, list):
        return cached

    for url in [TRADINGVIEW_ACTIVE_URL, TRADINGVIEW_GAINERS_URL, TRADINGVIEW_ALL_STOCKS_URL]:
        try:
            html = _http_get(url)
            rows = _parse_tradingview_rows(html, limit=limit)
            if rows:
                _write_cache_entry(MARKET_CACHE_KEY, f"active_{limit}", rows)
                return rows
        except Exception:
            pass

    for url in [INVESTING_ACTIVE_URL, INVESTING_GAINERS_URL, INVESTING_SRI_LANKA_URL]:
        try:
            html = _http_get(url)
            rows = _parse_investing_rows(html, limit=limit)
            if rows:
                _write_cache_entry(MARKET_CACHE_KEY, f"active_{limit}", rows)
                return rows
        except Exception:
            pass
    return []


def _fetch_company_lookup(query: str) -> CompanyData:
    q = str(query or "").strip()
    if not q:
        return CompanyData(error="Enter a company name or symbol.")

    norm = q.upper().strip()
    row_match = None
    active_rows = get_live_cse_active_stocks(limit=100)
    for row in active_rows:
        sym = str(row.get("symbol", "")).upper()
        company = str(row.get("company", "")).upper()
        if norm == sym or norm == sym.split(".")[0] or norm in company:
            row_match = row
            break

    if row_match:
        price = safe_float(row_match.get("last_price"))
        change = safe_float(row_match.get("change"))
        return CompanyData(
            query=q,
            symbol=str(row_match.get("symbol", "")),
            company_name=str(row_match.get("company", "")) or str(row_match.get("symbol", "")),
            last_price=price if price > 0 else None,
            change=change,
            change_pct=None,
            turnover=None,
            volume=safe_float(row_match.get("volume")),
            trades=None,
            day_range="-",
            summary=f"Latest visible price is {format_currency(price)}." if price > 0 else "Company row was found, but price was not visible.",
            source_url="",
            source_name=str(row_match.get("source", "Alternative market source")),
            error="",
        )

    yahoo = _fetch_yahoo_quote(norm)
    if yahoo:
        return CompanyData(
            query=q,
            symbol=str(yahoo.get("symbol", norm)),
            company_name=str(yahoo.get("company", norm)),
            last_price=_to_float(yahoo.get("last_price")),
            change=_to_float(yahoo.get("change")),
            change_pct=_to_float(yahoo.get("change_pct")),
            turnover=None,
            volume=_to_float(yahoo.get("volume")),
            trades=None,
            day_range="-",
            summary=str(yahoo.get("summary", "")) or f"Latest visible price is {format_currency(yahoo.get('last_price'))}.",
            source_url="",
            source_name=str(yahoo.get("source_name", "Yahoo")),
            error="",
        )

    return CompanyData(query=q, symbol=norm, error="Could not load company data from the current sources.")


def _portfolio_rows(user_id: int) -> list[dict[str, Any]]:
    return fetch_all(
        """
        SELECT id, symbol, company_name, quantity, average_buy_price, buy_date, notes
        FROM cse_portfolio
        WHERE user_id = ?
        ORDER BY created_at DESC, id DESC
        """,
        (safe_int(user_id),),
    ) or []


def _portfolio_summary(user_id: int, state: CSEAIState) -> dict[str, float]:
    rows = _portfolio_rows(user_id)
    invested = 0.0
    current_value = 0.0
    for row in rows:
        qty = safe_float(row.get("quantity"))
        avg = safe_float(row.get("average_buy_price"))
        invested += qty * avg
        quote = _fetch_company_lookup(str(row.get("symbol", "")))
        live = safe_float(quote.last_price) if not quote.error else 0.0
        current_value += qty * (live if live > 0 else avg)
    pnl = current_value - invested
    pct = (pnl / invested * 100.0) if invested > 0 else 0.0
    return {"invested": invested, "current_value": current_value, "pnl": pnl, "pct": pct, "count": float(len(rows))}


def _save_holding(user_id: int, symbol: str, company_name: str, quantity: Any, avg_price: Any, buy_date: str, notes: str) -> tuple[bool, str]:
    symbol = str(symbol or "").strip().upper()
    company_name = str(company_name or symbol).strip()
    qty = safe_float(quantity)
    price = safe_float(avg_price)
    if not symbol:
        return False, "Symbol is required."
    if qty <= 0:
        return False, "Quantity must be greater than zero."
    if price <= 0:
        return False, "Average buy price must be greater than zero."
    existing = fetch_one("SELECT id FROM cse_portfolio WHERE user_id = ? AND UPPER(symbol) = ?", (safe_int(user_id), symbol))
    if existing:
        execute_query(
            """
            UPDATE cse_portfolio
            SET company_name = ?, quantity = ?, average_buy_price = ?, buy_date = ?, notes = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (company_name, qty, price, str(buy_date or ""), str(notes or ""), safe_int(existing["id"])),
        )
        return True, "Holding updated successfully."
    execute_query(
        """
        INSERT INTO cse_portfolio (user_id, symbol, company_name, quantity, average_buy_price, buy_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (safe_int(user_id), symbol, company_name, qty, price, str(buy_date or ""), str(notes or "")),
    )
    return True, "Holding saved successfully."


def _delete_holding(row_id: int) -> None:
    execute_query("DELETE FROM cse_portfolio WHERE id = ?", (safe_int(row_id),))


def _extract_pdf_text(raw: bytes) -> tuple[str, list[str]]:
    warnings: list[str] = []
    if PdfReader is None:
        raise RuntimeError("PDF reader library is not available")
    try:
        reader = PdfReader(BytesIO(raw))
        pages = []
        for page in reader.pages[:60]:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                continue
        text = "\n".join(pages).strip()
        if not text:
            warnings.append("PDF did not produce readable text. It may be scanned or image-based.")
        return text, warnings
    except Exception as ex:
        raise RuntimeError(f"Could not read PDF: {ex}")


def _extract_xlsx_text(raw: bytes) -> str:
    if openpyxl is None:
        raise RuntimeError("openpyxl is not available")
    wb = openpyxl.load_workbook(BytesIO(raw), data_only=True)
    parts: list[str] = []
    for ws in wb.worksheets[:8]:
        parts.append(f"Sheet: {ws.title}")
        for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 100), values_only=True):
            vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
            if vals:
                parts.append(" | ".join(vals))
    text = "\n".join(parts).strip()
    if not text:
        raise RuntimeError("The uploaded Excel file did not contain readable cells.")
    return text


def _extract_docx_text(raw: bytes) -> str:
    if Document is None:
        raise RuntimeError("python-docx is not available")
    doc = Document(BytesIO(raw))
    parts = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
    text = "\n".join(parts).strip()
    if not text:
        raise RuntimeError("The uploaded Word file did not contain readable text.")
    return text


def _extract_csv_text(raw: bytes) -> str:
    decoded = raw.decode("utf-8", errors="ignore")
    lines = []
    reader = csv.reader(io.StringIO(decoded))
    for i, row in enumerate(reader):
        if i >= 200:
            break
        vals = [str(v).strip() for v in row if str(v).strip()]
        if vals:
            lines.append(" | ".join(vals))
    text = "\n".join(lines).strip()
    if not text:
        raise RuntimeError("The uploaded CSV file did not contain readable rows.")
    return text


def _extract_text_file(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="ignore").strip()
    if not text:
        raise RuntimeError("The uploaded text file was empty.")
    return text


def _extract_file_text(file_name: str, raw: bytes) -> tuple[FileAttachment, str]:
    name = _clean_text(file_name or "uploaded_file")
    lower = name.lower()
    warnings: list[str] = []
    if lower.endswith(".pdf"):
        text, warnings = _extract_pdf_text(raw)
        return FileAttachment(file_name=name, file_type="PDF", extracted_text=text[:120000], warnings=warnings, uploaded_at=_now_label()), text
    if lower.endswith(".xlsx"):
        text = _extract_xlsx_text(raw)
        return FileAttachment(file_name=name, file_type="Excel", extracted_text=text[:120000], warnings=warnings, uploaded_at=_now_label()), text
    if lower.endswith(".docx"):
        text = _extract_docx_text(raw)
        return FileAttachment(file_name=name, file_type="Word", extracted_text=text[:120000], warnings=warnings, uploaded_at=_now_label()), text
    if lower.endswith(".csv"):
        text = _extract_csv_text(raw)
        return FileAttachment(file_name=name, file_type="CSV", extracted_text=text[:120000], warnings=warnings, uploaded_at=_now_label()), text
    if lower.endswith(".txt"):
        text = _extract_text_file(raw)
        return FileAttachment(file_name=name, file_type="Text", extracted_text=text[:120000], warnings=warnings, uploaded_at=_now_label()), text
    raise RuntimeError("Supported files: PDF, Excel (.xlsx), Word (.docx), CSV, and TXT.")


def _read_upload_bytes(event: Any) -> tuple[Optional[str], Optional[bytes]]:
    file_name = str(getattr(event, "name", None) or getattr(event, "filename", None) or "uploaded_file")
    raw: Optional[bytes] = None
    content = getattr(event, "content", None)
    if isinstance(content, (bytes, bytearray)):
        raw = bytes(content)
    elif content is not None:
        try:
            if hasattr(content, "seek"):
                content.seek(0)
            raw = content.read()
        except Exception:
            raw = None
    if (raw is None or len(raw) == 0):
        path = getattr(event, "path", None)
        if path and os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    raw = f.read()
                if file_name == "uploaded_file":
                    file_name = os.path.basename(path)
            except Exception:
                raw = None
    if (raw is None or len(raw) == 0):
        for attr in ("file", "uploaded_file", "_file"):
            obj = getattr(event, attr, None)
            if obj is None:
                continue
            try:
                if hasattr(obj, "seek"):
                    obj.seek(0)
                if hasattr(obj, "read"):
                    raw = obj.read()
                    if raw:
                        break
            except Exception:
                pass
    return (file_name, raw) if raw else (None, None)


def _fallback_ai_reply(question: str, state: CSEAIState, user_id: int) -> str:
    q = question.lower()
    portfolio = _portfolio_summary(user_id, state)
    if state.file.extracted_text:
        excerpt = state.file.extracted_text[:1200].strip()
        if any(word in q for word in ["file", "report", "document", "summary", "read"]):
            return f"I read the attached file '{state.file.file_name}'. Here is a direct excerpt from it:\n\n{excerpt}"
    if any(word in q for word in ["portfolio", "holding", "invested", "profit", "loss"]):
        return (
            f"You currently have {int(portfolio['count'])} saved holding(s). Total invested is {format_currency(portfolio['invested'])}, "
            f"current tracked value is {format_currency(portfolio['current_value'])}, and profit/loss is {format_currency(portfolio['pnl'])}."
        )
    if any(word in q for word in ["price", "company", "symbol"]):
        if state.company.symbol:
            latest = format_currency(state.company.last_price) if state.company.last_price is not None else "Unavailable"
            return f"Latest loaded company result is {state.company.company_name or state.company.symbol} ({state.company.symbol}) with visible price {latest}."
    if any(word in q for word in ["market", "aspi", "sl20", "turnover"]):
        return state.market.direction
    return "Load the latest market, search a company, or attach a file so I can answer with better context."


def _build_ai_context(state: CSEAIState, user_id: int) -> str:
    portfolio = _portfolio_summary(user_id, state)
    parts = [
        "You are SaveX CSE AI. Give investor-friendly, practical, simple answers.",
        f"Market status: {state.market.status}",
        f"Market source: {state.market.source_name}",
        f"Market date/time: {state.market.market_date} {state.market.market_time}",
        f"ASPI: {state.market.aspi}",
        f"S&P SL20: {state.market.sl20}",
        f"Turnover: {state.market.turnover}",
        f"Volume: {state.market.volume}",
        f"Trades: {state.market.trades}",
        f"Direction summary: {state.market.direction}",
        f"Company lookup: {state.company.company_name or '-'} ({state.company.symbol or '-'})",
        f"Company source: {state.company.source_name or '-'}",
        f"Company summary: {state.company.summary or '-'}",
        f"Portfolio holdings count: {int(portfolio['count'])}",
        f"Portfolio invested: {portfolio['invested']}",
        f"Portfolio current value: {portfolio['current_value']}",
        f"Portfolio profit/loss: {portfolio['pnl']}",
    ]
    if state.file.extracted_text:
        parts.append(f"Attached file name: {state.file.file_name}")
        parts.append(f"Attached file type: {state.file.file_type}")
        parts.append("Attached file text (truncated):\n" + state.file.extracted_text[:12000])
    return "\n".join(parts)


def _ask_cse_ai(question: str, state: CSEAIState, user_id: int) -> str:
    prompt = _clean_text(question)
    if not prompt:
        return "Type a question for CSE AI."
    if gemini_available():
        try:
            reply = get_gemini_response(
                prompt=f"Context:\n{_build_ai_context(state, user_id)}\n\nUser question:\n{prompt}",
                system_instruction="Answer simply, practically, and in an investor-friendly way. Use the attached file if present. If the data is incomplete, say so clearly.",
                temperature=0.35,
                max_tokens=1200,
            )
            if reply and str(reply).strip():
                return str(reply).strip()
            return "Gemini returned an empty response."
        except Exception as ex:
            return f"Gemini API error: {ex}"
    return _fallback_ai_reply(prompt, state, user_id)


def render_cse_dashboard(current_user: dict) -> None:
    _ensure_tables()
    user_id = safe_int(current_user.get("id"))
    state = _get_state()

    def save_and_notify(result: tuple[bool, str]) -> None:
        ok, msg = result
        if ok:
            notify_success(msg)
        else:
            notify_error(msg)

    with ui.column().classes("w-full gap-4"):
        with savex_ui.section_container(
            "CSE investing workspace",
            "Load the latest market data, search companies, manage your portfolio, and use one CSE AI chat with file upload in the same dashboard.",
        ):
            ui.label("This version uses alternative market sources inside cse_dashboard.py and does not use market_data.py or CSE scraping.").classes("text-sm sx-muted")

        with savex_ui.section_container("Latest Market", "Load the latest visible market data and get a quick market direction summary."):
            market_status = ui.label().classes("text-sm sx-muted")
            market_area = ui.column().classes("w-full gap-3")

            def render_market() -> None:
                market_status.text = f"Last loaded: {state.market.updated_at}"
                market_area.clear()
                with market_area:
                    with ui.row().classes("w-full gap-3 items-center flex-wrap"):
                        savex_ui.quick_action_button("Refresh Latest Market", "refresh", refresh_market)
                        if state.market.source_name:
                            ui.label(f"Source: {state.market.source_name}").classes("text-xs sx-muted")
                    with ui.element("div").classes("sx-kpi-grid"):
                        with ui.column().classes("sx-card p-3 gap-1"):
                            ui.label("Market Date").classes("text-sm font-semibold")
                            ui.label(f"{state.market.market_date} · {state.market.market_time}").classes("text-xl font-bold")
                        with ui.column().classes("sx-card p-3 gap-1"):
                            ui.label("ASPI").classes("text-sm font-semibold")
                            ui.label(f"{state.market.aspi:,.2f}" if state.market.aspi is not None else "Unavailable").classes("text-xl font-bold")
                        with ui.column().classes("sx-card p-3 gap-1"):
                            ui.label("S&P SL20").classes("text-sm font-semibold")
                            ui.label(f"{state.market.sl20:,.2f}" if state.market.sl20 is not None else "Unavailable").classes("text-xl font-bold")
                        with ui.column().classes("sx-card p-3 gap-1"):
                            ui.label("Turnover").classes("text-sm font-semibold")
                            ui.label(format_currency(state.market.turnover) if state.market.turnover is not None else "Unavailable").classes("text-xl font-bold")
                    with ui.column().classes("sx-card-soft p-3 gap-2"):
                        ui.label(state.market.status).classes("text-base font-bold")
                        ui.label(state.market.direction).classes("text-sm sx-muted")
                        ui.label(f"Volume: {format_currency(state.market.volume) if state.market.volume is not None else 'Unavailable'}").classes("text-sm")
                        ui.label(f"Trades: {int(state.market.trades) if state.market.trades is not None else 'Unavailable'}").classes("text-sm")
                        if state.market.error:
                            ui.label(state.market.error).classes("text-xs text-red-400")
                        if state.market.active_rows:
                            ui.separator()
                            ui.label("Visible movers").classes("text-sm font-semibold")
                            for row in state.market.active_rows[:8]:
                                with ui.row().classes("w-full justify-between gap-2"):
                                    ui.label(f"{row.get('symbol')} · {row.get('company')}").classes("text-sm")
                                    ui.label(format_currency(row.get("last_price")) if safe_float(row.get("last_price")) > 0 else "Unavailable").classes("text-sm font-bold")

            def refresh_market() -> None:
                nonlocal state
                state.market = _fetch_latest_market()
                _save_state(state)
                render_market()

            render_market()

        with ui.element("div").classes("sx-two-col"):
            with savex_ui.section_container("Company Lookup", "Search by company name or symbol and get the latest visible company data."):
                query = savex_ui.themed_input("Company or Symbol", value=state.company.query, placeholder="JKH / COMB / Sampath Bank")
                result_box = ui.column().classes("w-full gap-2")

                def render_company() -> None:
                    result_box.clear()
                    with result_box:
                        if state.company.error:
                            savex_ui.empty_state("Company data not loaded", state.company.error, "search_off")
                            return
                        if not state.company.query:
                            savex_ui.empty_state("No company selected", "Type a company name or symbol, then click Find Company.", "search")
                            return
                        with ui.column().classes("sx-card-soft p-3 gap-2"):
                            ui.label(f"{state.company.company_name or state.company.symbol}").classes("text-base font-bold")
                            ui.label(f"Symbol: {state.company.symbol or '-'}").classes("text-sm sx-muted")
                            savex_ui.metric_row("Latest visible price", format_currency(state.company.last_price) if state.company.last_price is not None else "Unavailable")
                            savex_ui.metric_row("Change", f"{state.company.change:.2f}" if state.company.change is not None else "Unavailable")
                            savex_ui.metric_row("Change %", f"{state.company.change_pct:.2f}%" if state.company.change_pct is not None else "Unavailable")
                            savex_ui.metric_row("Volume", format_currency(state.company.volume) if state.company.volume is not None else "Unavailable")
                            savex_ui.metric_row("Source", state.company.source_name or "-")
                            ui.label(state.company.summary or "No company summary available.").classes("text-sm")

                def find_company() -> None:
                    nonlocal state
                    state.company = _fetch_company_lookup(query.value)
                    _save_state(state)
                    render_company()

                savex_ui.quick_action_button("Find Company", "search", find_company)
                render_company()

            with savex_ui.section_container("Portfolio Management", "Track your own CSE holdings, invested amount, current value, and gain or loss."):
                symbol = savex_ui.themed_input("Symbol", placeholder="JKH.N0000")
                company_name = savex_ui.themed_input("Company Name", placeholder="John Keells Holdings")
                quantity = savex_ui.themed_input("Quantity", placeholder="0")
                average_buy_price = savex_ui.themed_input("Average Buy Price", placeholder="0.00")
                buy_date = savex_ui.themed_input("Buy Date", value=str(date.today().isoformat())).props("type=date")
                notes = savex_ui.themed_textarea("Notes", placeholder="Optional notes")
                portfolio_box = ui.column().classes("w-full gap-2")

                def render_portfolio() -> None:
                    portfolio_box.clear()
                    rows = _portfolio_rows(user_id)
                    summary = _portfolio_summary(user_id, state)
                    with portfolio_box:
                        with ui.element("div").classes("sx-kpi-grid"):
                            with ui.column().classes("sx-card p-3 gap-1"):
                                ui.label("Invested").classes("text-sm font-semibold")
                                ui.label(format_currency(summary["invested"])).classes("text-xl font-bold")
                            with ui.column().classes("sx-card p-3 gap-1"):
                                ui.label("Current Value").classes("text-sm font-semibold")
                                ui.label(format_currency(summary["current_value"])).classes("text-xl font-bold")
                            with ui.column().classes("sx-card p-3 gap-1"):
                                ui.label("Profit / Loss").classes("text-sm font-semibold")
                                ui.label(format_currency(summary["pnl"])).classes("text-xl font-bold")
                            with ui.column().classes("sx-card p-3 gap-1"):
                                ui.label("Return %").classes("text-sm font-semibold")
                                ui.label(f"{summary['pct']:.2f}%").classes("text-xl font-bold")
                        if not rows:
                            savex_ui.empty_state("No holdings saved", "Add your first holding here.", "account_balance_wallet")
                            return
                        for row in rows:
                            qty = safe_float(row.get("quantity"))
                            avg = safe_float(row.get("average_buy_price"))
                            quote = _fetch_company_lookup(str(row.get("symbol", "")))
                            current_price = safe_float(quote.last_price) if not quote.error else avg
                            market_value = qty * current_price
                            invested = qty * avg
                            pnl = market_value - invested
                            with ui.column().classes("sx-card-soft p-3 gap-2"):
                                with ui.row().classes("items-center justify-between w-full"):
                                    ui.label(f"{row['symbol']} · {row.get('company_name') or row['symbol']}").classes("text-sm font-bold")
                                    ui.button(icon="delete", on_click=lambda rid=row["id"]: (_delete_holding(rid), render_portfolio(), notify_info("Holding deleted."))).props("flat round color=negative")
                                savex_ui.metric_row("Quantity", f"{qty:.2f}")
                                savex_ui.metric_row("Average buy price", format_currency(avg))
                                savex_ui.metric_row("Current price", format_currency(current_price) if current_price > 0 else "Unavailable")
                                savex_ui.metric_row("Invested", format_currency(invested))
                                savex_ui.metric_row("Current value", format_currency(market_value))
                                savex_ui.metric_row("Profit / Loss", format_currency(pnl))
                                savex_ui.metric_row("Source", quote.source_name or "-")
                                if row.get("buy_date"):
                                    savex_ui.metric_row("Buy date", str(row.get("buy_date")))
                                if row.get("notes"):
                                    ui.label(str(row.get("notes"))).classes("text-xs sx-muted")

                savex_ui.quick_action_button(
                    "Save Holding",
                    "save",
                    lambda: (save_and_notify(_save_holding(user_id, symbol.value, company_name.value, quantity.value, average_buy_price.value, buy_date.value, notes.value)), render_portfolio()),
                )
                render_portfolio()

        with savex_ui.section_container("CSE AI", "Ask any CSE question in the same chat. You can also attach a PDF, Excel, Word, CSV, or TXT file and continue asking about that same file."):
            if gemini_available():
                ui.label("Gemini is ready.").classes("text-sm text-green-400")
            else:
                ui.label("Gemini is not available right now. Local fallback answers will be used.").classes("text-sm text-amber-400")

            file_status = ui.label().classes("text-sm sx-muted")
            chat_box = ui.column().classes("w-full gap-2")
            prompt = savex_ui.themed_textarea("Ask CSE AI", placeholder="Example: Compare JKH and COMB, summarize this PDF, explain my portfolio risk, or read this Excel file.")

            def render_chat() -> None:
                if state.file.file_name:
                    file_status.text = f"Attached file: {state.file.file_name} ({state.file.file_type})"
                else:
                    file_status.text = "No file attached. Supported: PDF, Excel (.xlsx), Word (.docx), CSV, TXT."
                chat_box.clear()
                with chat_box:
                    if not state.chat:
                        savex_ui.empty_state("No CSE AI chat yet", "Ask a market, company, portfolio, or file question here.", "smart_toy")
                        return
                    for item in state.chat:
                        tone = "rgba(109,93,246,0.16)" if item["role"] == "user" else "rgba(0,194,255,0.14)"
                        with ui.column().classes("p-3 gap-1 rounded-xl w-full").style(f"background:{tone}; border:1px solid rgba(255,255,255,0.08);"):
                            ui.label("You" if item["role"] == "user" else "CSE AI").classes("text-xs font-bold")
                            ui.label(item["message"]).classes("text-sm whitespace-pre-wrap")

            async def on_upload(e) -> None:
                nonlocal state
                try:
                    file_name, raw = _read_upload_bytes(e)
                    if not file_name or not raw:
                        raise RuntimeError("Could not read the uploaded file.")
                    attachment, text = _extract_file_text(file_name, raw)
                    if not text.strip():
                        raise RuntimeError("The uploaded file did not contain readable text.")
                    state.file = attachment
                    state.chat.append({"role": "assistant", "message": f"I loaded '{attachment.file_name}'. You can now ask me to summarize it, explain it, or answer questions from it in this same chat."})
                    if attachment.warnings:
                        state.chat.append({"role": "assistant", "message": "File warnings: " + "; ".join(attachment.warnings)})
                    _save_state(state)
                    render_chat()
                    notify_success("File attached to CSE AI chat.")
                except Exception as ex:
                    notify_error(str(ex))

            ui.upload(on_upload=on_upload, auto_upload=True, multiple=False).props("accept=.pdf,.xlsx,.docx,.csv,.txt max-file-size=12000000").classes("w-full")

            def send_ai() -> None:
                nonlocal state
                question = str(prompt.value or "").strip()
                if not question:
                    notify_warning("Type a question for CSE AI.")
                    return
                state.chat.append({"role": "user", "message": question})
                reply = _ask_cse_ai(question, state, user_id)
                state.chat.append({"role": "assistant", "message": reply})
                prompt.value = ""
                _save_state(state)
                render_chat()

            render_chat()
            with ui.row().classes("w-full gap-2 flex-wrap"):
                for hint in QUESTION_HINTS:
                    ui.button(hint, on_click=lambda h=hint: (setattr(prompt, "value", h), send_ai())).props("outline no-caps dense")
            savex_ui.quick_action_button("Send to CSE AI", "send", send_ai)

        with savex_ui.section_container("Investment Guidance", "Get practical, beginner-friendly help before investing in a CSE company."):
            guidance = ui.column().classes("w-full gap-2")

            def render_guidance() -> None:
                guidance.clear()
                portfolio = _portfolio_summary(user_id, state)
                with guidance:
                    with ui.column().classes("sx-card-soft p-3 gap-2"):
                        tips: list[str] = []
                        if state.market.aspi is None:
                            tips.append("Latest index values are not loaded yet. Refresh the market before making a decision.")
                        else:
                            tips.append(state.market.direction)
                        if state.company.symbol:
                            tips.append(f"Review {state.company.symbol} carefully. Do not rely only on the latest visible price; also check company reports and business risks.")
                        if portfolio["count"] > 0:
                            tips.append(f"You have {int(portfolio['count'])} saved holding(s). Compare new ideas against your current portfolio concentration and risk.")
                        if state.file.extracted_text:
                            tips.append(f"You already attached '{state.file.file_name}'. Ask CSE AI to summarize risks, profitability, debt, or red flags from it.")
                        for tip in tips:
                            ui.label("• " + tip).classes("text-sm")

            render_guidance()
