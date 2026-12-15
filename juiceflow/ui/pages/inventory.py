"""Inventory dashboard, movement history, and manual stock controls."""

import streamlit as st

from juiceflow.services.ingredients import IngredientService
from juiceflow.services.inventory import InventoryService, MOVEMENT_TYPES
from juiceflow.utils.errors import ConflictError, ValidationError, report_unexpected_error
from juiceflow.utils.quantities import format_quantity
from juiceflow.ui.components import render_page_header


def _error(error, action):
    if isinstance(error, (ValidationError, ConflictError)):
        st.error(str(error))
    else:
        st.error(report_unexpected_error(action, error))


def render_inventory_page(service=None, ingredient_service=None):
    service = service or InventoryService()
    ingredient_service = ingredient_service or IngredientService()
    render_page_header("Ingredient Inventory", "Live stock balances and a traceable movement ledger.")
    dashboard_tab, history_tab, adjust_tab, reverse_tab = st.tabs(("Overview", "Movement history", "Record wastage or adjustment", "Reverse movement"))
    with dashboard_tab:
        filters = st.columns([2, 1])
        search = filters[0].text_input("Find ingredients or movements", placeholder="Ingredient name", key="inventory_search")
        movement_type = filters[1].selectbox("Movement type", ("All", *MOVEMENT_TYPES), key="inventory_type_filter")
        data = service.get_dashboard(search, None if movement_type == "All" else movement_type)
        metrics = st.columns(4)
        metrics[0].metric("Active ingredients", data["active_ingredient_count"])
        metrics[1].metric("Stock items", data["stock_item_count"])
        metrics[2].metric("Low stock", len(data["low_stock"]))
        metrics[3].metric("Out of stock", len(data["out_of_stock"]))
        left, right = st.columns(2)
        with left:
            st.subheader("Low stock")
            if data["low_stock"]:
                st.dataframe([{
                    "Ingredient": row["ingredient_name"],
                    "On hand": f"{format_quantity(row['stock_micro'], row['base_unit'])} {row['base_unit']}",
                    "Minimum": f"{format_quantity(row['minimum_micro'], row['base_unit'])} {row['base_unit']}",
                } for row in data["low_stock"]], hide_index=True, use_container_width=True)
            else:
                st.success("No active ingredients are below their minimum level.")
        with right:
            st.subheader("Out of stock")
            if data["out_of_stock"]:
                st.dataframe([{"Ingredient": row["ingredient_name"], "Base unit": row["base_unit"]} for row in data["out_of_stock"]], hide_index=True, use_container_width=True)
            else:
                st.success("All active ingredients have stock on hand.")
        st.subheader("Recent movements")
        if data["movements"]:
            st.dataframe([{
                "When": row["occurred_at"].replace("T", " ")[:19], "Ingredient": row["ingredient_name_snapshot"],
                "Type": row["movement_type"], "Direction": row["direction"],
                "Quantity": f"{format_quantity(row['quantity_micro'], row['base_unit'])} {row['base_unit']}",
                "Reference": row["reference"], "Reason": row["reason"],
            } for row in data["movements"]], hide_index=True, use_container_width=True)
        else:
            st.info("No stock movements match these filters.")
    with history_tab:
        cols = st.columns([2, 1])
        search = cols[0].text_input("Search movement history", placeholder="Ingredient name", key="movement_search")
        selected_type = cols[1].selectbox("Movement type", ("All", *MOVEMENT_TYPES), key="movement_type")
        movements = service.list_movements(search, None if selected_type == "All" else selected_type)
        if movements:
            st.dataframe([{
                "ID": row["movement_id"], "When": row["occurred_at"].replace("T", " ")[:19],
                "Ingredient": row["ingredient_name_snapshot"], "Type": row["movement_type"], "Direction": row["direction"],
                "Quantity": f"{format_quantity(row['quantity_micro'], row['base_unit'])} {row['base_unit']}",
                "Reference": row["reference"], "Reason": row["reason"],
            } for row in movements], hide_index=True, use_container_width=True)
            st.caption("Movement history is append-only. Correct a mistake with a compensating reversal.")
        else:
            st.info("No movements match these filters.")
    with adjust_tab:
        ingredients = ingredient_service.list_ingredients(status="Active")
        if not ingredients:
            st.info("Add or activate an ingredient before recording stock movements.")
        else:
            labels = {row["ingredient_id"]: f"{row['ingredient_name']} ({row['base_unit']})" for row in ingredients}
            with st.form("manual_stock_movement", clear_on_submit=True):
                ingredient_id = st.selectbox("Ingredient *", list(labels), format_func=lambda value: labels[value])
                movement_type = st.selectbox("Movement", ("Wastage", "Stock adjustment"))
                direction = st.selectbox("Direction (used for adjustments)", ("IN", "OUT"))
                quantity = st.text_input("Quantity *", placeholder="e.g. 0.25")
                reference = st.text_input("Reference (optional)", max_chars=120)
                reason = st.text_input("Reason *", max_chars=1000)
                submitted = st.form_submit_button("Record movement", type="primary", use_container_width=True)
            if submitted:
                try:
                    if movement_type == "Wastage":
                        service.record_wastage(ingredient_id, quantity, reason, reference)
                    else:
                        service.adjust_stock(ingredient_id, quantity, direction, reason, reference)
                except Exception as error:
                    _error(error, "recording stock movement")
                else:
                    st.success("Stock movement recorded.")
    with reverse_tab:
        movements = service.list_movements()
        if not movements:
            st.info("There are no stock movements to reverse.")
        else:
            options = {row["movement_id"]: f"MOV-{row['movement_id']} · {row['ingredient_name_snapshot']} · {row['movement_type']} {row['direction']}" for row in movements if row["movement_type"] != "Reversal"}
            if not options:
                st.info("There are no original movements available for reversal.")
            else:
                with st.form("reverse_movement", clear_on_submit=True):
                    movement_id = st.selectbox("Movement to reverse", list(options), format_func=lambda value: options[value])
                    reason = st.text_input("Reversal reason *", max_chars=1000)
                    submitted = st.form_submit_button("Record reversal", type="primary", use_container_width=True)
                if submitted:
                    try:
                        service.reverse_movement(movement_id, reason)
                    except Exception as error:
                        _error(error, "reversing stock movement")
                    else:
                        st.success("Reversal movement recorded.")
