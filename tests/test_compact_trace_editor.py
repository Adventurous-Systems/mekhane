"""The editor's reader of compact traces (web/src/lib/recording.js) against the engine's.

The editor rebuilds the full trace of a version 2 recording to show it and to check its hash, so its
expansion must give the same bytes as `mekhane.trace.compact.expand_trace`. Runs with Node when it is
installed, and is skipped otherwise.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from mekhane.runners import NativeRunner
from mekhane.trace.compact import compact_trace, node_kinds

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

SCRIPT = """
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [lib, fixtures] = process.argv.slice(2);
const { expandTrace, nodeKinds } = await import(pathToFileURL(lib).href);
const bad = [];
for (const f of JSON.parse(readFileSync(fixtures, 'utf8'))) {
  if (expandTrace(f.compact, nodeKinds({ diagram: f.diagram })) !== f.full) bad.push(f.name);
}
process.stdout.write(JSON.stringify(bad));
"""


def _fixtures() -> list[dict[str, Any]]:
    out = []
    cases = sorted((ROOT / "conformance" / "cases").glob("item-*.json"))
    for path in cases:
        case = json.loads(path.read_text())
        if "error" in case or "steps" not in case:
            continue
        inputs = {int(k): v for k, v in case.get("inputs", {}).items()}
        trace = (
            NativeRunner()
            .run(
                case["diagram"],
                steps=case["steps"],
                seed=case.get("seed", 0),
                params=case.get("params") or None,
                inputs=inputs,
                items=case.get("items"),
            )
            .trace
        )
        out.append((case["id"], case["diagram"], trace.to_jsonl()))
    spec = importlib.util.spec_from_file_location(
        "d18_workloads_editor", ROOT / "studies" / "d18" / "workloads.py"
    )
    assert spec is not None and spec.loader is not None
    workloads = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = workloads
    spec.loader.exec_module(workloads)
    for name in ("disassembly", "logistics", "stock", "tokenise", "exchange"):
        diagram = getattr(workloads, name)(120, "ifc")
        out.append((name, diagram, NativeRunner().run(diagram, steps=40, seed=7).trace.to_jsonl()))
    for path in sorted((ROOT / "examples").glob("*.json")):
        diagram = json.loads(path.read_text())["diagram"]
        out.append(
            (path.stem, diagram, NativeRunner().run(diagram, steps=30, seed=3).trace.to_jsonl())
        )
    return [
        {"name": n, "diagram": d, "full": t, "compact": compact_trace(t, node_kinds(d))}
        for n, d, t in out
    ]


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_the_editor_expands_compact_traces_to_the_same_bytes(tmp_path: Path) -> None:
    fixtures = _fixtures()
    assert any(f["compact"] != f["full"] for f in fixtures)
    data = tmp_path / "fixtures.json"
    data.write_text(json.dumps(fixtures), encoding="utf-8")
    script = tmp_path / "check.mjs"
    script.write_text(SCRIPT, encoding="utf-8")
    assert NODE is not None
    done = subprocess.run(
        [NODE, str(script), str(ROOT / "web" / "src" / "lib" / "recording.js"), str(data)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(done.stdout) == []
