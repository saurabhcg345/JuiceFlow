"""Supplier directory management screen."""

import streamlit as st

from juiceflow.services.suppliers import SupplierService, STATUSES
from juiceflow.utils.errors import ConflictError, ValidationError, report_unexpected_error
from juiceflow.ui.components import render_page_header


def _handle_error(error, action):
    if isinstance(error, (ValidationError, ConflictError)):
        st.error(str(error))
    else:
        st.error(report_unexpected_error(action, error))


def render_suppliers_page(service=None):
    service = service or SupplierService()
    rows = service.list_suppliers()
    active = sum(row["status"] == "Active" for row in rows)
    with_phone = sum(bool(row["phone_number"]) for row in rows)
    render_page_header("Supplier Management", "Keep supplier contacts organized and ready for purchasing workflows.")
    metrics = st.columns(3)
    metrics[0].metric("Suppliers", len(rows))
    metrics[1].metric("Active", active)
    metrics[2].metric("Phone contacts", with_phone)

    browse, add, edit, delete = st.tabs(("Browse suppliers", "Add supplier", "Edit supplier", "Delete supplier"))
    with browse:
        filters = st.columns([2, 1])
        search = filters[0].text_input("Search suppliers", placeholder="Name, email, phone, or contact person", key="supplier_search")
        status_filter = filters[1].selectbox("Status", ("All", *STATUSES), key="supplier_filter_status")
        filtered = service.list_suppliers(search, None if status_filter == "All" else status_filter)
        if filtered:
            st.dataframe(
                [{"ID": row["supplier_id"], "Supplier": row["supplier_name"], "Contact": row["contact_person"],
                  "Phone": row["phone_number"], "Email": row["email"], "Status": row["status"],
                  "Updated": row["updated_at"][:10]} for row in filtered],
                hide_index=True, use_container_width=True,
            )
        else:
            st.info("No suppliers match these filters.")
    with add:
        with st.form("add_supplier", clear_on_submit=True):
            name = st.text_input("Supplier name *", max_chars=120)
            contact = st.text_input("Contact person", max_chars=120)
            phone = st.text_input("Phone number", max_chars=30)
            email = st.text_input("Email", max_chars=254)
            address = st.text_area("Address", max_chars=1000)
            notes = st.text_area("Notes", max_chars=2000)
            status = st.selectbox("Status", STATUSES)
            submitted = st.form_submit_button("Create supplier", type="primary", use_container_width=True)
        if submitted:
            try:
                supplier_id = service.create_supplier(name, contact, phone, email, address, notes, status)
            except Exception as error:
                _handle_error(error, "creating supplier")
            else:
                st.success(f"Supplier created (ID {supplier_id}).")
    with edit:
        if not rows:
            st.info("Add a supplier to build your supplier directory.")
        else:
            labels = {row["supplier_id"]: f"{row['supplier_name']} · ID {row['supplier_id']}" for row in rows}
            supplier_id = st.selectbox("Choose supplier", labels, format_func=lambda value: labels[value], key="edit_supplier_id")
            current = service.get_supplier(supplier_id)
            with st.form("edit_supplier"):
                name = st.text_input("Supplier name *", current["supplier_name"], max_chars=120)
                contact = st.text_input("Contact person", current["contact_person"], max_chars=120)
                phone = st.text_input("Phone number", current["phone_number"], max_chars=30)
                email = st.text_input("Email", current["email"], max_chars=254)
                address = st.text_area("Address", current["address"], max_chars=1000)
                notes = st.text_area("Notes", current["notes"], max_chars=2000)
                status = st.selectbox("Status", STATUSES, index=STATUSES.index(current["status"]))
                submitted = st.form_submit_button("Save changes", type="primary", use_container_width=True)
            if submitted:
                try:
                    service.update_supplier(supplier_id, name, contact, phone, email, address, notes, status)
                except Exception as error:
                    _handle_error(error, "updating supplier")
                else:
                    st.success("Supplier updated.")
    with delete:
        if not rows:
            st.info("There are no suppliers to delete.")
        else:
            labels = {row["supplier_id"]: f"{row['supplier_name']} · {row['status']}" for row in rows}
            supplier_id = st.selectbox("Choose supplier to delete", labels, format_func=lambda value: labels[value], key="delete_supplier_id")
            current = service.get_supplier(supplier_id)
            with st.form("delete_supplier"):
                confirmed = st.checkbox("I confirm this supplier deletion")
                submitted = st.form_submit_button("Delete supplier", type="primary", use_container_width=True)
            if submitted:
                if not confirmed:
                    st.error("Confirm the deletion to continue.")
                else:
                    try:
                        deleted = service.delete_supplier(supplier_id)
                    except Exception as error:
                        _handle_error(error, "deleting supplier")
                    else:
                        if deleted:
                            st.success("Supplier deleted.")
                        else:
                            st.warning(f"{current['supplier_name']} is referenced by business records, so it was retained and marked Inactive.")
