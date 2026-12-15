"""Shared JuiceFlow visual theme."""

import streamlit as st


def apply_theme() -> None:
    st.markdown(
        """<style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
        :root { --orange:#F47B35; --mango:#F6C84B; --leaf:#438A58; --coral:#EF6B62; --mint:#BFE9D4; --cream:#FFF8EC; --ink:#26352B; }
        html, body, [class*="css"] { font-family:'DM Sans',sans-serif; color:var(--ink); }
        .stApp { background:var(--cream); }
        h1,h2,h3 { font-family:'Manrope','DM Sans',sans-serif; letter-spacing:-.035em; }
        [data-testid="stSidebar"] { background:linear-gradient(180deg,#FFFDF7 0%,#F6F0E3 100%); border-right:1px solid #eee5d6; }
        .block-container { max-width:1440px; padding-top:2rem; padding-bottom:3rem; }
        .jf-header { margin:0 0 1.25rem; } .jf-header h1 { margin:0; font-weight:800; font-size:2.15rem; }
        .jf-header p { color:#778176; margin:.25rem 0 0; }
        .welcome-card { background:linear-gradient(120deg,#fff 20%,#fff2d5 100%); border:1px solid #f1e7d6; border-radius:22px; padding:2rem; box-shadow:0 12px 32px rgba(80,61,32,.07); }
        .welcome-card h2 { margin:.3rem 0; font-size:1.7rem; } .welcome-card p { color:#718075; max-width:680px; }
        .eyebrow { color:var(--leaf); font-weight:700; font-size:.72rem; letter-spacing:.12em; }
        .jf-nav-label { color:#839083; font-size:.68rem; font-weight:800; letter-spacing:.16em; margin:1.2rem 0 .35rem; }
        div.stButton > button, div.stFormSubmitButton > button { border-radius:12px; min-height:2.8rem; font-weight:700; }
        div[data-testid="stForm"] { background:white; border:1px solid #f0e8dc; border-radius:18px; padding:1.25rem; box-shadow:0 8px 24px rgba(80,61,32,.05); }
        [data-testid="stMetric"] { background:#fff; border:1px solid #f0e8dc; border-radius:16px; padding:.85rem 1rem; box-shadow:0 6px 18px rgba(80,61,32,.045); }
        button[role="tab"] { border-radius:12px 12px 0 0; }
        [data-testid="stDataFrame"] { border:1px solid #efe7da; border-radius:14px; overflow:hidden; }
        .reset-settings { color:#718075; font-size:.9rem; margin:1.25rem 0 .5rem; }
        @media(max-width:768px) {
          .block-container{padding:1rem 1rem 2rem;} .jf-header h1{font-size:1.75rem;}
          .welcome-card{padding:1.25rem;border-radius:17px;}
          div[data-testid="stForm"]{padding:.85rem;border-radius:15px;}
          div.stButton > button, div.stFormSubmitButton > button{min-height:3rem;}
          [data-testid="stMetric"]{padding:.7rem;border-radius:13px;}
        }
        @media(max-width:520px) { .jf-header p{font-size:.92rem;} [data-testid="stMetric"] label{font-size:.72rem;} }
        </style>""",
        unsafe_allow_html=True,
    )
