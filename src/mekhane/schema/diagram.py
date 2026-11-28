"""Diagram models: the versioned contract every part of mekhane reads (semantics sections 2, 6, 7).

The models check field types only. Rules that relate fields to each other, such as unique ids or which
node kinds a connection may join, are in `mekhane.schema.structure`; rules that need the expression
parser are in `mekhane.semantics.compile`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, model_validator

SCHEMA_VERSION = "0.1"

ID_PATTERN = r"^[a-z][a-z0-9_]*$"
TYPE_PATTERN = r"^(_|[a-z][a-z0-9_]*)$"

# SEMANTICS-OPEN: Q6. Words of the expression language may not be used as ids.
RESERVED_WORDS: tuple[str, ...] = (
    "abs",
    "all",
    "and",
    "dice",
    "every",
    "max",
    "min",
    "not",
    "or",
    "range",
)

Id = Annotated[str, Field(pattern=ID_PATTERN)]
TypeName = Annotated[str, Field(pattern=TYPE_PATTERN)]
NonNegInt = Annotated[StrictInt, Field(ge=0)]

Activation = Literal["passive", "interactive", "automatic", "start"]
Mode = Literal["pull", "push"]
How = Literal["any", "all"]


def _expression_text(value: Any) -> Any:
    """Accept an expression as a string, or as a JSON integer for convenience, and store it as text."""
    if isinstance(value, bool):
        raise ValueError("an expression must be a string or an integer, not a boolean")
    if isinstance(value, int):
        return str(value)
    return value


Expr = Annotated[str, BeforeValidator(_expression_text), Field(min_length=1)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class PoolNode(_Model):
    id: Id
    kind: Literal["pool"]
    activation: Activation = "passive"
    mode: Mode = "pull"
    how: How = "any"
    initial: dict[TypeName, NonNegInt] = Field(default_factory=dict)
    max: NonNegInt | None = None


class SourceNode(_Model):
    id: Id
    kind: Literal["source"]
    activation: Activation = "passive"
    # SEMANTICS-OPEN: Q13. A source is always push; an explicit "pull" is rejected.
    mode: Literal["push"] = "push"
    how: How = "any"


class DrainNode(_Model):
    id: Id
    kind: Literal["drain"]
    activation: Activation = "passive"
    # SEMANTICS-OPEN: Q13. A drain is always pull; an explicit "push" is rejected.
    mode: Literal["pull"] = "pull"
    how: How = "any"


class ConverterNode(_Model):
    id: Id
    kind: Literal["converter"]
    activation: Activation = "passive"


class GateNode(_Model):
    id: Id
    kind: Literal["gate"]
    activation: Activation = "passive"
    mode: Mode = "pull"
    how: How = "any"
    # SEMANTICS-OPEN: Q10. No default distribution.
    distribution: Literal["deterministic", "random"]


class DelayNode(_Model):
    id: Id
    kind: Literal["delay"]
    # SEMANTICS-OPEN: Q9. A delay is active only when a unit is due.
    activation: Literal["passive"] = "passive"
    how: How = "any"
    delay: Expr


class Leg(_Model):
    from_: Id = Field(alias="from")
    to: Id
    type: TypeName = "_"
    rate: Expr


class TraderNode(_Model):
    id: Id
    kind: Literal["trader"]
    activation: Activation = "passive"
    legs: tuple[Leg, Leg]


class RegisterNode(_Model):
    id: Id
    kind: Literal["register"]
    activation: Literal["passive", "interactive"] = "passive"
    expression: Expr | None = None
    initial: StrictInt | None = None

    @model_validator(mode="after")
    def _computed_or_interactive(self) -> RegisterNode:
        if self.activation == "interactive":
            if self.initial is None or self.expression is not None:
                raise ValueError("an interactive register has 'initial' and no 'expression'")
        elif self.expression is None or self.initial is not None:
            raise ValueError("a computed register has 'expression' and no 'initial'")
        return self


class EndNode(_Model):
    id: Id
    kind: Literal["end"]
    condition: Expr


class AssertionNode(_Model):
    id: Id
    kind: Literal["assertion"]
    condition: Expr
    message: str


Node = Annotated[
    PoolNode
    | SourceNode
    | DrainNode
    | ConverterNode
    | GateNode
    | DelayNode
    | TraderNode
    | RegisterNode
    | EndNode
    | AssertionNode,
    Field(discriminator="kind"),
]


class ResourceConnection(_Model):
    id: Id
    kind: Literal["resource"]
    from_: Id = Field(alias="from")
    to: Id
    type: TypeName = "_"
    rate: Expr


class TriggerConnection(_Model):
    id: Id
    kind: Literal["trigger"]
    from_: Id = Field(alias="from")
    to: Id


class ActivatorConnection(_Model):
    id: Id
    kind: Literal["activator"]
    from_: Id = Field(alias="from")
    to: Id
    condition: Expr


Connection = Annotated[
    ResourceConnection | TriggerConnection | ActivatorConnection,
    Field(discriminator="kind"),
]


class Diagram(_Model):
    schema_version: Literal["0.1"]
    id: Id
    resolution: Literal["mm", "sorted", "shuffled"] = "mm"
    params: dict[Id, StrictInt] = Field(default_factory=dict)
    nodes: tuple[Node, ...]
    connections: tuple[Connection, ...] = ()

    def to_json(self) -> dict[str, Any]:
        """The diagram as JSON data, with defaults written out and absent optional fields left out."""
        data: dict[str, Any] = self.model_dump(mode="json", by_alias=True, exclude_none=True)
        return data


# Kinds that can fire in a step (semantics 8.1). Registers, end conditions and assertions never fire.
FIREABLE_KINDS: tuple[str, ...] = (
    "converter",
    "delay",
    "drain",
    "gate",
    "pool",
    "source",
    "trader",
)
