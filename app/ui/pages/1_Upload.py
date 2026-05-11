"""
Page 1: Upload CSV files.
"""
import streamlit as st
import httpx
import os

API = os.environ.get("API_URL", "http://localhost:8000")

st.header("1. Upload Datasets")
st.markdown("Upload CSV files to ingest into the segmentation engine.")

uploaded_file = st.file_uploader("Choose a CSV file", type=["csv"], accept_multiple_files=False)

if uploaded_file is not None:
    if st.button("Upload & Profile", type="primary"):
        with st.spinner("Ingesting and profiling..."):
            files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "text/csv")}
            try:
                resp = httpx.post(f"{API}/api/datasets/upload", files=files, timeout=60.0)
                if resp.status_code == 200:
                    data = resp.json()
                    st.success(f"Uploaded **{data['name']}** — {data['row_count']:,} rows, {len(data['columns'])} columns")

                    # Entity classification
                    ec = data.get("entity_classification", {})
                    if ec.get("entity_type") and ec["entity_type"] != "Unknown":
                        st.info(f"AI classified this table as: **{ec['entity_type']}** (confidence: {ec.get('confidence', 0):.0%})")
                    else:
                        st.warning("Could not classify entity type automatically.")

                    # Profiles
                    st.subheader("Column Profiles")
                    profiles = data.get("profiles", [])
                    if profiles:
                        display_data = []
                        for p in profiles:
                            display_data.append({
                                "Column": p["column_name"],
                                "Type": p["data_type"],
                                "Semantic": p.get("semantic_type", "?"),
                                "Conf.": f"{p.get('semantic_confidence', 0):.0%}",
                                "Null%": f"{p.get('null_rate', 0):.1%}",
                                "Distinct": p.get("distinct_count", 0),
                                "PK?": "Yes" if p.get("is_pk_candidate") else "",
                                "PII": p.get("pii_tier", "none"),
                            })
                        st.dataframe(display_data, use_container_width=True)
                else:
                    st.error(f"Upload failed: {resp.text}")
            except httpx.ConnectError:
                st.error("Cannot connect to API. Make sure the backend is running on port 8000.")

st.markdown("---")
st.subheader("Uploaded Datasets")
try:
    resp = httpx.get(f"{API}/api/datasets", timeout=10.0)
    if resp.status_code == 200:
        items = resp.json().get("items", [])
        if items:
            for ds in items:
                col1, col2, col3 = st.columns([3, 1, 1])
                col1.write(f"**{ds['name']}** (`{ds['table_name']}`)")
                col2.write(f"{ds.get('row_count', 0):,} rows")
                col3.write(ds.get("status", "?"))
        else:
            st.info("No datasets uploaded yet. Upload a CSV above to get started.")
except httpx.ConnectError:
    st.warning("API not reachable. Start the backend first.")
