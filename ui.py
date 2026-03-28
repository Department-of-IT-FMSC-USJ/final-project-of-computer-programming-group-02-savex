from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Iterator, Optional

from nicegui import app, ui

from utils import (
    APP_NAME,
    APP_TAGLINE,
    INFO_COLOR,
    PRIMARY_COLOR,
    SECONDARY_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
    DANGER_COLOR,
    format_datetime_now,
    initials,
    clear_current_user,
    get_recent_notifications,
)


def _user_storage() -> dict:
    try:
        return app.storage.user
    except Exception:
        return {}


def get_theme_mode() -> str:
    return str(_user_storage().get("theme_mode", "light")).lower()


def set_theme_mode(mode: str) -> None:
    _user_storage()["theme_mode"] = "light" if str(mode).lower() == "light" else "dark"


def get_sidebar_collapsed() -> bool:
    return bool(_user_storage().get("sidebar_collapsed", False))


def set_sidebar_collapsed(value: bool) -> None:
    _user_storage()["sidebar_collapsed"] = bool(value)


def get_theme_tokens() -> dict[str, str]:
    if get_theme_mode() == "dark":
        return {
            "page_bg": "#07101F",
            "sidebar_bg": "#0A1428",
            "sidebar_border": "#1E3153",
            "main_text": "#F8FAFC",
            "muted_text": "#A5B4D4",
            "soft_text": "#8092B7",
            "card_bg": "#0C1830",
            "card_bg_soft": "#111F3B",
            "card_border": "#22385E",
            "input_bg": "#0A1630",
            "input_border": "#304A76",
            "shadow": "0 14px 36px rgba(0,0,0,0.28)",
        }
    return {
        "page_bg": "#F4F7FB",
        "sidebar_bg": "#FFFFFF",
        "sidebar_border": "#E4EAF3",
        "main_text": "#14223B",
        "muted_text": "#61728E",
        "soft_text": "#8A9AB5",
        "card_bg": "#FFFFFF",
        "card_bg_soft": "#F8FBFF",
        "card_border": "#DCE5F1",
        "input_bg": "#FFFFFF",
        "input_border": "#CDD8E7",
        "shadow": "0 12px 28px rgba(15,23,42,0.08)",
    }


