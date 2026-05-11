"""
Compile segment DSL (AST) into DuckDB SQL.
The compiler reads from an entity lookup, never from raw table names.
"""
from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Union
from app.models.segment_dsl import (
    Condition, FieldCondition, AggregateCondition, EventCondition,
    SegmentRef, AndCondition, OrCondition, NotCondition, TimeWindow,
)


@dataclass
class CompilationContext:
    tenant_id: str
    base_entity: str
    base_table: str
    base_id_col: str
    entity_lookup: dict
    ctes: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    _pn: int = 0
    _cn: int = 0

    def param(self, val: Any) -> str:
        self._pn += 1
        # DuckDB uses $1, $2, ... but for simplicity we inline values safely
        key = f"__p{self._pn}__"
        self.params[key] = val
        return key

    def cte(self, sql: str, prefix: str = "cte") -> str:
        self._cn += 1
        name = f"{prefix}_{self._cn}"
        self.ctes[name] = sql
        return name


@dataclass
class CompiledSegment:
    sql: str
    params: dict
    base_entity: str
    condition_hash: str


class SegmentCompiler:
    def __init__(self, entity_lookup: dict):
        self.entities = entity_lookup

    @staticmethod
    def _tref(schema_qualified: str) -> str:
        """Strip schema prefix for DuckDB column references.

        DuckDB implicitly aliases `FROM raw.my_table` as `my_table`,
        so column references must use the unqualified name.
        """
        return schema_qualified.split(".")[-1]

    def compile(self, tenant_id: str, base_entity: str, condition: Condition) -> CompiledSegment:
        ent = self.entities.get(base_entity)
        if not ent:
            raise ValueError(f"Unknown entity: {base_entity}. Available: {list(self.entities.keys())}")

        ctx = CompilationContext(
            tenant_id=tenant_id,
            base_entity=base_entity,
            base_table=ent["table"],
            base_id_col=ent["id_col"],
            entity_lookup=self.entities,
        )

        where = self._compile(condition, ctx)

        cte_block = ""
        if ctx.ctes:
            parts = [f"{n} AS (\n{s}\n)" for n, s in ctx.ctes.items()]
            cte_block = "WITH " + ",\n".join(parts) + "\n"

        base = ctx.base_table
        base_ref = self._tref(base)
        bid = f"{base_ref}.{ctx.base_id_col}"
        tenant_val = self._safe_str(tenant_id)

        sql = f"""{cte_block}SELECT DISTINCT {bid} AS entity_id
FROM {base}
WHERE {base_ref}.tenant_id = {tenant_val}
AND ({where})"""

        # Replace param placeholders with actual values
        sql = self._inline_params(sql, ctx.params)

        cond_hash = hashlib.sha256(
            json.dumps(condition.model_dump(), sort_keys=True, default=str).encode()
        ).hexdigest()[:16]

        return CompiledSegment(
            sql=sql, params=ctx.params,
            base_entity=base_entity, condition_hash=cond_hash,
        )

    def _compile(self, cond: Condition, ctx: CompilationContext) -> str:
        if isinstance(cond, FieldCondition):
            return self._field(cond, ctx)
        elif isinstance(cond, AggregateCondition):
            return self._aggregate(cond, ctx)
        elif isinstance(cond, EventCondition):
            return self._event(cond, ctx)
        elif isinstance(cond, SegmentRef):
            return self._segment_ref(cond, ctx)
        elif isinstance(cond, AndCondition):
            parts = [self._compile(c, ctx) for c in cond.conditions]
            return "(" + " AND ".join(parts) + ")"
        elif isinstance(cond, OrCondition):
            parts = [self._compile(c, ctx) for c in cond.conditions]
            return "(" + " OR ".join(parts) + ")"
        elif isinstance(cond, NotCondition):
            inner = self._compile(cond.condition, ctx)
            return f"NOT ({inner})"
        raise ValueError(f"Unknown condition type: {type(cond)}")

    def _field(self, c: FieldCondition, ctx: CompilationContext) -> str:
        ent = self.entities.get(c.entity, {})
        table = ent.get("table", ctx.base_table)
        tref = self._tref(table)
        phys = f'{tref}."{c.field}"'

        if c.entity == ctx.base_entity:
            return self._op(phys, c.operator, c.value, c.value_end, ctx)

        # Related entity: EXISTS subquery
        rel = self._find_relationship(ctx.base_entity, c.entity, ctx)
        if not rel:
            raise ValueError(f"No relationship from {ctx.base_entity} to {c.entity}")

        # Rewrite join clause to use unqualified table refs
        join_clause = self._dequalify_join(rel["join_clause"])
        op_sql = self._op(phys, c.operator, c.value, c.value_end, ctx)
        tenant_val = self._safe_str(ctx.tenant_id)

        return f"""EXISTS (
  SELECT 1 FROM {table}
  WHERE {join_clause}
  AND {tref}.tenant_id = {tenant_val}
  AND {op_sql}
)"""

    def _aggregate(self, c: AggregateCondition, ctx: CompilationContext) -> str:
        ent = self.entities.get(c.entity, {})
        table = ent.get("table", "")
        tref = self._tref(table)
        rel = self._find_relationship(ctx.base_entity, c.entity, ctx)
        if not rel:
            raise ValueError(f"No relationship from {ctx.base_entity} to {c.entity}")

        # Determine the join column on the child (related) side
        # join_clause format: "child_table.child_col = parent_table.parent_col"
        join_parts = rel["join_clause"].split("=")
        child_join_col = self._dequalify_ref(join_parts[0].strip())

        if c.function == "count":
            agg_expr = "COUNT(*)"
        elif c.function == "count_distinct":
            agg_expr = f'COUNT(DISTINCT {tref}."{c.field}")'
        else:
            agg_expr = f'{c.function.upper()}({tref}."{c.field}")'

        filter_sql = ""
        if c.filter:
            # Compile filter in the aggregate entity's context so field references
            # resolve against the aggregate table, not the base table.
            agg_ctx = CompilationContext(
                tenant_id=ctx.tenant_id,
                base_entity=c.entity,
                base_table=table,
                base_id_col=ent.get("id_col", ""),
                entity_lookup=ctx.entity_lookup,
                ctes=ctx.ctes,
                params=ctx.params,
                _pn=ctx._pn,
                _cn=ctx._cn,
            )
            f = self._compile(c.filter, agg_ctx)
            # Sync counters back
            ctx._pn = agg_ctx._pn
            ctx._cn = agg_ctx._cn
            filter_sql = f"AND {f}"

        time_sql = self._time_window_sql(c.time_window, table, ctx) if c.time_window else ""
        tenant_val = self._safe_str(ctx.tenant_id)

        cte_sql = f"""SELECT {child_join_col} AS base_id, {agg_expr} AS agg_val
FROM {table}
WHERE {tref}.tenant_id = {tenant_val}
{filter_sql} {time_sql}
GROUP BY {child_join_col}"""

        cte_name = ctx.cte(cte_sql, "agg")
        op_sql = self._op(f"{cte_name}.agg_val", c.operator, c.value, c.value_end, ctx)
        base_ref = self._tref(ctx.base_table)
        bid = f"{base_ref}.{ctx.base_id_col}"

        return f"{bid} IN (SELECT base_id FROM {cte_name} WHERE {op_sql})"

    def _event(self, c: EventCondition, ctx: CompilationContext) -> str:
        event_ent = self.entities.get("Event")
        if not event_ent:
            raise ValueError("Event entity not registered. Upload an events dataset first.")

        table = event_ent["table"]
        tref = self._tref(table)
        tenant_val = self._safe_str(ctx.tenant_id)
        event_val = self._safe_str(c.event_name)
        min_count = int(c.min_count)

        time_sql = self._time_window_sql(c.time_window, table, ctx) if c.time_window else ""

        filter_sql = ""
        if c.filter:
            f = self._compile(c.filter, ctx)
            filter_sql = f"AND {f}"

        # Find the FK column linking events to the base entity via relationship graph
        rel = self._find_relationship(ctx.base_entity, "Event", ctx)
        if rel:
            # Extract the event-side column from the join clause
            join_parts = rel["join_clause"].split("=")
            # One side references the event table, the other the base table
            event_fk_expr = self._dequalify_ref(join_parts[0].strip())
            tbl_part = join_parts[0].strip().split(".")[0] if "." in join_parts[0] else ""
            if self._tref(table) not in tbl_part and table not in join_parts[0]:
                event_fk_expr = self._dequalify_ref(join_parts[1].strip())
        else:
            # Fallback: guess common FK column names
            event_fk_expr = f'{tref}."customer_id"'
            for f_name in event_ent.get("fields", {}):
                if "customer" in f_name.lower() or "user" in f_name.lower() or "account" in f_name.lower():
                    event_fk_expr = f'{tref}."{f_name}"'
                    break

        cte_sql = f"""SELECT {event_fk_expr} AS cid
FROM {table}
WHERE {tref}.tenant_id = {tenant_val}
AND {tref}.event_type = {event_val}
{time_sql} {filter_sql}
GROUP BY {event_fk_expr}
HAVING COUNT(*) >= {min_count}"""

        cte_name = ctx.cte(cte_sql, "evt")
        base_ref = self._tref(ctx.base_table)
        bid = f"{base_ref}.{ctx.base_id_col}"

        if c.performed:
            return f"{bid}::VARCHAR IN (SELECT cid::VARCHAR FROM {cte_name})"
        else:
            return f"{bid}::VARCHAR NOT IN (SELECT cid::VARCHAR FROM {cte_name})"

    def _segment_ref(self, c: SegmentRef, ctx: CompilationContext) -> str:
        safe_id = c.segment_id.replace("-", "_")
        mat = f"mat.segment_{safe_id}"
        base_ref = self._tref(ctx.base_table)
        bid = f"{base_ref}.{ctx.base_id_col}"
        expr = f"{bid}::VARCHAR IN (SELECT entity_id::VARCHAR FROM {mat})"
        if c.negate:
            return f"NOT ({expr})"
        return expr

    def _time_window_sql(self, tw: TimeWindow, table: str, ctx: CompilationContext) -> str:
        tref = self._tref(table)
        ts_col = f'{tref}."{tw.field}"'
        parts = []
        if tw.last_n_days:
            parts.append(f"AND {ts_col} >= CURRENT_DATE - INTERVAL '{tw.last_n_days} days'")
        if tw.since:
            parts.append(f"AND {ts_col} >= '{tw.since.isoformat()}'::TIMESTAMP")
        if tw.until:
            parts.append(f"AND {ts_col} < '{tw.until.isoformat()}'::TIMESTAMP")
        return "\n".join(parts)

    def _op(self, col: str, op: str, val, val_end, ctx: CompilationContext) -> str:
        sym_map = {"eq": "=", "neq": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
        if op in sym_map:
            return f"{col} {sym_map[op]} {self._safe_val(val)}"
        if op == "is_null":
            return f"{col} IS NULL"
        if op == "is_not_null":
            return f"{col} IS NOT NULL"
        if op == "in":
            vals = ", ".join(self._safe_val(v) for v in val)
            return f"{col} IN ({vals})"
        if op == "not_in":
            vals = ", ".join(self._safe_val(v) for v in val)
            return f"{col} NOT IN ({vals})"
        if op == "contains":
            return f"{col} ILIKE {self._safe_str(f'%{val}%')}"
        if op == "not_contains":
            return f"{col} NOT ILIKE {self._safe_str(f'%{val}%')}"
        if op == "between":
            return f"{col} BETWEEN {self._safe_val(val)} AND {self._safe_val(val_end)}"
        raise ValueError(f"Unknown operator: {op}")

    def _dequalify_join(self, join_clause: str) -> str:
        """Convert schema-qualified join clause to use implicit aliases.

        'raw.tbl_a."col_x" = raw.tbl_b."col_y"'
        → 'tbl_a."col_x" = tbl_b."col_y"'
        """
        parts = join_clause.split("=")
        return " = ".join(self._dequalify_ref(p.strip()) for p in parts)

    def _dequalify_ref(self, ref: str) -> str:
        """Strip schema prefix from a column reference.

        'raw.my_table."col"' → 'my_table."col"'
        'raw.my_table.col'   → 'my_table.col'
        """
        # Split on first dot to check for schema prefix
        # Schema-qualified refs have 3+ parts: schema.table.column (or schema.table."col")
        # Unqualified refs have 2 parts: table.column
        # We detect schema by counting non-quoted dots
        segments = []
        current = ""
        in_quote = False
        for ch in ref:
            if ch == '"':
                in_quote = not in_quote
                current += ch
            elif ch == '.' and not in_quote:
                segments.append(current)
                current = ""
            else:
                current += ch
        if current:
            segments.append(current)

        # If 3+ segments (schema.table.column), drop the first (schema)
        if len(segments) >= 3:
            return ".".join(segments[1:])
        return ref

    def _find_relationship(self, from_ent: str, to_ent: str, ctx: CompilationContext):
        # Direct: from_ent has a relationship pointing to to_ent
        ent = self.entities.get(from_ent, {})
        for rel in ent.get("relationships", []):
            if rel["to_entity"] == to_ent:
                return rel
        # Reverse: to_ent has a relationship pointing to from_ent (FK direction)
        rev_ent = self.entities.get(to_ent, {})
        for rel in rev_ent.get("relationships", []):
            if rel["to_entity"] == from_ent:
                return rel
        return None

    def _safe_str(self, val) -> str:
        if val is None:
            return "NULL"
        s = str(val).replace("'", "''")
        return f"'{s}'"

    def _safe_val(self, val) -> str:
        if val is None:
            return "NULL"
        if isinstance(val, bool):
            return "TRUE" if val else "FALSE"
        if isinstance(val, (int, float)):
            return str(val)
        s = str(val).replace("'", "''")
        return f"'{s}'"

    def _inline_params(self, sql: str, params: dict) -> str:
        for key, val in params.items():
            sql = sql.replace(key, self._safe_val(val))
        return sql
