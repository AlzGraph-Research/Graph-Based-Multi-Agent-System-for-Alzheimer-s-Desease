"""AlzGraph research workbench: Streamlit entry point."""
import streamlit as st

from alzgraph.agents.graph import IN_SILICO_LINE

st.set_page_config(page_title="AlzGraph research workbench", layout="wide")

st.sidebar.caption(f"{IN_SILICO_LINE} Research use only; not medical advice.")

page = st.navigation([
    st.Page("pages/home.py", title="Home", url_path="home", default=True),
    st.Page("pages/overview.py", title="Overview", url_path="overview"),
    st.Page("pages/candidates.py", title="Candidate genes", url_path="candidates"),
    st.Page("pages/pathways.py", title="Pathways", url_path="pathways"),
    st.Page("pages/findings.py", title="Agent findings", url_path="findings"),
    st.Page("pages/ask.py", title="Ask the agents", url_path="ask"),
])
page.run()