def inject_global_styles() -> None:
    t = get_theme_tokens()
    ui.add_head_html(
        f"""
        <style>
        :root {{
            --sx-page-bg: {t["page_bg"]};
            --sx-sidebar-bg: {t["sidebar_bg"]};
            --sx-sidebar-border: {t["sidebar_border"]};
            --sx-main-text: {t["main_text"]};
            --sx-muted-text: {t["muted_text"]};
            --sx-soft-text: {t["soft_text"]};
            --sx-card-bg: {t["card_bg"]};
            --sx-card-bg-soft: {t["card_bg_soft"]};
            --sx-card-border: {t["card_border"]};
            --sx-input-bg: {t["input_bg"]};
            --sx-input-border: {t["input_border"]};
            --sx-shadow: {t["shadow"]};
        }}
        html, body, .nicegui-content {{
            background: var(--sx-page-bg);
            color: var(--sx-main-text);
            font-family: Inter, system-ui, sans-serif;
        }}
        body {{ margin: 0; }}
        .sx-shell {{
            min-height: 100vh;
            display: flex;
            width: 100%;
            background: var(--sx-page-bg);
        }}
        .sx-sidebar {{
            background: var(--sx-sidebar-bg);
            border-right: 1px solid var(--sx-sidebar-border);
            position: sticky;
            top: 0;
            height: 100vh;
            overflow-y: auto;
        }}
        .sx-sidebar-expanded {{ width: 280px; }}
        .sx-sidebar-collapsed {{ width: 88px; }}
        .sx-main {{
            flex: 1;
            min-width: 0;
            padding: 16px 18px;
        }}
        .sx-content-wrap {{
            width: 100%;
            max-width: 1380px;
            margin: 0 auto;
        }}
        .sx-card {{
            background: var(--sx-card-bg);
            border: 1px solid var(--sx-card-border);
            border-radius: 18px;
            box-shadow: var(--sx-shadow);
        }}
        .sx-card-soft {{
            background: var(--sx-card-bg-soft);
            border: 1px solid var(--sx-card-border);
            border-radius: 14px;
        }}
        .sx-muted {{ color: var(--sx-muted-text); }}
        .sx-page-title {{
            font-size: 1.8rem;
            font-weight: 800;
            line-height: 1.1;
            color: var(--sx-main-text);
        }}
        .sx-page-subtitle {{
            font-size: 0.98rem;
            color: var(--sx-muted-text);
        }}
        .sx-stat-value {{
            font-size: 1.65rem;
            line-height: 1;
            font-weight: 800;
            color: var(--sx-main-text);
        }}
        .sx-nav-btn {{
            width: 100%;
            justify-content: flex-start;
            gap: 12px;
            border-radius: 14px;
            padding: 10px 14px;
            text-transform: none;
            font-weight: 700;
        }}
        .sx-field {{ width: 100%; }}
        .sx-field .q-field__control {{
            border-radius: 12px !important;
            background: var(--sx-input-bg) !important;
            color: var(--sx-main-text) !important;
            min-height: 46px !important;
        }}
        .sx-field .q-field__native,
        .sx-field input,
        .sx-field textarea {{
            color: var(--sx-main-text) !important;
            font-size: 0.95rem;
        }}
        .sx-field .q-field__label {{
            color: var(--sx-muted-text) !important;
            font-weight: 600;
        }}
        .sx-field.q-field--outlined .q-field__control:before,
        .sx-field.q-field--outlined .q-field__control:after {{
            border-color: var(--sx-input-border) !important;
        }}
        .sx-field.q-field--focused .q-field__control:after {{
            border-color: {PRIMARY_COLOR} !important;
            border-width: 2px !important;
        }}
        .sx-field .q-icon {{ color: var(--sx-muted-text) !important; }}
        .sx-switch .q-toggle__label,
        .sx-check .q-checkbox__label {{
            color: var(--sx-main-text) !important;
        }}
        .sx-banner {{
            background: linear-gradient(135deg, {PRIMARY_COLOR}, {SECONDARY_COLOR});
            color: white;
            border-radius: 20px;
            box-shadow: 0 16px 32px rgba(47,95,208,0.22);
        }}
        .sx-logo-fallback {{
            width: 58px;
            height: 58px;
            border-radius: 18px;
            display: flex;
            align-items: center;
            justify-content: center;
            background: linear-gradient(135deg, {PRIMARY_COLOR}, {SECONDARY_COLOR});
            color: white;
            font-size: 1.2rem;
            font-weight: 900;
        }}
        .sx-brand-logo {{
            width: 58px;
            height: 58px;
            border-radius: 18px;
            object-fit: contain;
        }}
        .sx-sidebar-brand-name {{
            font-size: 1.8rem;
            font-weight: 800;
            line-height: 1;
            color: var(--sx-main-text);
        }}
        .sx-sidebar-brand-tag {{
            color: var(--sx-muted-text);
            font-size: 0.92rem;
            line-height: 1.35;
        }}
        .sx-kpi-grid {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 14px;
            width: 100%;
        }}
        .sx-two-col {{
            display: grid;
            grid-template-columns: minmax(0, 1.15fr) minmax(320px, 0.85fr);
            gap: 16px;
            width: 100%;
        }}
        .sx-two-col-even {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 16px;
            width: 100%;
        }}
        @media (max-width: 1200px) {{
            .sx-kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
            .sx-two-col, .sx-two-col-even {{ grid-template-columns: 1fr; }}
        }}
        @media (max-width: 720px) {{
            .sx-main {{ padding: 12px; }}
            .sx-kpi-grid {{ grid-template-columns: 1fr; }}
            .sx-page-title {{ font-size: 1.55rem; }}
        }}
        </style>
        """,
        shared=True,
    )




