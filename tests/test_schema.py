"""Validation rules of the schema and of compilation (semantics 2, 5, 6, 7 and Q5 to Q13)."""

from __future__ import annotations

from typing import Any

import pytest

from mekhane.schema import DiagramError, diagram_json_schema
from mekhane.semantics import compile_diagram


def diagram(
    nodes: list[dict[str, Any]], connections: list[dict[str, Any]] | None = None, **extra: Any
) -> dict[str, Any]:
    return {
        "schema_version": "0.1",
        "id": "d",
        "nodes": nodes,
        "connections": connections or [],
        **extra,
    }


POOL_A = {"id": "a", "kind": "pool", "initial": {"_": 5}}
POOL_B = {"id": "b", "kind": "pool"}
SOURCE = {"id": "s", "kind": "source", "activation": "automatic"}


def r(cid: str, origin: str, target: str, rate: str = "1", **extra: Any) -> dict[str, Any]:
    return {"id": cid, "kind": "resource", "from": origin, "to": target, "rate": rate, **extra}


def errors(d: dict[str, Any], params: dict[str, int] | None = None) -> list[str]:
    with pytest.raises(DiagramError) as info:
        compile_diagram(d, params)
    return [f"{i.loc}: {i.msg}" for i in info.value.issues]


def test_logo_loads() -> None:
    cd = compile_diagram(
        diagram([SOURCE, {"id": "p", "kind": "pool", "initial": {"_": 7}}], [r("f", "s", "p", "p")])
    )
    assert cd.pools == ("p",)


