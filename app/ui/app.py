"""
Streamlit multipage entry point.
"""
import streamlit as st

st.set_page_config(
    page_title="Pi Segmentation Engine",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.sidebar.title("Pi Segmentation")
st.sidebar.markdown("AI-powered audience segmentation")
st.sidebar.markdown("---")

st.title("Pi Segmentation Engine")
st.markdown("""
### Getting Started

1. **Upload** — Upload CSV datasets (customers, orders, events, payments)
2. **Schema** — View extracted schemas and AI-detected semantic types
3. **Relationships** — Infer and review joins between tables
4. **Segments** — Build rule-based audience segments
5. **Results** — View and export segment membership

Use the sidebar to navigate between pages.
""")