def inject_auth_styles() -> None:
    inject_global_styles()
    t = get_theme_tokens()
    ui.add_head_html(
        f"""
        <style>
        .sx-auth-page {{
            min-height: 100vh;
            background: var(--sx-page-bg);
            padding: 20px;
        }}
        .sx-auth-wrap {{
            width: 100%;
            max-width: 1260px;
            margin: 0 auto;
            min-height: calc(100vh - 40px);
            display: flex;
            align-items: center;
            justify-content: center;
        }}
        .sx-auth-grid {{
            width: 100%;
            display: grid;
            grid-template-columns: minmax(320px, 1fr) minmax(360px, 520px);
            gap: 20px;
            align-items: stretch;
        }}
        .sx-auth-panel {{
            background: linear-gradient(180deg, rgba(109,93,246,0.10), rgba(0,194,255,0.04)), var(--sx-card-bg-soft);
            border: 1px solid var(--sx-card-border);
            border-radius: 24px;
            box-shadow: var(--sx-shadow);
            padding: 28px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            min-height: 560px;
        }}
        .sx-auth-card {{
            background: var(--sx-card-bg);
            border: 1px solid var(--sx-card-border);
            border-radius: 24px;
            box-shadow: var(--sx-shadow);
            padding: 28px;
            min-height: 560px;
        }}
        .sx-auth-tag {{
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 7px 12px;
            border-radius: 999px;
            background: rgba(109,93,246,0.10);
            border: 1px solid rgba(109,93,246,0.22);
            color: {PRIMARY_COLOR};
            font-weight: 800;
            width: fit-content;
        }}
        .sx-auth-brand {{
            display: flex;
            align-items: center;
            gap: 14px;
        }}
        .sx-auth-logo {{
            width: 64px;
            height: 64px;
            border-radius: 18px;
            object-fit: contain;
            border: 1px solid var(--sx-card-border);
            background: var(--sx-card-bg);
        }}
        .sx-auth-logo-fallback {{
            width: 64px;
            height: 64px;
            border-radius: 18px;
            display: flex;
            align-items: center;
            justify-content: center;
            background: linear-gradient(135deg, {PRIMARY_COLOR}, {SECONDARY_COLOR});
            color: white;
            font-size: 1.3rem;
            font-weight: 900;
        }}
        .sx-auth-brand-title {{
            font-size: 2rem;
            line-height: 1;
            font-weight: 900;
            color: var(--sx-main-text);
        }}
        .sx-auth-brand-subtitle {{
            color: var(--sx-muted-text);
            font-size: 1rem;
            line-height: 1.35;
        }}
        .sx-auth-headline {{
            font-size: 3rem;
            line-height: 1.05;
            font-weight: 900;
            color: var(--sx-main-text);
            margin-top: 8px;
        }}
        .sx-auth-copy {{
            color: var(--sx-muted-text);
            font-size: 1.1rem;
            line-height: 1.8;
            max-width: 42rem;
        }}
        .sx-auth-points {{
            display: flex;
            flex-direction: column;
            gap: 14px;
            margin-top: 12px;
        }}
        .sx-auth-point {{
            display: flex;
            align-items: flex-start;
            gap: 12px;
            padding: 14px 16px;
            border-radius: 16px;
            background: rgba(255,255,255,0.02);
            border: 1px solid var(--sx-card-border);
        }}
        .sx-auth-point-icon {{
            width: 36px;
            height: 36px;
            border-radius: 12px;
            display: flex;
            align-items: center;
            justify-content: center;
            background: rgba(109,93,246,0.14);
            color: {PRIMARY_COLOR};
            flex: 0 0 36px;
        }}
        .sx-auth-card-title {{
            color: var(--sx-main-text);
            font-size: 2.1rem;
            font-weight: 900;
            line-height: 1.05;
        }}
        .sx-auth-card-subtitle {{
            color: var(--sx-muted-text);
            font-size: 1rem;
            margin-bottom: 10px;
        }}
        .sx-auth-form-grid-2 {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 14px;
            width: 100%;
        }}
        .sx-auth-actions {{
            display: flex;
            flex-direction: column;
            gap: 14px;
            margin-top: 8px;
        }}
        .sx-auth-submit {{
            width: 100%;
            justify-content: center;
            background: linear-gradient(135deg, {PRIMARY_COLOR}, {SECONDARY_COLOR}) !important;
            color: white !important;
            border-radius: 14px !important;
            min-height: 50px;
            font-weight: 900;
            box-shadow: 0 14px 28px rgba(47,95,208,0.22);
        }}
        .sx-auth-link-row {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: center;
            gap: 8px;
            color: var(--sx-muted-text);
            font-size: 0.97rem;
        }}
        .sx-auth-link {{
            color: {PRIMARY_COLOR};
            font-weight: 800;
            cursor: pointer;
        }}
        @media (max-width: 980px) {{
            .sx-auth-grid {{
                grid-template-columns: 1fr;
            }}
            .sx-auth-panel, .sx-auth-card {{
                min-height: unset;
            }}
            .sx-auth-headline {{
                font-size: 2.3rem;
            }}
        }}
        @media (max-width: 680px) {{
            .sx-auth-page {{
                padding: 12px;
            }}
            .sx-auth-wrap {{
                min-height: calc(100vh - 24px);
            }}
            .sx-auth-panel, .sx-auth-card {{
                padding: 18px;
                border-radius: 18px;
            }}
            .sx-auth-form-grid-2 {{
                grid-template-columns: 1fr;
            }}
            .sx-auth-headline {{
                font-size: 2rem;
            }}
            .sx-auth-brand-title {{
                font-size: 1.7rem;
            }}
        }}
        </style>
        """,
        shared=True,
    )

