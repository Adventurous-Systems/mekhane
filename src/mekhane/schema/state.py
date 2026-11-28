"""State, input and event models (semantics sections 3, 4 and 10)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from mekhane.schema.diagram import Id, NonNegInt, TypeName


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class State(_Model):
    """Everything that changes during a run. JSON-serialisable; integers only, never floats."""

    step: NonNegInt
    seed: StrictInt
    # SEMANTICS-OPEN: Q18. Pools only; types with amount 0 are omitted.
    amounts: dict[Id, dict[TypeName, NonNegInt]]
    registers: dict[Id, StrictInt]
    triggered: tuple[Id, ...] = ()
    # SEMANTICS-OPEN: Q18. Each queue is a list of [due_step, amount] pairs in arrival order.
    delays: dict[Id, tuple[tuple[NonNegInt, NonNegInt], ...]] = Field(default_factory=dict)
    gate_counters: dict[Id, NonNegInt] = Field(default_factory=dict)
    ended: StrictBool = False

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = self.model_dump(mode="json")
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


class LossEvent(_Model):
    kind: Literal["loss"]
    step: StrictInt
    node: Id
    type: TypeName
    amount: NonNegInt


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


TraceLine = Annotated[
    Header | FlowEvent | LossEvent | TriggerEvent | ViolationEvent | StateEvent | EndEvent,
    Field(discriminator="kind"),
]
