"""
Segment DSL — the AST that the rule builder produces and the compiler consumes.
Uses discriminated union on the 'type' field for unambiguous parsing.
"""
from __future__ import annotations
from typing import Annotated, Literal, Union, Optional
from pydantic import BaseModel, Field, TypeAdapter
from datetime import datetime


class TimeWindow(BaseModel):
    field: str = "occurred_at"
    last_n_days: Optional[int] = None
    since: Optional[datetime] = None
    until: Optional[datetime] = None


class FieldCondition(BaseModel):
    type: Literal["field"] = "field"
    entity: str
    field: str
    operator: Literal[
        "eq", "neq", "gt", "gte", "lt", "lte",
        "in", "not_in", "is_null", "is_not_null",
        "contains", "not_contains", "between",
    ]
    value: Union[str, int, float, bool, list, None] = None
    value_end: Union[str, int, float, None] = None


class AggregateCondition(BaseModel):
    type: Literal["aggregate"] = "aggregate"
    entity: str
    function: Literal["count", "sum", "avg", "min", "max", "count_distinct"]
    field: Optional[str] = None
    filter: Optional["Condition"] = None
    time_window: Optional[TimeWindow] = None
    operator: Literal["eq", "neq", "gt", "gte", "lt", "lte", "between"]
    value: Union[int, float]
    value_end: Union[int, float, None] = None


class EventCondition(BaseModel):
    type: Literal["event"] = "event"
    event_name: str
    performed: bool = True
    min_count: int = 1
    filter: Optional["Condition"] = None
    time_window: Optional[TimeWindow] = None


class SegmentRef(BaseModel):
    type: Literal["segment_ref"] = "segment_ref"
    segment_id: str
    negate: bool = False


class AndCondition(BaseModel):
    type: Literal["and"] = "and"
    conditions: list["Condition"]


class OrCondition(BaseModel):
    type: Literal["or"] = "or"
    conditions: list["Condition"]


class NotCondition(BaseModel):
    type: Literal["not"] = "not"
    condition: "Condition"


Condition = Annotated[
    Union[
        FieldCondition, AggregateCondition, EventCondition,
        SegmentRef, AndCondition, OrCondition, NotCondition,
    ],
    Field(discriminator="type"),
]

# Rebuild models for forward references
AndCondition.model_rebuild()
OrCondition.model_rebuild()
NotCondition.model_rebuild()
AggregateCondition.model_rebuild()
EventCondition.model_rebuild()

# TypeAdapter for validating the union type
ConditionAdapter = TypeAdapter(Condition)
