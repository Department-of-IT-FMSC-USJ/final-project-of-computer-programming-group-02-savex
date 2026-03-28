from __future__ import annotations

import os

from nicegui import ui

import ui as savex_ui
from utils import (
    APP_NAME,
    APP_TAGLINE,
    create_user,
    get_default_dashboard_route,
    get_user_by_email,
    notify_error,
    notify_success,
    password_strength_label,
    set_current_user,
    validate_birth_date,
    validate_current_status,
    validate_email,
    validate_full_name,
    validate_password,
    validate_phone,
)

STATUS_OPTIONS = [
    "Student", "School Student", "Undergraduate", "Postgraduate", "Employed",
    "Self-Employed", "Business Owner", "Freelancer", "Unemployed", "Other",
]
GENDER_OPTIONS = ["Male", "Female", "Prefer not to say"]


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


def render_register_page() -> None:
    savex_ui.inject_auth_styles()

    with ui.element("div").classes("sx-auth-page"):
        with ui.element("div").classes("sx-auth-wrap"):
            with ui.element("div").classes("sx-auth-grid"):
                with ui.element("div").classes("sx-auth-panel"):
                    with ui.column().classes("gap-6"):
                        with ui.element("div").classes("sx-auth-tag"):
                            ui.icon("badge", size="16px")
                            ui.label("Build your SaveX profile")

                        with ui.row().classes("sx-auth-brand"):
                            _render_logo("sx-auth-logo", "sx-auth-logo-fallback")
                            with ui.column().classes("gap-0"):
                                ui.label(APP_NAME).classes("sx-auth-brand-title")
                                ui.label(APP_TAGLINE).classes("sx-auth-brand-subtitle")

                        ui.label("Create your account").classes("sx-auth-headline")
                        ui.label("Register with practical details so SaveX can fit your financial situation better.").classes("sx-auth-copy")

                    with ui.column().classes("sx-auth-points"):
                        _feature_item("account_box", "Create a stronger profile with contact and personal details.")
                        _feature_item("event", "Choose your birthday from a proper date picker.")
                        _feature_item("verified_user", "Use better validation for email, phone, and password.")

                with ui.card().classes("sx-auth-card"):
                    ui.label("Create Account").classes("sx-auth-card-title")
                    ui.label("Fill in your details below.").classes("sx-auth-card-subtitle")

                    full_name = savex_ui.themed_input("Full Name", placeholder="First and last name")
                    email = savex_ui.themed_input("Email Address", placeholder="example@email.com").props("type=email")

                    with ui.element("div").classes("sx-auth-form-grid-2"):
                        phone = savex_ui.themed_input("Phone Number", placeholder="+94XXXXXXXXX")
                        birth_date = savex_ui.themed_input("Birthday").props("type=date")
                        gender = savex_ui.themed_select(GENDER_OPTIONS, value="Prefer not to say", label="Gender")
                        current_status = savex_ui.themed_select(STATUS_OPTIONS, value="Student", label="Current Status")

                    password = savex_ui.themed_input("Password", password=True, password_toggle_button=True)
                    confirm_password = savex_ui.themed_input("Confirm Password", password=True, password_toggle_button=True)

                    strength_label = ui.label("Strength: Weak").classes("text-sm sx-muted")

                    def on_password_change() -> None:
                        strength_label.set_text(f"Strength: {password_strength_label(password.value or '')}")

                    password.on_value_change(lambda e: on_password_change())

                    agree = ui.checkbox("I agree to use SaveX for personal financial management purposes").classes("sx-check")

                    def handle_register() -> None:
                        full_name_v = (full_name.value or "").strip()
                        email_v = (email.value or "").strip().lower()
                        phone_v = (phone.value or "").strip()
                        birth_date_v = (birth_date.value or "").strip()
                        gender_v = (gender.value or "").strip()
                        status_v = (current_status.value or "").strip()
                        password_v = password.value or ""
                        confirm_v = confirm_password.value or ""

                        for ok, msg in [
                            validate_full_name(full_name_v),
                            (validate_email(email_v), "Please enter a valid email address."),
                            validate_phone(phone_v),
                            validate_birth_date(birth_date_v),
                            validate_current_status(status_v),
                            validate_password(password_v),
                        ]:
                            if not ok:
                                notify_error(msg)
                                return

                        if password_v != confirm_v:
                            notify_error("Password confirmation does not match.")
                            return

                        if not agree.value:
                            notify_error("Please agree before creating the account.")
                            return

                        if get_user_by_email(email_v):
                            notify_error("An account already exists with this email.")
                            return

                        ok, message = create_user(
                            full_name=full_name_v,
                            email=email_v,
                            password=password_v,
                            phone_number=phone_v,
                            birth_date=birth_date_v,
                            gender=gender_v,
                            current_status=status_v,
                        )
                        if not ok:
                            notify_error(message)
                            return

                        user = get_user_by_email(email_v)
                        if not user:
                            notify_error("Account was created but could not be loaded.")
                            return

                        set_current_user(user)
                        notify_success("Registration successful.")
                        ui.navigate.to(get_default_dashboard_route(user["id"]))

                    with ui.column().classes("sx-auth-actions"):
                        with ui.button(on_click=handle_register).props("unelevated no-caps").classes("sx-auth-submit"):
                            ui.icon("person_add")
                            ui.label("Create Account")

                        with ui.element("div").classes("sx-auth-link-row"):
                            ui.label("Already have an account?")
                            ui.link("Sign in", "/login").classes("sx-auth-link")
