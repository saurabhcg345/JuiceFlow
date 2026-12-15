"""Small reusable Streamlit components."""

from html import escape

import streamlit as st


def render_page_header(title: str, subtitle: str = "") -> None:
    safe_title = escape(str(title), quote=True)
    safe_subtitle = escape(str(subtitle), quote=True)
    st.markdown(
        f'<header class="jf-header"><h1>{safe_title}</h1><p>{safe_subtitle}</p></header>',
        unsafe_allow_html=True,
    )


def render_section_title(title: str, description: str | None = None) -> None:
    st.subheader(title)
    if description:
        st.caption(description)
