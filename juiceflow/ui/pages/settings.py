"""Shop configuration form."""

import streamlit as st

from juiceflow.services.settings import SettingsService, ShopConfiguration
from juiceflow.utils.errors import ValidationError, report_unexpected_error
from juiceflow.ui.components import render_page_header


def render_settings_page(service: SettingsService | None = None) -> None:
    service = service or SettingsService()
    render_page_header("Shop settings", "Configure the identity and locale for this shop.")
    try:
        current = service.get_shop_configuration()
    except Exception as error:
        st.error(report_unexpected_error("loading shop settings", error))
        return
    with st.form("shop_configuration"):
        shop_name = st.text_input("Shop name", current.shop_name, max_chars=120)
        shop_phone = st.text_input("Phone (optional)", current.shop_phone, max_chars=40)
        shop_address = st.text_area("Address (optional)", current.shop_address, max_chars=300)
        currency_code = st.text_input("Currency code", current.currency_code, max_chars=3)
        timezone = st.text_input("Timezone", current.timezone, max_chars=80)
        submitted = st.form_submit_button("Save settings", type="primary", use_container_width=True)
    if submitted:
        try:
            service.save_shop_configuration(ShopConfiguration(shop_name, shop_phone, shop_address, currency_code, timezone))
        except ValidationError as error:
            st.error(str(error))
        except Exception as error:
            st.error(report_unexpected_error("saving shop settings", error))
        else:
            st.success("Shop settings saved.")
    st.markdown("<div class='reset-settings'>Reset the shop name, contact details, currency, and timezone to their initial values.</div>", unsafe_allow_html=True)
    with st.form("reset_shop_configuration"):
        reset = st.form_submit_button("Reset to defaults", use_container_width=True)
    if reset:
        try:
            service.reset_shop_configuration()
        except Exception as error:
            st.error(report_unexpected_error("resetting shop settings", error))
        else:
            st.success("Shop settings reset to defaults.")
