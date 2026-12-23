import streamlit as st
from ember_ui import startup,skin,nav,goto
from atlas_business import render
st.set_page_config(page_title="EmberAtlas | Business prospects",layout="wide",initial_sidebar_state="expanded")
skin()
admin=startup()
if st.button("← Back to dashboard"):
    goto("Dashboard")
    st.switch_page("wildfire_dashboard.py")
if admin:
    render()
else:
    st.warning("This directory is available to administrators only.")
