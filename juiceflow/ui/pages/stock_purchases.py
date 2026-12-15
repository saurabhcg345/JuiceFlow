"""Stock purchase recording and read-only purchase history screen."""

from datetime import date
import streamlit as st

from juiceflow.database.catalog_repositories import SupplierRepository
from juiceflow.services.ingredients import IngredientService
from juiceflow.services.inventory import InventoryService
from juiceflow.services.settings import SettingsService
from juiceflow.services.suppliers import SupplierService
from juiceflow.utils.errors import ConflictError, ValidationError, report_unexpected_error
from juiceflow.utils.money import format_money
from juiceflow.utils.quantities import format_quantity
from juiceflow.ui.components import render_page_header


def _error(error, action):
    if isinstance(error, (ValidationError, ConflictError)):
        st.error(str(error))
    else:
        st.error(report_unexpected_error(action, error))


def render_stock_purchases_page(service=None, ingredient_service=None, supplier_service=None):
    service = service or InventoryService()
    ingredient_service = ingredient_service or IngredientService()
    supplier_service = supplier_service or SupplierService()
    currency = SettingsService().get_shop_configuration().currency_code
    suppliers = supplier_service.list_suppliers(status="Active")
    ingredients = ingredient_service.list_ingredients(status="Active")
    render_page_header("Stock Purchases", "Record supplier deliveries and add their quantities to inventory atomically.")
    history, record = st.tabs(("Purchase history", "Record purchase"))
    with history:
        purchases = service.list_purchases()
        if purchases:
            st.dataframe([{
                "ID": row["purchase_id"], "Date": row["purchase_date"], "Supplier": row["supplier_name_snapshot"],
                "Reference": row["reference_number"], "Lines": row["line_count"],
                "Total": format_money(row["total_paise"], currency),
            } for row in purchases], hide_index=True, use_container_width=True)
            purchase_id = st.selectbox("Purchase details", [row["purchase_id"] for row in purchases], format_func=lambda value: f"PUR-{value}", key="purchase_detail_id")
            details = service.get_purchase(purchase_id)
            st.caption(details["notes"] or "No notes")
            st.dataframe([{
                "Ingredient": line["ingredient_name_snapshot"],
                "Quantity": f"{format_quantity(line['quantity_micro'], line['unit'])} {line['unit']}",
                f"Unit cost ({currency}/{line['unit']})": format_money(line["unit_cost_paise"], currency),
                "Line total": format_money(line["line_total_paise"], currency),
            } for line in details["lines"]], hide_index=True, use_container_width=True)
        else:
            st.info("Purchase history will appear here after the first delivery is recorded.")
    with record:
        if not suppliers:
            st.info("Add an active supplier in Supplier Management before recording purchases.")
        elif not ingredients:
            st.info("Add or activate ingredients before recording purchases.")
        else:
            supplier_labels = {row["supplier_id"]: row["supplier_name"] for row in suppliers}
            ingredient_labels = {row["ingredient_id"]: f"{row['ingredient_name']} ({row['base_unit']})" for row in ingredients}
            count = st.number_input("Ingredient lines", min_value=1, max_value=30, value=1, step=1, key="purchase_line_count")
            with st.form("record_purchase", clear_on_submit=True):
                purchase_date = st.date_input("Purchase date", value=date.today())
                supplier_id = st.selectbox("Supplier *", list(supplier_labels), format_func=lambda value: supplier_labels[value])
                reference = st.text_input("Purchase reference (optional)", max_chars=120)
                notes = st.text_area("Notes", max_chars=2000)
                lines = []
                for index in range(int(count)):
                    st.markdown(f"**Ingredient line {index + 1}**")
                    cols = st.columns([2, 1, 1])
                    ingredient_id = cols[0].selectbox("Ingredient", list(ingredient_labels), format_func=lambda value: ingredient_labels[value], key=f"purchase_ingredient_{index}")
                    ingredient = next(row for row in ingredients if row["ingredient_id"] == ingredient_id)
                    quantity = cols[1].text_input(f"Quantity ({ingredient['base_unit']})", key=f"purchase_quantity_{index}")
                    unit_cost = cols[2].text_input(f"Unit cost ({currency}/{ingredient['base_unit']})", key=f"purchase_cost_{index}")
                    lines.append({"ingredient_id": ingredient_id, "quantity": quantity, "unit": ingredient["base_unit"], "unit_cost": unit_cost})
                submitted = st.form_submit_button("Save purchase and update stock", type="primary", use_container_width=True)
            if submitted:
                try:
                    purchase_id = service.record_purchase(purchase_date, supplier_id, reference, notes, lines)
                except Exception as error:
                    _error(error, "recording stock purchase")
                else:
                    st.success(f"Purchase PUR-{purchase_id} recorded; inventory has been updated.")
