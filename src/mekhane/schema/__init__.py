"""The diagram schema: pydantic models, structural validation and JSON Schema export."""

from typing import Any

from mekhane.schema.diagram import (
    FIREABLE_KINDS,
    RESERVED_WORDS,
    SCHEMA_VERSION,
    ActivatorConnection,
    AssertionNode,
    Connection,
    ConverterNode,
    DelayNode,
    Diagram,
    DrainNode,
    EndNode,
    GateNode,
    Leg,
    Node,
    PoolNode,
    RegisterNode,
    ResourceConnection,
    SourceNode,
    TraderNode,
    TriggerConnection,
)
from mekhane.schema.state import ClickInput, Input, SetInput, State, TraceLine
from mekhane.schema.structure import DiagramError, Issue, parse_diagram


def diagram_json_schema() -> dict[str, Any]:
    """The JSON Schema of a diagram, as used by the editor and by ``mekhane schema``."""
    return Diagram.model_json_schema(by_alias=True)


__all__ = [
    "FIREABLE_KINDS",
    "RESERVED_WORDS",
    "SCHEMA_VERSION",
    "ActivatorConnection",
    "AssertionNode",
    "ClickInput",
    "Connection",
    "ConverterNode",
    "DelayNode",
    "Diagram",
    "DiagramError",
    "DrainNode",
    "EndNode",
    "GateNode",
    "Input",
    "Issue",
    "Leg",
    "Node",
    "PoolNode",
    "RegisterNode",
    "ResourceConnection",
    "SetInput",
    "SourceNode",
    "State",
    "TraceLine",
    "TraderNode",
    "TriggerConnection",
    "diagram_json_schema",
    "parse_diagram",
]
