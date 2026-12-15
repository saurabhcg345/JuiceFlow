"""Product catalog management screen."""

import streamlit as st

from juiceflow.services.categories import CategoryService
from juiceflow.services.products import ProductService, STATUSES
from juiceflow.services.settings import SettingsService
from juiceflow.utils.errors import ConflictError, ValidationError, report_unexpected_error
from juiceflow.utils.money import format_money, format_paise_input, parse_rupees_to_paise
from juiceflow.ui.components import render_page_header


def _handle_error(error, action):
    if isinstance(error, (ValidationError, ConflictError)):
        st.error(str(error))
    else:
        st.error(report_unexpected_error(action, error))


def render_products_page(service=None, category_service=None):
    service = service or ProductService()
    category_service = category_service or CategoryService()
    rows = service.list_products()
    categories = category_service.list_categories()
    currency_code = SettingsService().get_shop_configuration().currency_code
    category_labels = {row["category_id"]: row["category_name"] + (" (Inactive)" if row["status"] == "Inactive" else "") for row in categories}
    active = sum(row["availability_status"] == "Available" for row in rows)
    unavailable = len(rows) - active
    render_page_header("Product Management", "Build and maintain the menu your customers see.")
    metrics = st.columns(3)
    metrics[0].metric("Menu products", len(rows))
    metrics[1].metric("Available", active)
    metrics[2].metric("Unavailable", unavailable)

    browse, add, edit, delete = st.tabs(("Browse menu", "Add product", "Edit product", "Delete product"))
    with browse:
        filters = st.columns([2, 1, 1])
        search = filters[0].text_input("Search products", placeholder="Product or category", key="product_search")
        category_options = {None: "All categories", **category_labels}
        selected_category = filters[1].selectbox("Category", list(category_options), format_func=lambda value: category_options[value], key="product_filter_category")
        status_filter = filters[2].selectbox("Availability", ("All", *STATUSES), key="product_filter_status")
        filtered = service.list_products(search, selected_category, None if status_filter == "All" else status_filter)
        if filtered:
            st.dataframe(
                [{"ID": row["product_id"], "Product": row["product_name"], "Category": row["category_name"],
                  "Selling price": format_money(row["selling_price_paise"], currency_code), "Availability": row["availability_status"],
                  "Updated": row["updated_at"][:10]} for row in filtered],
                hide_index=True, use_container_width=True,
            )
        else:
            st.info("No products match these filters.")
    with add:
        if not categories:
            st.info("Add a category in Category Management before creating a product.")
        else:
            active_category_ids = [row["category_id"] for row in categories if row["status"] == "Active"]
            if not active_category_ids:
                st.info("Activate a category in Category Management before creating a product.")
            with st.form("add_product", clear_on_submit=True):
                name = st.text_input("Product name *", max_chars=120)
                category_id = st.selectbox("Category *", active_category_ids, format_func=lambda value: category_labels[value]) if active_category_ids else None
                description = st.text_area("Description", max_chars=1000)
                price_text = st.text_input(f"Selling price ({currency_code}) *", placeholder="e.g. 120.00", help=f"Enter {currency_code} with up to two decimal places.")
                status = st.selectbox("Availability", STATUSES)
                submitted = st.form_submit_button("Create product", type="primary", use_container_width=True, disabled=not active_category_ids)
            if submitted:
                try:
                    paise = parse_rupees_to_paise(price_text)
                    product_id = service.create_product(name, category_id, description, paise, status)
                except Exception as error:
                    _handle_error(error, "creating product")
                else:
                    st.success(f"Product created (ID {product_id}).")
    with edit:
        if not rows:
            st.info("Add your first product to start building the menu.")
        elif not categories:
            st.info("Create a category before editing products.")
        else:
            product_labels = {row["product_id"]: f"{row['product_name']} · ID {row['product_id']}" for row in rows}
            product_id = st.selectbox("Choose product", product_labels, format_func=lambda value: product_labels[value], key="edit_product_id")
            current = service.get_product(product_id)
            active_category_ids = [row["category_id"] for row in categories if row["status"] == "Active"]
            with st.form("edit_product"):
                name = st.text_input("Product name *", current["product_name"], max_chars=120, key=f"edit_product_name_{product_id}")
                if current["category_id"] in active_category_ids:
                    category_ids = active_category_ids
                    category_id = st.selectbox("Category *", category_ids, index=category_ids.index(current["category_id"]), format_func=lambda value: category_labels[value], key=f"edit_product_category_{product_id}")
                else:
                    st.info("This product is assigned to an inactive category. It remains unchanged unless you move it to an active category.")
                    st.text_input("Category *", category_labels[current["category_id"]], disabled=True, key=f"edit_product_category_{product_id}")
                    category_id = current["category_id"]
                description = st.text_area("Description", current["description"], max_chars=1000, key=f"edit_product_description_{product_id}")
                price_text = st.text_input(f"Selling price ({currency_code}) *", format_paise_input(current["selling_price_paise"]), key=f"edit_product_price_{product_id}")
                status = st.selectbox("Availability", STATUSES, index=STATUSES.index(current["availability_status"]), key=f"edit_product_status_{product_id}")
                submitted = st.form_submit_button("Save changes", type="primary", use_container_width=True)
            if submitted:
                try:
                    paise = parse_rupees_to_paise(price_text)
                    service.update_product(product_id, name, category_id, description, paise, status)
                except Exception as error:
                    _handle_error(error, "updating product")
                else:
                    st.success("Product updated.")
    with delete:
        if not rows:
            st.info("There are no products to delete.")
        else:
            product_labels = {row["product_id"]: f"{row['product_name']} · {row['availability_status']}" for row in rows}
            product_id = st.selectbox("Choose product to delete", product_labels, format_func=lambda value: product_labels[value], key="delete_product_id")
            current = service.get_product(product_id)
            with st.form("delete_product"):
                confirmed = st.checkbox("I confirm this product deletion")
                submitted = st.form_submit_button("Delete product", type="primary", use_container_width=True)
            if submitted:
                if not confirmed:
                    st.error("Confirm the deletion to continue.")
                else:
                    try:
                        deleted = service.delete_product(product_id)
                    except Exception as error:
                        _handle_error(error, "deleting product")
                    else:
                        if deleted:
                            st.success("Product deleted.")
                        else:
                            st.warning(f"{current['product_name']} is referenced by business records, so it was retained and marked Unavailable.")
