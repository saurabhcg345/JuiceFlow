"""Ingredient master-data screen."""

import streamlit as st

from juiceflow.services.ingredients import IngredientService, STATUSES, UNITS
from juiceflow.utils.errors import ConflictError, ValidationError, report_unexpected_error
from juiceflow.utils.quantities import format_quantity
from juiceflow.ui.components import render_page_header


def _error(error, action):
    if isinstance(error, (ValidationError, ConflictError)):
        st.error(str(error))
    else:
        st.error(report_unexpected_error(action, error))


def render_ingredients_page(service=None):
    service = service or IngredientService()
    rows = service.list_ingredients()
    render_page_header("Ingredient Management", "Maintain the measured inputs that keep your menu consistent.")
    browse, add, edit, delete = st.tabs(("Ingredients", "Add ingredient", "Edit ingredient", "Delete ingredient"))
    with browse:
        filters = st.columns([2, 1, 1])
        search = filters[0].text_input("Search ingredients", placeholder="Name or description", key="ingredient_search")
        status = filters[1].selectbox("Status", ("All", *STATUSES), key="ingredient_filter_status")
        unit = filters[2].selectbox("Base unit", ("All", *UNITS), key="ingredient_filter_unit")
        filtered = service.list_ingredients(search, None if status == "All" else status, None if unit == "All" else unit)
        if filtered:
            st.dataframe([{
                "ID": row["ingredient_id"], "Ingredient": row["ingredient_name"], "Base unit": row["base_unit"],
                "On hand": f"{format_quantity(row['stock_micro'], row['base_unit'])} {row['base_unit']}",
                "Minimum": f"{format_quantity(row['minimum_micro'], row['base_unit'])} {row['base_unit']}",
                "Status": row["status"], "Updated": row["updated_at"][:10],
            } for row in filtered], hide_index=True, use_container_width=True)
        else:
            st.info("No ingredients match these filters.")
    with add:
        with st.form("add_ingredient", clear_on_submit=True):
            name = st.text_input("Ingredient name *", max_chars=120)
            description = st.text_area("Description", max_chars=1000)
            unit = st.selectbox("Base unit *", UNITS)
            opening = st.text_input("Opening stock", value="0", help="Up to six decimal places; opening stock is recorded as a ledger movement.")
            minimum = st.text_input("Minimum stock level", value="0")
            status = st.selectbox("Status", STATUSES)
            submitted = st.form_submit_button("Create ingredient", type="primary", use_container_width=True)
        if submitted:
            try:
                ingredient_id = service.create_ingredient(name, description, unit, opening, minimum, status)
            except Exception as error:
                _error(error, "creating ingredient")
            else:
                st.success(f"Ingredient created (ID {ingredient_id}).")
    with edit:
        if not rows:
            st.info("Add an ingredient to begin tracking stock.")
        else:
            labels = {row["ingredient_id"]: f"{row['ingredient_name']} · ID {row['ingredient_id']}" for row in rows}
            ingredient_id = st.selectbox("Choose ingredient", labels, format_func=lambda value: labels[value], key="edit_ingredient_id")
            current = service.get_ingredient(ingredient_id)
            with st.form("edit_ingredient"):
                name = st.text_input("Ingredient name *", current["ingredient_name"], max_chars=120, key=f"edit_ingredient_name_{ingredient_id}")
                description = st.text_area("Description", current["description"], max_chars=1000, key=f"edit_ingredient_description_{ingredient_id}")
                unit = st.selectbox("Base unit *", UNITS, index=UNITS.index(current["base_unit"]), key=f"edit_ingredient_unit_{ingredient_id}")
                st.caption(f"Opening stock: {format_quantity(current['opening_micro'], unit)} {unit}. Historical stock is not editable.")
                minimum = st.text_input("Minimum stock level", format_quantity(current["minimum_micro"], unit), key=f"edit_ingredient_minimum_{ingredient_id}")
                status = st.selectbox("Status", STATUSES, index=STATUSES.index(current["status"]), key=f"edit_ingredient_status_{ingredient_id}")
                submitted = st.form_submit_button("Save changes", type="primary", use_container_width=True)
            if submitted:
                try:
                    service.update_ingredient(ingredient_id, name, description, unit, minimum, status)
                except Exception as error:
                    _error(error, "updating ingredient")
                else:
                    st.success("Ingredient updated.")
    with delete:
        if not rows:
            st.info("There are no ingredients to delete.")
        else:
            labels = {row["ingredient_id"]: f"{row['ingredient_name']} · {row['status']}" for row in rows}
            ingredient_id = st.selectbox("Choose ingredient to delete", labels, format_func=lambda value: labels[value], key="delete_ingredient_id")
            current = service.get_ingredient(ingredient_id)
            with st.form("delete_ingredient"):
                confirmed = st.checkbox("I confirm this ingredient deletion")
                submitted = st.form_submit_button("Delete ingredient", type="primary", use_container_width=True)
            if submitted:
                if not confirmed:
                    st.error("Confirm the deletion to continue.")
                else:
                    try:
                        deleted = service.delete_ingredient(ingredient_id)
                    except Exception as error:
                        _error(error, "deleting ingredient")
                    else:
                        st.success("Ingredient deleted." if deleted else f"{current['ingredient_name']} is referenced by history and was marked Inactive.")
