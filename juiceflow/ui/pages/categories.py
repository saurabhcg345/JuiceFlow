"""Category management screen."""

import streamlit as st

from juiceflow.services.categories import CategoryService, STATUSES
from juiceflow.utils.errors import ConflictError, ValidationError, report_unexpected_error
from juiceflow.ui.components import render_page_header


def _handle_error(error, action):
    if isinstance(error, (ValidationError, ConflictError)):
        st.error(str(error))
    else:
        st.error(report_unexpected_error(action, error))


def render_categories_page(service=None):
    service = service or CategoryService()
    rows = service.list_categories()
    active = sum(row["status"] == "Active" for row in rows)
    assigned = sum(row["product_count"] for row in rows)
    render_page_header("Category Management", "Organize the menu into clear, easy-to-browse groups.")
    metrics = st.columns(3)
    metrics[0].metric("Categories", len(rows))
    metrics[1].metric("Active", active)
    metrics[2].metric("Products assigned", assigned)

    browse, add, edit, delete = st.tabs(("Browse", "Add category", "Edit category", "Delete category"))
    with browse:
        filters = st.columns([2, 1])
        search = filters[0].text_input("Search categories", placeholder="Name or description", key="category_search")
        status_filter = filters[1].selectbox("Status", ("All", *STATUSES), key="category_filter_status")
        filtered = service.list_categories(search, None if status_filter == "All" else status_filter)
        if filtered:
            st.dataframe(
                [{"ID": row["category_id"], "Category": row["category_name"], "Description": row["description"],
                  "Status": row["status"], "Products": row["product_count"], "Created": row["created_at"][:10]} for row in filtered],
                hide_index=True, use_container_width=True,
            )
        else:
            st.info("No categories match these filters.")
    with add:
        with st.form("add_category", clear_on_submit=True):
            name = st.text_input("Category name *", max_chars=80)
            description = st.text_area("Description", max_chars=500)
            status = st.selectbox("Status", STATUSES)
            submitted = st.form_submit_button("Create category", type="primary", use_container_width=True)
        if submitted:
            try:
                category_id = service.create_category(name, description, status)
            except Exception as error:
                _handle_error(error, "creating category")
            else:
                st.success(f"Category created (ID {category_id}).")
    with edit:
        if not rows:
            st.info("Create a category to begin organizing products.")
        else:
            labels = {row["category_id"]: f"{row['category_name']} · {row['status']}" for row in rows}
            category_id = st.selectbox("Choose category", labels, format_func=lambda value: labels[value], key="edit_category_id")
            current = service.get_category(category_id)
            with st.form("edit_category"):
                name = st.text_input("Category name *", current["category_name"], max_chars=80)
                description = st.text_area("Description", current["description"], max_chars=500)
                status = st.selectbox("Status", STATUSES, index=STATUSES.index(current["status"]))
                submitted = st.form_submit_button("Save changes", type="primary", use_container_width=True)
            if submitted:
                try:
                    service.update_category(category_id, name, description, status)
                except Exception as error:
                    _handle_error(error, "updating category")
                else:
                    st.success("Category updated.")
    with delete:
        if not rows:
            st.info("There are no categories to delete.")
        else:
            labels = {row["category_id"]: f"{row['category_name']} · {row['product_count']} products" for row in rows}
            category_id = st.selectbox("Choose category to delete", labels, format_func=lambda value: labels[value], key="delete_category_id")
            current = service.get_category(category_id)
            if current["product_count"]:
                st.warning(f"Deletion is blocked because {current['product_count']} product(s) use this category. Set its status to Inactive in Edit category instead.")
            with st.form("delete_category"):
                confirmed = st.checkbox("I confirm this category deletion")
                submitted = st.form_submit_button("Delete category", type="primary", disabled=bool(current["product_count"]), use_container_width=True)
            if submitted:
                if not confirmed:
                    st.error("Confirm the deletion to continue.")
                else:
                    try:
                        service.delete_category(category_id)
                    except Exception as error:
                        _handle_error(error, "deleting category")
                    else:
                        st.success("Category deleted.")
