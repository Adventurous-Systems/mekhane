"""The models the D18 study runs. Each is a schema 0.2 diagram built for a number of items.

They are chosen to pull the encodings apart:

- `disassembly`: a building releases its elements top storey first, a gate grades them into one
  pool through three connections, and three filters send them on. Gate deliveries into one pool
  interleave, which a replay from flow events cannot order.
- `logistics`: loads pass through a delay to a random gate that sends them to two pools and loses
  some. Delays and losses, but no interleaving into one pool. Resolution `mm`.
- `stock`: a large store issues one element a step. Most items never move.
- `tokenise`: elements become tokens one a step through a one-to-one converter, which keeps the id.
- `exchange`: two pools swap everything every step. Every item moves every step.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

IFC_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
IFC_TYPES = ("IfcBeam", "IfcColumn", "IfcSlab")

BEAM: dict[str, Any] = {
    "kind": "item",
    "attributes": {
        "grade": {"type": "enum", "values": ["a", "b", "c"], "default": "c"},
        "storey": {"type": "int"},
        "ifc_type": {"type": "string"},
    },
}


def item_id(stem: str, i: int, style: str) -> str:
    """`short`: b17. `ifc`: a 22-character id in the IFC GlobalId alphabet, the same on every run."""
    if style == "short":
        return f"b{i}"
    digest = hashlib.sha256(f"{stem}:{i}".encode()).digest()
    return "".join(IFC_ALPHABET[b % 64] for b in digest[:22])


def beams(stem: str, n: int, style: str) -> list[dict[str, Any]]:
    return [
        {"id": item_id(stem, i, style), "attrs": {"storey": i % 12, "ifc_type": IFC_TYPES[i % 3]}}
        for i in range(n)
    ]


def _diagram(name: str, nodes: list[Any], connections: list[Any], **extra: Any) -> dict[str, Any]:
    return {
        "schema_version": "0.2",
        "id": name,
        "resolution": extra.pop("resolution", "sorted"),
        "types": extra.pop("types", {"beam": BEAM}),
        "nodes": nodes,
        "connections": connections,
        **extra,
    }


def _rc(cid: str, a: str, b: str, rate: str, **more: Any) -> dict[str, Any]:
    return {"id": cid, "kind": "resource", "from": a, "to": b, "type": "beam", "rate": rate, **more}


def disassembly(n: int, style: str) -> dict[str, Any]:
    return _diagram(
        "disassembly",
        [
            {
                "id": "building",
                "kind": "pool",
                "activation": "automatic",
                "mode": "push",
                "initial": {"beam": beams("A", n, style)},
            },
            {"id": "grader", "kind": "gate", "distribution": "deterministic"},
            {"id": "graded", "kind": "pool"},
            {"id": "sold", "kind": "pool", "activation": "automatic"},
            {"id": "reuse", "kind": "pool", "activation": "automatic"},
            {"id": "landfill", "kind": "drain", "activation": "automatic"},
        ],
        [
            _rc("inspect", "building", "grader", "20", order=[{"by": "storey", "dir": "desc"}]),
            _rc("to_a", "grader", "graded", "2", set={"grade": "a"}),
            _rc("to_b", "grader", "graded", "2", set={"grade": "b"}),
            _rc("to_c", "grader", "graded", "1", set={"grade": "c"}),
            _rc("sell", "graded", "sold", "8", filter="@grade == 'a'"),
            _rc("reclaim", "graded", "reuse", "8", filter="@grade == 'b'"),
            _rc("dump", "graded", "landfill", "8", filter="@grade == 'c'"),
        ],
    )


def logistics(n: int, style: str) -> dict[str, Any]:
    return _diagram(
        "logistics",
        [
            {
                "id": "yard",
                "kind": "pool",
                "activation": "automatic",
                "mode": "push",
                "initial": {"beam": beams("L", n, style)},
            },
            {"id": "truck", "kind": "delay", "delay": "3"},
            {"id": "sorter", "kind": "gate", "distribution": "random"},
            {"id": "site", "kind": "pool"},
            {"id": "store", "kind": "pool"},
        ],
        [
            _rc("load", "yard", "truck", "15"),
            _rc("unload", "truck", "sorter", "all"),
            _rc("to_site", "sorter", "site", "70"),
            _rc("to_store", "sorter", "store", "25"),
        ],
        resolution="mm",
    )


def stock(n: int, style: str) -> dict[str, Any]:
    return _diagram(
        "stock",
        [
            {
                "id": "store",
                "kind": "pool",
                "activation": "automatic",
                "mode": "push",
                "initial": {"beam": beams("S", n, style)},
            },
            {"id": "site", "kind": "pool"},
        ],
        [_rc("issue", "store", "site", "1", order=[{"by": "storey"}])],
    )


def tokenise(n: int, style: str) -> dict[str, Any]:
    token = {
        "kind": "item",
        "attributes": {
            "grade": {"type": "enum", "values": ["a", "b"], "default": "b"},
            "mass_kg": {"type": "int"},
            "status": {"type": "enum", "values": ["listed", "sold"]},
        },
    }
    return _diagram(
        "tokenise",
        [
            {"id": "yard", "kind": "pool", "initial": {"beam": beams("T", n, style)}},
            {"id": "cash", "kind": "pool", "initial": {"_": 2 * n}},
            {"id": "mint", "kind": "converter", "activation": "automatic"},
            {"id": "registry", "kind": "pool"},
        ],
        [
            _rc("take", "yard", "mint", "1"),
            {"id": "fee", "kind": "resource", "from": "cash", "to": "mint", "rate": "2"},
            {
                "id": "issue",
                "kind": "resource",
                "from": "mint",
                "to": "registry",
                "type": "token",
                "rate": "1",
                "set": {"mass_kg": "120"},
            },
        ],
        types={"beam": BEAM, "token": token},
    )


def exchange(n: int, style: str) -> dict[str, Any]:
    return _diagram(
        "exchange",
        [
            {
                "id": "left",
                "kind": "pool",
                "activation": "automatic",
                "mode": "push",
                "initial": {"beam": beams("X", n, style)},
            },
            {"id": "right", "kind": "pool", "activation": "automatic", "mode": "push"},
        ],
        [_rc("over", "left", "right", "all"), _rc("back", "right", "left", "all")],
    )


WORKLOADS: dict[str, Callable[[int, str], dict[str, Any]]] = {
    "disassembly": disassembly,
    "logistics": logistics,
    "stock": stock,
    "tokenise": tokenise,
    "exchange": exchange,
}
