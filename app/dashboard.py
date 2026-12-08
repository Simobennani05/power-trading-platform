"""powertrade dashboard. Run from the repository root:

    streamlit run app/dashboard.py

Point it at other outputs with POWERTRADE_CONFIG, POWERTRADE_TRADING_CONFIG and
POWERTRADE_BACKTEST_CONFIG (paths to YAML files).
"""

from pathlib import Path

import streamlit as st

HERE = Path(__file__).parent / "views"

st.set_page_config(page_title="powertrade: German power research", layout="wide")

pages = [
    st.Page(HERE / "market.py", title="Market overview", default=True),
    st.Page(HERE / "forecasting.py", title="Forecasting", url_path="forecasting"),
    st.Page(HERE / "strategies.py", title="Trading strategies", url_path="strategies"),
    st.Page(HERE / "battery.py", title="Battery dispatch", url_path="battery"),
    st.Page(HERE / "backtest.py", title="Back-test and risk", url_path="risk"),
    st.Page(HERE / "quality.py", title="Data quality and method", url_path="quality"),
]
st.sidebar.caption(
    "Research platform for the DE-LU power market. Results are labelled actual, forecast, "
    "simulated or perfect foresight."
)
st.navigation(pages).run()
