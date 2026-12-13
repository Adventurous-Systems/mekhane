"""Fingerprints of every example and runnable conformance diagram on one backend, for comparing
backends that live in different environments (phase 2 of docs/PLAN.md).

Each adapter's tests compare it with the native runner inside its own environment. This compares the
three directly: run it once in each environment, then compare the files.

    uv run python tools/backend_fingerprints.py native > native.json
    (cd adapters/mekhane-radcad && uv run python ../../tools/backend_fingerprints.py radcad) > radcad.json
    (cd adapters/mekhane-cadcad && uv run python ../../tools/backend_fingerprints.py cadcad) > cadcad.json
    uv run python tools/backend_fingerprints.py --compare native.json radcad.json cadcad.json

A fingerprint is the SHA-256 of every run's header without its `backend` field, its events and its
final state, all as canonical JSON: what `mekhane.runners.compare.differences` compares.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mekhane.runners import get_runner
from mekhane.runners.protocol import RunResult
from mekhane.trace.canonical import canonical_json, sha256_hex

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(result: RunResult) -> str:
    lines: list[str] = []
    for trace in result.traces:
        lines.append(canonical_json({k: v for k, v in trace.header.items() if k != "backend"}))
        lines.extend(canonical_json(e) for e in trace.events)
        final = trace.final_state.to_json() if trace.final_state else None
        lines.append(canonical_json(final))
    return sha256_hex("\n".join(lines).encode("utf-8"))


def jobs() -> list[tuple[str, Mapping[str, Any], dict[str, Any]]]:
    out: list[tuple[str, Mapping[str, Any], dict[str, Any]]] = []
    for path in sorted((ROOT / "examples").glob("*.json")):
        diagram = json.loads(path.read_text(encoding="utf-8"))["diagram"]
        out.append((f"example/{path.stem}", diagram, {"steps": 15, "runs": 3, "seed": 5}))
    for path in sorted((ROOT / "conformance" / "cases").glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        if "error" in case:
            continue
        kwargs = {
            "steps": case["steps"],
            "seed": case["seed"],
            "params": case.get("params") or None,
            "inputs": {int(k): v for k, v in case.get("inputs", {}).items()},
            "items": case.get("items"),
        }
        out.append((f"case/{case['id']}", case["diagram"], kwargs))
    return out


def compute(backend: str) -> dict[str, str]:
    runner = get_runner(backend)
    return {name: fingerprint(runner.run(diagram, **kw)) for name, diagram, kw in jobs()}


def compare(paths: list[str]) -> int:
    tables = {p: json.loads(Path(p).read_text(encoding="utf-8")) for p in paths}
    names = sorted(set().union(*tables.values()))
    bad = 0
    for name in names:
        values = {p: t.get(name) for p, t in tables.items()}
        if len(set(values.values())) != 1:
            bad += 1
            print(f"differ: {name}: {values}")
    print(f"{len(names)} diagrams, {bad} differ across {', '.join(paths)}")
    return 1 if bad or not names else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "backend", nargs="?", help="the runner to fingerprint: native, radcad or cadcad"
    )
    parser.add_argument("--compare", nargs="+", metavar="FILE", help="compare fingerprint files")
    args = parser.parse_args()
    if args.compare:
        return compare(args.compare)
    if not args.backend:
        parser.error("name a backend, or give --compare")
    json.dump(compute(args.backend), sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
