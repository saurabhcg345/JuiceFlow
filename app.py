"""JuiceFlow Streamlit application entry point."""

import logging

import streamlit as st

from juiceflow.database.migrations import run_migrations
from juiceflow.services.starter_menu import seed_starter_menu
from juiceflow.ui.navigation import render_navigation
from juiceflow.ui.pages.settings import render_settings_page
from juiceflow.ui.pages.categories import render_categories_page
from juiceflow.ui.pages.products import render_products_page
from juiceflow.ui.pages.suppliers import render_suppliers_page
from juiceflow.ui.pages.ingredients import render_ingredients_page
from juiceflow.ui.pages.recipes import render_recipes_page
from juiceflow.ui.pages.inventory import render_inventory_page
from juiceflow.ui.pages.stock_purchases import render_stock_purchases_page
from juiceflow.ui.pages.pos import render_pos_page
from juiceflow.ui.pages.order_queue import render_order_queue_page
from juiceflow.ui.pages.dashboard import render_dashboard_page
from juiceflow.ui.pages.business_reports import render_business_reports_page
from juiceflow.ui.theme import apply_theme


st.set_page_config(page_title="JuiceFlow", page_icon="🍊", layout="wide", initial_sidebar_state="expanded")
apply_theme()
logger = logging.getLogger(__name__)

@st.cache_resource
def initialize_database():
    run_migrations()
    seed_starter_menu()

try:
    initialize_database()
except Exception:
    logger.exception("JuiceFlow startup failed while initializing database migrations")
    st.error("JuiceFlow could not initialize its local data store. Please contact your administrator.")
    st.stop()

def _render_page(page_name: str) -> None:
    if page_name == "Dashboard":
        render_dashboard_page()
    elif page_name == "Business Reports":
        render_business_reports_page()
    elif page_name == "Settings":
        render_settings_page()
    elif page_name == "Product Management":
        render_products_page()
    elif page_name == "Category Management":
        render_categories_page()
    elif page_name == "Supplier Management":
        render_suppliers_page()
    elif page_name == "Inventory":
        render_inventory_page()
    elif page_name == "Ingredient Management":
        render_ingredients_page()
    elif page_name == "Recipe Management":
        render_recipes_page()
    elif page_name == "Stock Purchases":
        render_stock_purchases_page()
    elif page_name == "Quick Billing":
        render_pos_page()
    elif page_name == "Order Queue":
        render_order_queue_page()


try:
    _render_page(render_navigation())
except Exception:
    logger.exception("JuiceFlow page rendering failed")
    st.error("This page could not be loaded. Please retry or contact your administrator.")
