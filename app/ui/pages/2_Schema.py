"""
Page 2: View extracted schemas and semantic types.
"""
import streamlit as st
import httpx
import os

API = os.environ.get("API_URL", "http://localhost:8000")

st.header("2. Schema Explorer")

try:
    ds_resp = httpx.get(f"{API}/api/datasets", timeout=10.0)
    datasets = ds_resp.json().get("items", []) if ds_resp.status_code == 200 else []
except httpx.ConnectError:
    st.error("API not reachable.")
    datasets = []

if not datasets:
    st.info("No datasets uploaded yet. Go to Upload page first.")
    st.stop()

# Entity registry
try:
    ent_resp = httpx.get(f"{API}/api/registry/entities", timeout=10.0)
    entities = ent_resp.json().get("entities", []) if ent_resp.status_code == 200 else []
except Exception:
    entities = []

if entities:
    st.subheader("Detected Entities")
    for ent in entities:
        st.markdown(f"**{ent['entity_name']}** — `{ent['physical_table']}` (PK: `{ent['id_column']}`)")

st.markdown("---")

for ds in datasets:
    with st.expander(f"**{ds['name']}** — {ds.get('row_count', 0):,} rows", expanded=True):
        try:
            prof_resp = httpx.get(f"{API}/api/datasets/{ds['dataset_id']}/profiles", timeout=10.0)
            profiles = prof_resp.json().get("items", []) if prof_resp.status_code == 200 else []
        except Exception:
            profiles = []

        if profiles:
            display = []
            for p in profiles:
                display.append({
                    "Column": p["column_name"],
                    "Type": p["data_type"],
                    "Semantic Type": p.get("semantic_type", "?"),
                    "Confidence": f"{p.get('semantic_confidence', 0):.0%}",
                    "Null Rate": f"{p.get('null_rate', 0):.1%}",
                    "Distinct": p.get("distinct_count", 0),
                    "Distinct Ratio": f"{p.get('distinct_ratio', 0):.2%}",
                    "PK Candidate": "Yes" if p.get("is_pk_candidate") else "",
                    "PII": p.get("pii_tier", "none"),
                    "Sample Values": str(p.get("sample_values", [])[:5]),
                })
            st.dataframe(display, use_container_width=True)

            # Regex details
            st.caption("Regex Pattern Hits")
            regex_data = []
            for p in profiles:
                hits = p.get("regex_hits", {})
                if isinstance(hits, str):
                    import json
                    hits = json.loads(hits)
                if any(v > 0 for v in hits.values()):
                    regex_data.append({"Column": p["column_name"], **{k: f"{v:.0%}" for k, v in hits.items() if v > 0}})
            if regex_data:
                st.dataframe(regex_data, use_container_width=True)
        else:
            st.write("No profiles available.")
