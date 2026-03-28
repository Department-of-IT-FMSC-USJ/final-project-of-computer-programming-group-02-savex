from __future__ import annotations

import os

from nicegui import ui

import ui as savex_ui
from utils import (
    APP_NAME,
    APP_TAGLINE,
    authenticate_user,
    get_default_dashboard_route,
    notify_error,
    notify_info,
    notify_success,
    set_current_user,
)


def _render_logo(image_class: str, fallback_class: str) -> None:
    if os.path.exists("assets/logo.png"):
        ui.image("assets/logo.png").classes(image_class)
    else:
        with ui.element("div").classes(fallback_class):
            ui.label("SX")


def _feature_item(icon_name: str, text: str) -> None:
    with ui.element("div").classes("sx-auth-point"):
        with ui.element("div").classes("sx-auth-point-icon"):
            ui.icon(icon_name, size="18px")
        ui.label(text).classes("text-sm").style("color: var(--sx-main-text); line-height:1.55;")


def render_login_page() -> None:
    savex_ui.inject_auth_styles()

    with ui.element("div").classes("sx-auth-page"):
        with ui.element("div").classes("sx-auth-wrap"):
            with ui.element("div").classes("sx-auth-grid"):
                with ui.element("div").classes("sx-auth-panel"):
                    with ui.column().classes("gap-6"):
                        with ui.element("div").classes("sx-auth-tag"):
                            ui.icon("verified_user", size="16px")
                            ui.label("Secure SaveX access")

                        with ui.row().classes("sx-auth-brand"):
                            _render_logo("sx-auth-logo", "sx-auth-logo-fallback")
                            with ui.column().classes("gap-0"):
                                ui.label(APP_NAME).classes("sx-auth-brand-title")
                                ui.label(APP_TAGLINE).classes("sx-auth-brand-subtitle")

                        ui.label("Welcome back").classes("sx-auth-headline")
                        ui.label("Sign in to continue to your dashboards, records, and profile settings.").classes("sx-auth-copy")

                    with ui.column().classes("sx-auth-points"):
                        _feature_item("payments", "Track income, expenses, savings, and loans from one workspace.")
                        _feature_item("school", "Use guided financial learning and dashboard insights.")
                        _feature_item("person", "Keep profile settings and dashboard preferences in one place.")

                with ui.card().classes("sx-auth-card"):
                    ui.label("Sign In").classes("sx-auth-card-title")
                    ui.label("Enter your account details below.").classes("sx-auth-card-subtitle")

                    email = savex_ui.themed_input("Email Address", placeholder="example@email.com").props("type=email")
                    password = savex_ui.themed_input("Password", password=True, password_toggle_button=True)

                    remember_me = ui.checkbox("Keep me signed in on this device").classes("sx-check")

                    def handle_login() -> None:
                        email_value = (email.value or "").strip().lower()
                        password_value = password.value or ""

                        ok, user, message = authenticate_user(email_value, password_value)
                        if not ok:
                            notify_error(message)
                            return

                        set_current_user(user)
                        notify_success("Login successful.")
                        ui.navigate.to(get_default_dashboard_route(user["id"]))

                    with ui.column().classes("sx-auth-actions"):
                        with ui.button(on_click=handle_login).props("unelevated no-caps").classes("sx-auth-submit"):
                            ui.icon("login")
                            ui.label("Sign In")

                        with ui.element("div").classes("sx-auth-link-row"):
                            ui.label("Don’t have an account yet?")
                            ui.link("Create one", "/register").classes("sx-auth-link")

                        with ui.element("div").classes("sx-auth-link-row"):
                            ui.link("Back to home", "/").style("color: var(--sx-muted-text);")