def themed_input(label: str, value: str = "", **kwargs):
    return ui.input(label, value=value, **kwargs).props("outlined").classes("sx-field")


def themed_select(options, value=None, label: str = ""):
    return ui.select(options, value=value, label=label).props("outlined").classes("sx-field")


def themed_textarea(label: str, value: str = "", **kwargs):
    return ui.textarea(label, value=value, **kwargs).props("outlined").classes("sx-field")


def info_pill(text: str, tone: str = "info") -> None:
    colors = {
        "info": INFO_COLOR,
        "success": SUCCESS_COLOR,
        "warning": WARNING_COLOR,
        "danger": DANGER_COLOR,
        "primary": PRIMARY_COLOR,
    }
    color = colors.get(tone, INFO_COLOR)
    ui.label(text).style(
        f"display:inline-flex;align-items:center;padding:4px 10px;border-radius:999px;"
        f"background:{color}18;color:{color};border:1px solid {color}40;font-size:12px;font-weight:800;"
    )


def metric_row(label: str, value: str, value_color: Optional[str] = None, strong: bool = False) -> None:
    t = get_theme_tokens()
    with ui.row().classes("items-center justify-between w-full gap-4"):
        ui.label(label).classes("text-sm sx-muted")
        ui.label(value).classes("text-sm font-bold" if strong else "text-sm font-semibold").style(
            f"color:{value_color or t['main_text']};"
        )


def quick_action_button(label: str, icon_name: str, on_click: Callable) -> None:
    with ui.button(on_click=on_click).props("unelevated no-caps").style(
        f"background: linear-gradient(135deg, {PRIMARY_COLOR}, {SECONDARY_COLOR});"
        f" color:white; border-radius:12px; padding:8px 16px; font-weight:800;"
    ):
        ui.icon(icon_name)
        ui.label(label)


