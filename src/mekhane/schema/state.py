"""State, input and event models (semantics sections 3, 4 and 10)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from mekhane.schema.diagram import AttrValue, Id, NonNegInt, TypeName


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ItemRecord(_Model):
    """One live item: its type and a value for every attribute of that type (semantics 16.2)."""

    type: TypeName
    attrs: dict[str, AttrValue]

    def to_json(self) -> dict[str, Any]:
        return {"type": self.type, "attrs": dict(self.attrs)}


# A delay queue entry is [due_step, amount], with the ids after them for an item type (16.3).
DelayEntry = tuple[NonNegInt, NonNegInt] | tuple[NonNegInt, NonNegInt, tuple[str, ...]]


class State(_Model):
    """Everything that changes during a run. JSON-serialisable; integers only, never floats."""

    step: NonNegInt
    seed: StrictInt
    # SEMANTICS-OPEN: Q18. Pools only; types with amount 0 are omitted.
    amounts: dict[Id, dict[TypeName, NonNegInt]]
    registers: dict[Id, StrictInt]
    triggered: tuple[Id, ...] = ()
    # SEMANTICS-OPEN: Q18. Each queue is a list of entries in arrival order.
    delays: dict[Id, tuple[DelayEntry, ...]] = Field(default_factory=dict)
    gate_counters: dict[Id, NonNegInt] = Field(default_factory=dict)
    ended: StrictBool = False
    # Items (semantics 16.3): every live item, and for each pool and item type its ids in pool order.
    items: dict[str, ItemRecord] = Field(default_factory=dict)
    held: dict[Id, dict[TypeName, tuple[str, ...]]] = Field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        """The state as JSON data. A state without items is written as schema 0.1 wrote it (D19)."""
        data: dict[str, Any] = self.model_dump(mode="json")
        if not self.items and not self.held:
            del data["items"]
            del data["held"]
        return data


class ClickInput(_Model):
    action: Literal["click"]
    node: Id


class SetInput(_Model):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    action: Literal["set"]
    register_: Id = Field(alias="register")
    value: StrictInt


Input = Annotated[ClickInput | SetInput, Field(discriminator="action")]


class FlowEvent(_Model):
    kind: Literal["flow"]
    step: StrictInt
    conn: str
    from_: Id = Field(alias="from")
    to: Id
    type: TypeName
    amount: NonNegInt
    # Item types only (semantics 16.11): the ids moved, and the attribute values applied.
    items: tuple[str, ...] | None = None
    set: dict[str, AttrValue] | None = None


class LossEvent(_Model):
    kind: Literal["loss"]
    step: StrictInt
    node: Id
    type: TypeName
    amount: NonNegInt
    items: tuple[str, ...] | None = None


class TriggerEvent(_Model):
    kind: Literal["trigger"]
    step: StrictInt
    conn: Id
    from_: Id = Field(alias="from")
    to: Id


class ViolationEvent(_Model):
    kind: Literal["violation"]
    step: StrictInt
    source: Id
    message: str


class StateEvent(_Model):
    kind: Literal["state"]
    step: StrictInt
    amounts: dict[Id, dict[TypeName, NonNegInt]]
    registers: dict[Id, StrictInt]
    # Tracked runs of diagrams with item types (D18): where every item is, in every state event,
    # and the full records in the initial one.
    held: dict[Id, dict[TypeName, tuple[str, ...]]] | None = None
    queued: dict[Id, tuple[str, ...]] | None = None
    items: dict[str, ItemRecord] | None = None


class EndEvent(_Model):
    kind: Literal["end"]
    step: StrictInt
    source: Id


class Header(_Model):
    kind: Literal["header"]
    schema_version: str
    engine_version: str
    diagram_hash: str
    seed: StrictInt
    params: dict[Id, StrictInt]
    resolution: str
    backend: str
    items: Literal["tracked", "counted"] | None = None  # schema 0.2 only (16.11)


TraceLine = Annotated[
    Header | FlowEvent | LossEvent | TriggerEvent | ViolationEvent | StateEvent | EndEvent,
    Field(discriminator="kind"),
]
