"""
Page 3: Infer and review table relationships.
"""
import streamlit as st
import httpx
import os

API = os.environ.get("API_URL", "http://localhost:8000")

st.header("3. Relationship Inference")

# Infer button
col1, col2 = st.columns([1, 3])
with col1:
    if st.button("Run Inference", type="primary"):
        with st.spinner("Analyzing column overlap, types, and names..."):
            try:
                resp = httpx.post(f"{API}/api/relationships/infer", timeout=120.0)
                if resp.status_code == 200:
                    data = resp.json()
                    st.success(f"Found **{data['count']}** relationship candidates")
                else:
                    st.error(f"Inference failed: {resp.text}")
            except httpx.ConnectError:
                st.error("API not reachable.")

with col2:
    if st.button("Bulk Approve (confidence >= 0.85)"):
        try:
            resp = httpx.post(f"{API}/api/review/bulk-approve?min_confidence=0.85", timeout=30.0)
            if resp.status_code == 200:
                st.success(f"Approved {resp.json().get('approved_count', 0)} proposals")
        except Exception as e:
            st.error(str(e))

st.markdown("---")

# List proposals
try:
    resp = httpx.get(f"{API}/api/relationships", timeout=10.0)
    proposals = resp.json().get("items", []) if resp.status_code == 200 else []
except httpx.ConnectError:
    st.warning("API not reachable.")
    proposals = []

if not proposals:
    st.info("No relationship proposals yet. Upload multiple datasets, then click 'Run Inference'.")
    st.stop()

# Status filter
status_filter = st.selectbox("Filter by status", ["all", "proposed", "approved", "rejected"], index=0)
if status_filter != "all":
    proposals = [p for p in proposals if p.get("status") == status_filter]

st.subheader(f"Join Proposals ({len(proposals)})")

for p in proposals:
    conf = p.get("confidence", 0)
    status = p.get("status", "proposed")
    status_icon = {"proposed": "🔵", "approved": "✅", "rejected": "❌"}.get(status, "⚪")

    child_label = f"{p['child_table']}.{p['child_column']}"
    parent_label = f"{p['parent_table']}.{p['parent_column']}"
    title = f"{status_icon} `{child_label}` → `{parent_label}` ({p.get('cardinality', '?')}) — **{conf:.0%}**"

    with st.expander(title, expanded=(status == "proposed")):
        # Evidence
        ev = p.get("evidence", {})
        if isinstance(ev, str):
            import json
            ev = json.loads(ev)

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Inclusion", f"{ev.get('inclusion_ratio', 0):.1%}")
        col2.metric("Parent Unique", f"{ev.get('parent_uniqueness', 0):.1%}")
        col3.metric("Name Score", f"{ev.get('name_score', 0):.2f}")
        col4.metric("Matched Rows", f"{ev.get('matched_rows', 0):,}")

        st.progress(min(conf, 1.0), text=f"Overall confidence: {conf:.1%}")

        if p.get("semantic_match"):
            st.write("Semantic type match: **Yes**")

        # Review actions
        if status == "proposed":
            acol1, acol2, acol3 = st.columns(3)
            if acol1.button("✓ Approve", key=f"approve-{p['proposal_id']}"):
                try:
                    resp = httpx.post(
                        f"{API}/api/review/proposals/{p['proposal_id']}/decide",
                        json={"action": "approved", "reason": "manual approval"},
                        timeout=10.0,
                    )
                    if resp.status_code == 200:
                        st.success("Approved!")
                        st.rerun()
                except Exception as e:
                    st.error(str(e))

            if acol2.button("✗ Reject", key=f"reject-{p['proposal_id']}"):
                try:
                    resp = httpx.post(
                        f"{API}/api/review/proposals/{p['proposal_id']}/decide",
                        json={"action": "rejected", "reason": "manual rejection"},
                        timeout=10.0,
                    )
                    if resp.status_code == 200:
                        st.info("Rejected.")
                        st.rerun()
                except Exception as e:
                    st.error(str(e))

# Entity graph summary
st.markdown("---")
st.subheader("Entity Graph (approved relationships)")
try:
    resp = httpx.get(f"{API}/api/registry/entities", timeout=10.0)
    entities = resp.json().get("entities", []) if resp.status_code == 200 else []
    for ent in entities:
        rels = ent.get("relationships", [])
        if rels:
            for r in rels:
                st.write(f"**{ent['entity_name']}** —[{r.get('cardinality', '?')}]→ **{r.get('name', '?')}**")
                st.caption(f"  Join: `{r.get('join_clause', '?')}`")
        else:
            st.write(f"**{ent['entity_name']}** (no outgoing relationships)")
except Exception:
    pass