def stat_card(title: str, value: str, subtitle: str, icon_name: str, chip_text: Optional[str] = None) -> None:
    with ui.column().classes("sx-card p-3 gap-2 w-full"):
        with ui.row().classes("items-center justify-between w-full"):
            with ui.row().classes("items-center gap-3"):
                with ui.element("div").style(
                    "width:36px;height:36px;border-radius:12px;display:flex;align-items:center;"
                    "justify-content:center;background:rgba(109,93,246,0.12);border:1px solid rgba(109,93,246,0.24);"
                ):
                    ui.icon(icon_name).style(f"color:{PRIMARY_COLOR}")
                ui.label(title).classes("text-sm font-semibold sx-muted")
            if chip_text:
                info_pill(chip_text, "info")
        ui.label(value).classes("sx-stat-value")
        ui.label(subtitle).classes("text-xs sx-muted")


def wealth_card(title: str, value: str, subtitle: str) -> None:
    t = get_theme_tokens()
    with ui.column().classes("sx-card p-3 gap-1 w-full"):
        ui.label(title).classes("text-sm font-semibold sx-muted")
        ui.label(value).classes("text-[1.45rem] font-extrabold leading-none").style(f"color:{t['main_text']}")
        ui.label(subtitle).classes("text-xs sx-muted")


def investment_card(title: str, description: str, button_text: str, on_click: Callable) -> None:
    t = get_theme_tokens()
    with ui.column().classes("sx-card p-4 gap-3 w-[250px] max-w-full"):
        ui.label(title).classes("text-base font-bold").style(f"color:{t['main_text']}")
        ui.label(description).classes("text-sm sx-muted")
        ui.button(button_text, on_click=on_click).props("unelevated no-caps").style(
            f"background:{PRIMARY_COLOR};color:white;border-radius:12px;"
        )


def calculator_preview(title: str, on_click: Callable) -> None:
    t = get_theme_tokens()
    with ui.column().classes("sx-card-soft p-4 gap-2 min-w-[200px]"):
        ui.label(title).classes("text-sm font-bold").style(f"color:{t['main_text']}")
        ui.label("Open calculator").classes("text-xs sx-muted")
        ui.button("Open", icon="calculate", on_click=on_click).props("flat no-caps").style(f"color:{PRIMARY_COLOR}")


def feature_card(icon_name: str, title: str, description: str, on_click: Callable) -> None:
    t = get_theme_tokens()
    with ui.column().classes("sx-card p-4 gap-3 w-[225px] max-w-full"):
        with ui.row().classes("items-center gap-3"):
            with ui.element("div").style(
                "width:42px;height:42px;border-radius:12px;display:flex;align-items:center;"
                "justify-content:center;background:rgba(109,93,246,0.12);border:1px solid rgba(109,93,246,0.24);"
            ):
                ui.icon(icon_name).style(f"color:{PRIMARY_COLOR}")
            ui.label(title).classes("text-sm font-bold").style(f"color:{t['main_text']}")
        ui.label(description).classes("text-sm sx-muted")
        ui.button("Open", on_click=on_click).props("flat no-caps").style(f"color:{PRIMARY_COLOR}")


def market_activity_item(title: str, description: str, tag: Optional[str] = None) -> None:
    with ui.column().classes("sx-card-soft p-3 gap-2 w-full"):
        with ui.row().classes("items-center justify-between w-full gap-2"):
            ui.label(title).classes("text-sm font-bold")
            if tag:
                info_pill(tag, "info")
        ui.label(description).classes("text-xs sx-muted")


def insight_card(title: str, message: str, icon_name: str = "lightbulb") -> None:
    t = get_theme_tokens()
    with ui.row().classes("sx-card p-4 items-start gap-4 w-full"):
        with ui.element("div").style(
            "width:42px;height:42px;border-radius:14px;display:flex;align-items:center;"
            "justify-content:center;background:rgba(0,194,255,0.12);border:1px solid rgba(0,194,255,0.24);"
        ):
            ui.icon(icon_name).style(f"color:{SECONDARY_COLOR}")
        with ui.column().classes("gap-1"):
            ui.label(title).classes("text-base font-bold").style(f"color:{t['main_text']}")
            ui.label(message).classes("text-sm sx-muted")


