"""Olist lakehouse demo app (Streamlit).

Run locally:   streamlit run app/streamlit_app.py
Free hosting:  share.streamlit.io > New app > this repo, main file app/streamlit_app.py
Live data:     add DATABRICKS_HOST, DATABRICKS_HTTP_PATH, DATABRICKS_TOKEN (and OLIST_CATALOG) to the app's secrets.
               Without them the app runs in demo mode on the 3,000-order sample bundled in the repo.
"""
import pandas as pd
import streamlit as st

import data

st.set_page_config(page_title="Olist lakehouse", layout="wide")


@st.cache_data(ttl=3600, show_spinner="Loading data...")
def load(mode: str) -> dict:
    if mode == "live":
        s = st.secrets
        return data.live_tables(s["DATABRICKS_HOST"], s["DATABRICKS_HTTP_PATH"], s["DATABRICKS_TOKEN"],
                                s.get("OLIST_CATALOG", "olist"))
    return data.demo_tables()


def has_secrets() -> bool:
    try:
        return all(k in st.secrets for k in ("DATABRICKS_HOST", "DATABRICKS_HTTP_PATH", "DATABRICKS_TOKEN"))
    except Exception:
        return False


mode = "live" if has_secrets() else "demo"
t = load(mode)

st.title("Olist e-commerce: sales, delivery risk and data health")
st.caption("Live data from the Databricks gold layer" if mode == "live"
           else "Demo mode: built from a 3,000-order sample of the Olist dataset (add Databricks secrets for live data)")

sales, delivery, health = st.tabs(["Sales", "Delivery & AI", "Data health"])

with sales:
    m = t["monthly"].copy()
    m["month"] = pd.to_datetime(m["month"])
    c1, c2, c3 = st.columns(3)
    c1.metric("Revenue (BRL)", f"{m['revenue'].sum():,.0f}")
    c2.metric("Orders", f"{int(m['orders'].sum()):,}")
    c3.metric("Average order value (BRL)", f"{m['revenue'].sum() / m['orders'].sum():,.2f}")
    st.subheader("Revenue by month")
    st.line_chart(m.set_index("month")["revenue"])
    st.subheader("Top categories by revenue")
    cat = t["categories"].set_index("category")
    st.bar_chart(cat["revenue"], horizontal=True)
    st.dataframe(cat.round(2), use_container_width=True)

with delivery:
    r = t["risk"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Open orders scored", f"{len(r):,}")
    c2.metric("High risk", f"{(r['risk_band'] == 'high').sum():,}")
    worst = t["states"].iloc[0]
    c3.metric("Highest late rate (state)", f"{worst['customer_state']}: {worst['late_pct']}%")
    st.subheader("Late deliveries by customer state (%)")
    st.bar_chart(t["states"].set_index("customer_state")["late_pct"])
    st.subheader("Open orders most likely to arrive late")
    band = st.multiselect("Risk band", ["high", "medium", "low"], default=["high", "medium"])
    st.dataframe(r[r["risk_band"].isin(band)], use_container_width=True, hide_index=True,
                 column_config={"risk_score": st.column_config.ProgressColumn("risk score", min_value=0, max_value=1)})
    st.caption("Risk scores rank orders from most to least likely to be late; reasons are the features pushing the score up.")

with health:
    dq = t["dq"].copy()
    latest = dq[dq["run_ts"] == dq["run_ts"].max()]
    st.subheader("Latest pipeline run")
    st.dataframe(latest, use_container_width=True, hide_index=True)
    if dq["run_ts"].nunique() > 1:
        st.subheader("Quarantined rows over time (%)")
        st.line_chart(dq.pivot_table(index="run_ts", columns="table_name", values="quarantine_pct"))
