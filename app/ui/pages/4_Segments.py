"""
Page 4: Build rule-based segments with visual condition builder.
"""
import streamlit as st
import httpx
import json
import os

API = os.environ.get("API_URL", "http://localhost:8000")

st.header("4. Segment Builder")

# Load entities for field selection
try:
    ent_resp = httpx.get(f"{API}/api/registry/entities", timeout=10.0)
    entities = ent_resp.json().get("entities", []) if ent_resp.status_code == 200 else []
except Exception:
    entities = []
    st.warning("Cannot load entities. Make sure you've uploaded data and approved relationships.")

entity_names = [e["entity_name"] for e in entities]
entity_fields = {}
for e in entities:
    entity_fields[e["entity_name"]] = [f["logical_name"] for f in e.get("fields", [])]

if not entity_names:
    st.info("No entities registered yet. Upload CSVs first.")
    st.stop()


# ─── Segment definition ───

seg_name = st.text_input("Segment name", placeholder="e.g. High-Value Inactive Users")
base_entity = st.selectbox("Base entity (who are you segmenting?)", entity_names, index=0)

st.markdown("---")
st.subheader("Define Conditions")

# Condition type selector
cond_type = st.selectbox(
    "Condition type",
    ["Field filter", "Aggregate (sum/count/avg)", "Event (did/didn't do)", "AND group", "OR group"],
    key="main_cond_type",
)


def build_field_condition(prefix="f"):
    col1, col2, col3 = st.columns(3)
    with col1:
        entity = st.selectbox("Entity", entity_names, key=f"{prefix}_ent")
    with col2:
        fields = entity_fields.get(entity, [])
        field = st.selectbox("Field", fields if fields else ["(no fields)"], key=f"{prefix}_fld")
    with col3:
        op = st.selectbox("Operator", [
            "eq", "neq", "gt", "gte", "lt", "lte", "in",
            "is_null", "is_not_null", "contains", "between",
        ], key=f"{prefix}_op")

    value = None
    value_end = None
    if op not in ("is_null", "is_not_null"):
        if op == "between":
            c1, c2 = st.columns(2)
            with c1:
                value = st.text_input("From value", key=f"{prefix}_v1")
            with c2:
                value_end = st.text_input("To value", key=f"{prefix}_v2")
        elif op == "in":
            raw = st.text_input("Values (comma-separated)", key=f"{prefix}_v")
            value = [v.strip() for v in raw.split(",") if v.strip()] if raw else []
        else:
            raw = st.text_input("Value", key=f"{prefix}_v")
            if raw:
                try:
                    value = float(raw) if "." in raw else int(raw)
                except ValueError:
                    value = raw
            else:
                value = raw

    return {"kind": "field", "entity": entity, "field": field, "operator": op, "value": value, "value_end": value_end}


def build_aggregate_condition(prefix="a"):
    col1, col2, col3 = st.columns(3)
    with col1:
        entity = st.selectbox("Aggregate over", entity_names, key=f"{prefix}_aent")
    with col2:
        func = st.selectbox("Function", ["count", "sum", "avg", "min", "max"], key=f"{prefix}_func")
    with col3:
        field = None
        if func != "count":
            fields = entity_fields.get(entity, [])
            field = st.selectbox("Field", fields if fields else ["(none)"], key=f"{prefix}_afld")

    use_filter = st.checkbox("Add filter on aggregated rows", key=f"{prefix}_use_filt")
    agg_filter = None
    if use_filter:
        st.caption("Filter applied to rows before aggregation:")
        agg_filter = build_field_condition(prefix=f"{prefix}_filt")

    use_tw = st.checkbox("Add time window", key=f"{prefix}_tw")
    time_window = None
    if use_tw:
        days = st.number_input("Last N days", min_value=1, value=30, key=f"{prefix}_days")
        tw_field = st.text_input("Timestamp field", value="order_date", key=f"{prefix}_twf")
        time_window = {"last_n_days": days, "field": tw_field}

    col1, col2 = st.columns(2)
    with col1:
        op = st.selectbox("Compare", ["gt", "gte", "lt", "lte", "eq", "between"], key=f"{prefix}_aop")
    with col2:
        threshold = st.number_input("Threshold", value=0.0, key=f"{prefix}_ath")

    cond = {
        "kind": "aggregate", "entity": entity, "function": func,
        "field": field, "operator": op, "value": threshold,
    }
    if agg_filter:
        cond["filter"] = agg_filter
    if time_window:
        cond["time_window"] = time_window
    return cond


