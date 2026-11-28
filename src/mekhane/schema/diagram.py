"""Diagram models: the versioned contract every part of mekhane reads (semantics sections 2, 6, 7).

The models check field types only. Rules that relate fields to each other, such as unique ids or which
node kinds a connection may join, are in `mekhane.schema.structure`; rules that need the expression
parser are in `mekhane.semantics.compile`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    StrictInt,
    StrictStr,
    Tag,
    model_validator,
)

# The newest schema version, and every version this engine reads (docs/schema-changelog.md).
SCHEMA_VERSION = "0.2"
SCHEMA_VERSIONS: tuple[str, ...] = ("0.1", "0.2")

ID_PATTERN = r"^[a-z][a-z0-9_]*$"
TYPE_PATTERN = r"^(_|[a-z][a-z0-9_]*)$"
# Item ids given in a diagram admit IFC GlobalIds; ids the engine creates contain "~" (16.2).
ITEM_ID_PATTERN = r"^[A-Za-z0-9_$.\-]{1,64}$"
TEXT_MAX = 200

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
AttrName = Annotated[str, Field(pattern=ID_PATTERN)]
EnumValue = Annotated[str, Field(pattern=ID_PATTERN)]
ItemId = Annotated[str, Field(pattern=ITEM_ID_PATTERN)]
AttrValue = StrictInt | StrictStr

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


# --- item types (schema 0.2, semantics 16.1) -----------------------------------------------------


class IntAttribute(_Model):
    type: Literal["int"]
    default: StrictInt = 0


class EnumAttribute(_Model):
    type: Literal["enum"]
    values: tuple[EnumValue, ...] = Field(min_length=1)
    default: EnumValue

    @model_validator(mode="before")
    @classmethod
    def _first_value_is_the_default(cls, data: Any) -> Any:
        # The default is filled in here so that writing it out does not change the diagram (D20, Q15).
        if isinstance(data, dict) and "default" not in data:
            values = data.get("values")
            if isinstance(values, list | tuple) and values:
                return {**data, "default": values[0]}
        return data

    @model_validator(mode="after")
    def _values_fit(self) -> EnumAttribute:
        if len(set(self.values)) != len(self.values):
            raise ValueError("an enum's values must not repeat")
        if self.default not in self.values:
            raise ValueError(f"the default '{self.default}' is not one of the enum's values")
        return self


class StringAttribute(_Model):
    type: Literal["string"]
    default: Annotated[StrictStr, Field(max_length=TEXT_MAX)] = ""


Attribute = Annotated[
    IntAttribute | EnumAttribute | StringAttribute,
    Field(discriminator="type"),
]


class ItemType(_Model):
    kind: Literal["item"]
    attributes: dict[AttrName, Attribute] = Field(default_factory=dict)


class FungibleType(_Model):
    kind: Literal["fungible"]


TypeDeclaration = Annotated[ItemType | FungibleType, Field(discriminator="kind")]


class InitialItem(_Model):
    id: ItemId
    attrs: dict[AttrName, AttrValue] = Field(default_factory=dict)


class OrderKey(_Model):
    by: AttrName
    dir: Literal["asc", "desc"] = "asc"


def _initial_form(value: Any) -> str:
    return "listed" if isinstance(value, list | tuple) else "count"


# A pool's initial contents of one type: a count, or for an item type a list of items (16.4). The
# form is told apart by shape, so that a mistake in a list is reported as one problem, in the list.
InitialContents = Annotated[
    Annotated[NonNegInt, Tag("count")] | Annotated[tuple[InitialItem, ...], Tag("listed")],
    Discriminator(_initial_form),
]


# --- nodes ----------------------------------------------------------------------------------------


class PoolNode(_Model):
    id: Id
    kind: Literal["pool"]
    activation: Activation = "passive"
    mode: Mode = "pull"
    how: How = "any"
    initial: dict[TypeName, InitialContents] = Field(default_factory=dict)
    max: NonNegInt | None = None

    def initial_count(self, rtype: str) -> int:
        value = self.initial.get(rtype, 0)
        return value if isinstance(value, int) else len(value)

    def initial_total(self) -> int:
        return sum(self.initial_count(t) for t in self.initial)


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
    # Schema 0.2, item types only (16.5, 16.7).
    filter: Expr | None = None
    order: tuple[OrderKey, ...] = ()
    set: dict[AttrName, AttrValue] = Field(default_factory=dict)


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
    # Schema 0.2, item types only (16.5, 16.7).
    filter: Expr | None = None
    order: tuple[OrderKey, ...] = ()
    set: dict[AttrName, AttrValue] = Field(default_factory=dict)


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


ItemsMode = Literal["tracked", "counted"]

# Fields that exist from schema 0.2 on. A 0.1 diagram may not use them (16.13).
ITEM_FIELDS: tuple[str, ...] = ("filter", "order", "set")
DIAGRAM_ITEM_FIELDS: tuple[str, ...] = ("types", "items")


class Diagram(_Model):
    schema_version: Literal["0.1", "0.2"]
    id: Id
    resolution: Literal["mm", "sorted", "shuffled"] = "mm"
    params: dict[Id, StrictInt] = Field(default_factory=dict)
    # Schema 0.2 (semantics section 16): declared resource types, and whether items are tracked.
    types: dict[TypeName, TypeDeclaration] = Field(default_factory=dict)
    items: ItemsMode = "tracked"
    nodes: tuple[Node, ...]
    connections: tuple[Connection, ...] = ()

    def to_json(self) -> dict[str, Any]:
        """The diagram as JSON data, with defaults written out and absent optional fields left out.

        A 0.1 diagram is written without the fields schema 0.2 added, so its canonical form, and
        with it its hash, is what the 0.1 engine gave (D19).
        """
        data: dict[str, Any] = self.model_dump(mode="json", by_alias=True, exclude_none=True)
        if self.schema_version == "0.1":
            for name in DIAGRAM_ITEM_FIELDS:
                data.pop(name, None)
            for c in data["connections"]:
                for name in ITEM_FIELDS:
                    c.pop(name, None)
            for n in data["nodes"]:
                for leg in n.get("legs", ()):
                    for name in ITEM_FIELDS:
                        leg.pop(name, None)
        return data

    def item_type(self, name: str) -> ItemType | None:
        declared = self.types.get(name)
        return declared if isinstance(declared, ItemType) else None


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
