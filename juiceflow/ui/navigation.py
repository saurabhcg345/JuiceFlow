"""Navigation shell for JuiceFlow's implemented modules."""

import streamlit as st


PAGES = (
    "Dashboard", "Business Reports", "Product Management", "Category Management", "Supplier Management",
    "Quick Billing", "Order Queue", "Inventory", "Ingredient Management", "Recipe Management", "Stock Purchases", "Settings",
)


def render_navigation() -> str:
    with st.sidebar:
        st.markdown("<div style='font-size:1.45rem;font-weight:800'>🍊 JuiceFlow</div><div style='color:#778176;margin:.15rem 0 1rem'>Fresh shop workspace</div>", unsafe_allow_html=True)
        st.markdown("<div class='jf-nav-label'>WORKSPACE</div>", unsafe_allow_html=True)
        return st.radio("Navigation", PAGES, label_visibility="collapsed")
