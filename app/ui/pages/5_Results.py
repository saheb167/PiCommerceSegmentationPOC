"""
Page 5: View saved segments, materialize, and explore members.
"""
import streamlit as st
import httpx
import json
import os

API = os.environ.get("API_URL", "http://localhost:8000")

st.header("5. Segment Results")

try:
    resp = httpx.get(f"{API}/api/segments", timeout=10.0)
    segments = resp.json().get("items", []) if resp.status_code == 200 else []
except httpx.ConnectError:
    st.error("API not reachable.")
    segments = []

if not segments:
    st.info("No segments created yet. Go to the Segments page to build one.")
    st.stop()

for seg in segments:
    status_icon = {"draft": "📝", "active": "✅"}.get(seg.get("status", "draft"), "⚪")
    member_count = seg.get("member_count") or "—"
    title = f"{status_icon} **{seg['name']}** — {seg.get('base_entity', '?')} — Members: {member_count}"

    with st.expander(title, expanded=True):
        col1, col2, col3 = st.columns(3)

        # Materialize
        with col1:
            if st.button("Materialize", key=f"mat-{seg['segment_id']}", type="primary"):
                with st.spinner("Materializing segment..."):
                    try:
                        resp = httpx.post(
                            f"{API}/api/segments/{seg['segment_id']}/materialize",
                            timeout=120.0,
                        )
                        if resp.status_code == 200:
                            result = resp.json()
                            if result.get("status") == "error":
                                st.error(f"Error: {result.get('error')}")
                            else:
                                st.success(f"Materialized: **{result['count']:,}** members in {result.get('execution_ms', 0)}ms")
                                st.rerun()
                        else:
                            st.error(f"Error: {resp.text}")
                    except httpx.ConnectError:
                        st.error("API not reachable.")

        # Show SQL
        with col2:
            if st.button("View SQL", key=f"sql-{seg['segment_id']}"):
                try:
                    resp = httpx.get(
                        f"{API}/api/segments/{seg['segment_id']}/sql",
                        timeout=10.0,
                    )
                    if resp.status_code == 200:
                        st.code(resp.json().get("sql", ""), language="sql")
                except Exception as e:
                    st.error(str(e))

        # Show members
        with col3:
            if seg.get("status") == "active":
                if st.button("Show Members", key=f"mem-{seg['segment_id']}"):
                    try:
                        resp = httpx.get(
                            f"{API}/api/segments/{seg['segment_id']}/members?limit=50",
                            timeout=10.0,
                        )
                        if resp.status_code == 200:
                            members = resp.json().get("members", [])
                            st.write(f"Showing first {len(members)} members:")
                            st.dataframe(members, use_container_width=True)
                    except Exception as e:
                        st.error(str(e))

        # Condition AST
        with st.expander("Condition definition"):
            ast = seg.get("condition_ast", {})
            if isinstance(ast, str):
                ast = json.loads(ast)
            st.json(ast)

        st.caption(f"ID: {seg['segment_id']} | Status: {seg.get('status')} | Created: {seg.get('created_at', '?')}")