def test_rate_may_be_a_json_integer() -> None:
    cd = compile_diagram(diagram([SOURCE, POOL_B], [r("f", "s", "b", 3)]))  # type: ignore[arg-type]
    assert cd.diagram.connections[0].rate == "3"  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("d", "fragment"),
    [
        (diagram([POOL_A, {**POOL_B, "id": "a"}]), "already used"),
        (diagram([{**POOL_A, "id": "all"}]), "word of the expression language"),
        (diagram([{**SOURCE, "mode": "pull"}]), "nodes[0].mode"),
        (diagram([{"id": "x", "kind": "drain", "mode": "push"}]), "nodes[0].mode"),
        (diagram([{"id": "c", "kind": "converter", "how": "all"}]), "nodes[0].how"),
        (
            diagram([{"id": "e", "kind": "end", "condition": "1", "activation": "automatic"}]),
            "nodes[0].activation",
        ),
        (diagram([{"id": "g", "kind": "gate"}]), "nodes[0].distribution"),
        (diagram([{**POOL_A, "max": 3}]), "exceeds 'max'"),
        (diagram([POOL_A, POOL_B], [r("f", "a", "zz")]), "no node has id 'zz'"),
        (
            diagram([POOL_A, {"id": "x", "kind": "drain"}], [r("f", "x", "a")]),
            "cannot start at a drain",
        ),
        (diagram([POOL_A, SOURCE], [r("f", "a", "s")]), "cannot end at a source"),
        (
            diagram([SOURCE, POOL_B], [r("f", "s", "b", "all")]),
            "'all' is not a valid rate out of a source",
        ),
        (diagram([POOL_A, POOL_B], [r("f", "a", "b", "all + 1")]), "entire rate"),
        (diagram([SOURCE, POOL_B], [r("f", "s", "b", "dice(2) + dice(3)")]), "at most once"),
        (diagram([SOURCE, POOL_B], [r("f", "s", "b", "q")]), "no pool or register has id 'q'"),
        (
            diagram([SOURCE, POOL_B], [r("f", "s", "b", "s")]),
            "expressions read pools and registers only",
        ),
        (diagram([SOURCE, POOL_B], [r("f", "s", "b", "$k")]), "'$k' is not a parameter"),
        (diagram([SOURCE, POOL_B], [r("f", "s", "b", "1 +")]), "cannot parse"),
        (
            diagram([POOL_A, {"id": "e", "kind": "end", "condition": "dice(3) > 1"}]),
            "valid only in a rate",
        ),
        (diagram([POOL_A, {"id": "e", "kind": "end", "condition": "all"}]), "valid only as a rate"),
        (
            diagram([POOL_A, {"id": "dl", "kind": "delay", "delay": "1"}], [r("f", "a", "dl")]),
            "exactly one outgoing",
        ),
        (
            diagram(
                [POOL_A, POOL_B, {"id": "dl", "kind": "delay", "delay": "1"}],
                [r("f", "a", "dl"), r("g", "dl", "b", "1")],
            ),
            "must be 'all'",
        ),
        (
            diagram(
                [
                    POOL_A,
                    POOL_B,
                    {"id": "dl", "kind": "delay", "delay": "1", "activation": "automatic"},
                ]
            ),
            "nodes[2].activation",
        ),
        (
            diagram(
                [POOL_A, {"id": "dl", "kind": "delay", "delay": "1"}],
                [
                    r("f", "a", "dl"),
                    r("g", "dl", "a", "all"),
                    {"id": "t", "kind": "trigger", "from": "a", "to": "dl"},
                ],
            ),
            "only when a unit is due",
        ),
        (
            diagram(
                [POOL_A, POOL_B, {"id": "g", "kind": "gate", "distribution": "random"}],
                [
                    r("f", "a", "g"),
                    r("h", "g", "b", "50"),
                    {"id": "t", "kind": "trigger", "from": "g", "to": "a"},
                ],
            ),
            "triggers out of gates",
        ),
        (
            diagram(
                [POOL_A, POOL_B, {"id": "g", "kind": "gate", "distribution": "random"}],
                [r("f", "a", "g"), r("h", "g", "b", "50", type="w")],
            ),
            "one type",
        ),
        (
            diagram(
                [
                    POOL_A,
                    {"id": "g", "kind": "gate", "distribution": "random"},
                    {"id": "h", "kind": "gate", "distribution": "random"},
                ],
                [r("f", "a", "g"), r("x", "g", "h", "50"), r("y", "h", "g", "50")],
            ),
            "gates form a cycle",
        ),
        (
            diagram(
                [
                    POOL_A,
                    SOURCE,
                    {
                        "id": "tr",
                        "kind": "trader",
                        "legs": [
                            {"from": "a", "to": "s", "rate": "1"},
                            {"from": "a", "to": "a", "rate": "1"},
                        ],
                    },
                ]
            ),
            "must start and end at a pool",
        ),
        (
            diagram(
                [
                    POOL_A,
                    POOL_B,
                    {
                        "id": "tr",
                        "kind": "trader",
                        "legs": [
                            {"from": "a", "to": "b", "rate": "dice(2)"},
                            {"from": "b", "to": "a", "rate": "1"},
                        ],
                    },
                ]
            ),
            "cannot use 'dice' or 'range'",
        ),
        (
            diagram(
                [
                    POOL_A,
                    {"id": "x", "kind": "register", "expression": "y"},
                    {"id": "y", "kind": "register", "expression": "x"},
                ]
            ),
            "cycle",
        ),
        (
            diagram(
                [{"id": "x", "kind": "register", "activation": "interactive", "expression": "1"}]
            ),
            "interactive register",
        ),
        (
            diagram(
                [POOL_A, {"id": "e", "kind": "end", "condition": "1"}],
                [{"id": "t", "kind": "trigger", "from": "a", "to": "e"}],
            ),
            "cannot be triggered",
        ),
    ],
)
def test_rejected(d: dict[str, Any], fragment: str) -> None:
    found = errors(d)
    assert any(fragment in e for e in found), found


def test_unknown_run_parameter_is_rejected() -> None:
    found = errors(diagram([SOURCE, POOL_B], [r("f", "s", "b", "$k")], params={"k": 1}), {"j": 2})
    assert any("'j' is not a parameter" in e for e in found)


def test_run_parameter_overrides() -> None:
    cd = compile_diagram(
        diagram([SOURCE, POOL_B], [r("f", "s", "b", "$k")], params={"k": 1}), {"k": 4}
    )
    assert cd.params == {"k": 4}


def test_json_schema_exports() -> None:
    schema = diagram_json_schema()
    assert schema["title"] == "Diagram"
    assert "nodes" in schema["properties"]
