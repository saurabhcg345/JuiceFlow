"""Streamlit AppTest coverage for Phase 2 pages and form state."""

import pytest
from pathlib import Path
from streamlit.testing.v1 import AppTest

from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository
from juiceflow.services.categories import CategoryService
from juiceflow.services.products import ProductService

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


@pytest.mark.parametrize("page", [
    "Dashboard", "Business Reports", "Order Queue", "Quick Billing",
    "Product Management", "Category Management", "Supplier Management",
    "Inventory", "Ingredient Management", "Recipe Management", "Stock Purchases", "Settings",
])
def test_main_pages_render_with_isolated_database(database_path, monkeypatch, page):
    monkeypatch.setenv("JUICEFLOW_DB_PATH", str(database_path))
    app = AppTest.from_file(APP_PATH, default_timeout=20).run()
    app.radio[0].set_value(page).run()
    assert not app.exception
    assert not app.error


def test_edit_form_refreshes_when_selected_product_changes(database_path, monkeypatch):
    monkeypatch.setenv("JUICEFLOW_DB_PATH", str(database_path))
    categories = CategoryService(CategoryRepository(database_path))
    category_id = categories.create_category("Juices")
    products = ProductService(ProductRepository(database_path), CategoryRepository(database_path))
    first = products.create_product("First Juice", category_id, "First description", 100)
    second = products.create_product("Second Juice", category_id, "Second description", 200)

    app = AppTest.from_file(APP_PATH, default_timeout=20).run()
    app.radio[0].set_value("Product Management").run()
    app.selectbox(key="edit_product_id").set_value(f"Second Juice · ID {second}").run()
    assert app.text_input(key=f"edit_product_name_{second}").value == "Second Juice"
    assert app.text_area(key=f"edit_product_description_{second}").value == "Second description"
    app.selectbox(key="edit_product_id").set_value(f"First Juice · ID {first}").run()
    assert app.text_input(key=f"edit_product_name_{first}").value == "First Juice"


def test_one_category_form_submission_creates_one_row(database_path, monkeypatch):
    monkeypatch.setenv("JUICEFLOW_DB_PATH", str(database_path))
    app = AppTest.from_file(APP_PATH, default_timeout=20).run()
    app.radio[0].set_value("Category Management").run()
    next(widget for widget in app.text_input if widget.label == "Category name *").set_value("AppTest Category")
    next(button for button in app.button if button.label == "Create category").click().run()
    app.run()
    categories = CategoryService(CategoryRepository(database_path)).list_categories()
    assert sum(row["category_name"] == "AppTest Category" for row in categories) == 1