def build_event_condition(prefix="e"):
    col1, col2 = st.columns(2)
    with col1:
        event_name = st.text_input("Event name", value="order_placed", key=f"{prefix}_evt")
    with col2:
        performed = st.radio("Performed?", ["Yes", "No"], key=f"{prefix}_perf") == "Yes"

    min_count = st.number_input("Min occurrences", min_value=1, value=1, key=f"{prefix}_mc")

    use_tw = st.checkbox("Add time window", key=f"{prefix}_etw")
    time_window = None
    if use_tw:
        days = st.number_input("Last N days", min_value=1, value=30, key=f"{prefix}_edays")
        tw_field = st.text_input("Timestamp field", value="occurred_at", key=f"{prefix}_etwf")
        time_window = {"last_n_days": days, "field": tw_field}

    cond = {
        "kind": "event", "event_name": event_name,
        "performed": performed, "min_count": min_count,
    }
    if time_window:
        cond["time_window"] = time_window
    return cond


def build_group_condition(kind, prefix="g"):
    st.write(f"**{kind.upper()} group** — {'all' if kind == 'and' else 'any'} conditions must match")
    n = st.number_input("Number of conditions", min_value=2, max_value=5, value=2, key=f"{prefix}_n")
    conditions = []
    for i in range(int(n)):
        st.markdown(f"**Condition {i+1}**")
        sub_type = st.selectbox(
            f"Type", ["Field filter", "Aggregate", "Event"],
            key=f"{prefix}_{i}_type",
        )
        if sub_type == "Field filter":
            conditions.append(build_field_condition(prefix=f"{prefix}_{i}"))
        elif sub_type == "Aggregate":
            conditions.append(build_aggregate_condition(prefix=f"{prefix}_{i}"))
        elif sub_type == "Event":
            conditions.append(build_event_condition(prefix=f"{prefix}_{i}"))
        st.markdown("---")
    return {"kind": kind, "conditions": conditions}


# Build the condition based on selected type
condition = None
if cond_type == "Field filter":
    condition = build_field_condition()
elif cond_type.startswith("Aggregate"):
    condition = build_aggregate_condition()
elif cond_type.startswith("Event"):
    condition = build_event_condition()
elif cond_type == "AND group":
    condition = build_group_condition("and")
elif cond_type == "OR group":
    condition = build_group_condition("or")

st.markdown("---")

# Actions
if condition:
    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("Preview", type="secondary"):
            with st.spinner("Compiling and executing..."):
                try:
                    resp = httpx.post(
                        f"{API}/api/segments/preview",
                        json={"base_entity": base_entity, "condition": condition},
                        timeout=60.0,
                    )
                    if resp.status_code == 200:
                        result = resp.json()
                        if result.get("status") == "error":
                            st.error(f"Query error: {result.get('error', 'unknown')}")
                        else:
                            st.metric("Matching entities", f"{result['count']:,}")
                            st.caption(f"Query executed in {result.get('execution_ms', 0)}ms")
                            if result.get("sample_ids"):
                                st.write("Sample member IDs:")
                                st.code("\n".join(result["sample_ids"][:20]))
                    else:
                        st.error(f"Error: {resp.text}")
                except httpx.ConnectError:
                    st.error("API not reachable.")

    with col2:
        if st.button("Save Segment", type="primary"):
            if not seg_name:
                st.warning("Please enter a segment name.")
            else:
                try:
                    resp = httpx.post(
                        f"{API}/api/segments",
                        json={"name": seg_name, "base_entity": base_entity, "condition": condition},
                        timeout=10.0,
                    )
                    if resp.status_code == 200:
                        seg_data = resp.json()
                        st.success(f"Saved segment: **{seg_name}** (ID: {seg_data['segment_id']})")
                    else:
                        st.error(f"Error: {resp.text}")
                except httpx.ConnectError:
                    st.error("API not reachable.")

    # Show condition JSON
    with st.expander("View condition AST (JSON)"):
        st.json(condition)

    # Show compiled SQL
    with col3:
        if st.button("Show SQL"):
            try:
                resp = httpx.post(
                    f"{API}/api/segments/preview",
                    json={"base_entity": base_entity, "condition": condition},
                    timeout=30.0,
                )
                if resp.status_code == 200:
                    sql = resp.json().get("sql", "")
                    st.code(sql, language="sql")
            except Exception as e:
                st.error(str(e))
