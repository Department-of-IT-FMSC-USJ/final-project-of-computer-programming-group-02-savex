from __future__ import annotations

from nicegui import ui

from database import init_database
from ui import build_shell_page, inject_global_styles
from utils import get_current_user, get_default_dashboard_route, require_user
from user_login import render_login_page
from user_register import render_register_page

from home_dashboard import render_home_dashboard
from finance_dashboard import render_finance_dashboard
from loan_dashboard import render_loan_dashboard
from deposit_dashboard import render_deposit_dashboard
from government_dashboard import render_government_dashboard
from cse_dashboard import render_cse_dashboard
from profile_dashboard import render_profile_dashboard


def create_app() -> None:
    init_database()
    inject_global_styles()

    dashboard_routes = {
        "/dashboard/home": {"title": "Home Dashboard", "subtitle": "Overview of your SaveX workspace.", "renderer": render_home_dashboard},
        "/dashboard/finance": {"title": "Finance Dashboard", "subtitle": "Track daily income, expenses, budgets, and recent activity.", "renderer": render_finance_dashboard},
        "/dashboard/loan": {"title": "Loan Dashboard", "subtitle": "Loan planning and repayment analysis.", "renderer": render_loan_dashboard},
        "/dashboard/deposit": {"title": "Deposit Dashboard", "subtitle": "Fixed deposit planning and records.", "renderer": render_deposit_dashboard},
        "/dashboard/government": {"title": "Government Dashboard", "subtitle": "Government investment planning and comparison.", "renderer": render_government_dashboard},
        "/dashboard/cse": {"title": "CSE Dashboard", "subtitle": "Company report analysis and market view.", "renderer": render_cse_dashboard},
        "/dashboard/profile": {"title": "Profile Dashboard", "subtitle": "Manage account, preferences, and security.", "renderer": render_profile_dashboard},
    }

    @ui.page("/")
    def index():
        user = get_current_user()
        if user:
            ui.navigate.to(get_default_dashboard_route(user["id"]))
            return
        ui.navigate.to("/login")

    @ui.page("/login")
    def login():
        user = get_current_user()
        if user:
            ui.navigate.to(get_default_dashboard_route(user["id"]))
            return
        render_login_page()

    @ui.page("/register")
    def register():
        user = get_current_user()
        if user:
            ui.navigate.to(get_default_dashboard_route(user["id"]))
            return
        render_register_page()

    for route, meta in dashboard_routes.items():
        @ui.page(route)
        def dashboard(route=route, meta=meta):
            user = require_user()
            if not user:
                return
            build_shell_page(
                page_title=meta["title"],
                page_subtitle=meta["subtitle"],
                current_route=route,
                content_renderer=meta["renderer"],
                current_user=user,
            )

    ui.run(
        title="SaveX",
        favicon="assets/logo.png",
        reload=False,
        dark=None,
        storage_secret="savex-secret-key-2026",
    )


if __name__ == "__main__":
    create_app()