@contextmanager
def section_container(title: str, subtitle: Optional[str] = None) -> Iterator[None]:
    t = get_theme_tokens()
    with ui.column().classes("sx-card p-5 gap-4 w-full"):
        with ui.column().classes("gap-1"):
            ui.label(title).classes("text-xl font-extrabold").style(f"color:{t['main_text']}")
            if subtitle:
                ui.label(subtitle).classes("text-sm sx-muted")
        yield


def empty_state(title: str, message: str, icon_name: str = "inbox") -> None:
    t = get_theme_tokens()
    with ui.column().classes("sx-card p-8 items-center gap-3 w-full"):
        ui.icon(icon_name).classes("text-4xl").style(f"color:{t['muted_text']}")
        ui.label(title).classes("text-lg font-bold").style(f"color:{t['main_text']}")
        ui.label(message).classes("text-sm sx-muted text-center")


def build_footer() -> None:
    with ui.row().classes("items-center justify-between w-full mt-2 px-1"):
        ui.label("SaveX © 2026").classes("text-xs sx-muted")
        ui.label("Personal financial workspace").classes("text-xs sx-muted")


def _nav_items():
    return [
        ("/dashboard/home", {"title": "Home Dashboard", "icon": "home"}),
        ("/dashboard/finance", {"title": "Finance Dashboard", "icon": "payments"}),
        ("/dashboard/loan", {"title": "Loan Dashboard", "icon": "request_quote"}),
        ("/dashboard/deposit", {"title": "Deposit Dashboard", "icon": "account_balance"}),
        ("/dashboard/government", {"title": "Government Dashboard", "icon": "policy"}),
        ("/dashboard/cse", {"title": "CSE Dashboard", "icon": "trending_up"}),
        ("/dashboard/profile", {"title": "Profile Dashboard", "icon": "person"}),
    ]


def _toggle_sidebar(route: str) -> None:
    set_sidebar_collapsed(not get_sidebar_collapsed())
    ui.navigate.to(route)


def _toggle_theme(route: str) -> None:
    set_theme_mode("light" if get_theme_mode() == "dark" else "dark")
    ui.navigate.to(route)


def _logout() -> None:
    clear_current_user()
    ui.notify("Logged out successfully.", type="positive")
    ui.navigate.to("/login")


def _brand_block(collapsed: bool) -> None:
    with ui.row().classes("items-start gap-3 w-full"):
        try:
            import os
            if os.path.exists("assets/logo.png"):
                ui.image("assets/logo.png").classes("sx-brand-logo")
            else:
                with ui.element("div").classes("sx-logo-fallback"):
                    ui.label("SX")
        except Exception:
            with ui.element("div").classes("sx-logo-fallback"):
                ui.label("SX")

        if not collapsed:
            with ui.column().classes("gap-0"):
                ui.label(APP_NAME).classes("sx-sidebar-brand-name")
                ui.label(APP_TAGLINE).classes("sx-sidebar-brand-tag")


def build_shell_page(
    page_title: str,
    page_subtitle: str,
    current_route: str,
    content_renderer: Callable[[dict], None],
    current_user: dict,
) -> None:
    inject_global_styles()
    collapsed = get_sidebar_collapsed()
    t = get_theme_tokens()

    with ui.row().classes("sx-shell no-wrap w-full"):
        with ui.column().classes(
            f"sx-sidebar {'sx-sidebar-expanded' if not collapsed else 'sx-sidebar-collapsed'} gap-3 p-4"
        ):
            _brand_block(collapsed)
            ui.separator().style(f"border-color:{t['card_border']}; margin:10px 0 6px 0;")

            for route, meta in _nav_items():
                active = route == current_route
                bg = f"linear-gradient(135deg, {PRIMARY_COLOR}, {SECONDARY_COLOR})" if active else "transparent"
                fg = "white" if active else t["main_text"]
                with ui.button(on_click=lambda r=route: ui.navigate.to(r)).props("flat no-caps").classes("sx-nav-btn").style(
                    f"background:{bg}; color:{fg};"
                ):
                    ui.icon(meta["icon"])
                    if not collapsed:
                        ui.label(meta["title"])

            ui.space()

            if not collapsed:
                with ui.column().classes("sx-card-soft p-3 gap-2"):
                    ui.label("Need a quick action?").classes("text-sm font-bold")
                    ui.label("Use Finance for daily money tracking and Profile for settings.").classes("text-xs sx-muted")
                ui.button("Logout", icon="logout", on_click=_logout).props("outline no-caps").style(
                    "margin-top:8px; border-radius:12px;"
                )

        with ui.column().classes("sx-main gap-4"):
            with ui.element("div").classes("sx-content-wrap"):
                with ui.column().classes("gap-4 w-full"):
                    with ui.row().classes("items-center justify-between w-full gap-3"):
                        with ui.row().classes("items-center gap-3"):
                            ui.button(
                                icon="menu" if not collapsed else "menu_open",
                                on_click=lambda: _toggle_sidebar(current_route),
                            ).props("flat round")
                            with ui.column().classes("gap-0"):
                                ui.label(page_title).classes("sx-page-title")
                                ui.label(page_subtitle).classes("sx-page-subtitle")

                        with ui.row().classes("items-center gap-2"):
                            ui.button(
                                icon="dark_mode" if get_theme_mode() == "dark" else "light_mode",
                                on_click=lambda: _toggle_theme(current_route),
                            ).props("flat round")

                            with ui.button(icon="notifications").props("flat round"):
                                with ui.menu().classes("sx-card p-3 w-80"):
                                    ui.label("Recent notifications").classes("text-sm font-bold")
                                    notifications = get_recent_notifications(current_user["id"], 5) or []
                                    if notifications:
                                        for item in notifications:
                                            with ui.column().classes("gap-0 py-2"):
                                                ui.label(item["title"]).classes("text-sm font-semibold")
                                                ui.label(item["message"]).classes("text-xs sx-muted")
                                    else:
                                        ui.label("No notifications yet.").classes("text-xs sx-muted")

                            with ui.button().props("flat no-caps"):
                                with ui.row().classes("items-center gap-2"):
                                    with ui.element("div").style(
                                        f"width:38px;height:38px;border-radius:12px;background:linear-gradient(135deg, {PRIMARY_COLOR}, {SECONDARY_COLOR});display:flex;align-items:center;justify-content:center;"
                                    ):
                                        ui.label(initials(current_user.get("full_name", "User"))).classes("text-white text-sm font-bold")
                                    if not collapsed:
                                        ui.label(current_user.get("full_name", "User")).classes("text-sm font-semibold")

                                with ui.menu().classes("sx-card p-2 w-56"):
                                    ui.menu_item("Profile", lambda: ui.navigate.to("/dashboard/profile"))
                                    ui.menu_item("Finance", lambda: ui.navigate.to("/dashboard/finance"))
                                    ui.menu_item("Logout", _logout)

                    with ui.row().classes("sx-banner p-5 items-center justify-between w-full"):
                        with ui.column().classes("gap-1"):
                            ui.label(page_title).classes("text-2xl font-extrabold text-white")
                            ui.label(page_subtitle).classes("text-sm").style("color:rgba(255,255,255,0.9)")
                            ui.label(format_datetime_now()).classes("text-xs").style("color:rgba(255,255,255,0.8)")

                        try:
                            import os
                            if os.path.exists("assets/logo.png"):
                                ui.image("assets/logo.png").style("width:96px;height:52px;object-fit:contain;")
                        except Exception:
                            pass

                    content_renderer(current_user)

                    try:
                        import chatbot_widget
                        if hasattr(chatbot_widget, "build_chatbot_widget"):
                            chatbot_widget.build_chatbot_widget(current_user)
                    except Exception:
                        pass

                    build_footer()
