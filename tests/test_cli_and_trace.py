"""The command line, trace round trip, determinism and the frames extra."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mekhane.cli import main
from mekhane.frames import to_frame
from mekhane.runners import NativeRunner, available_runners, get_runner
from mekhane.trace import read_trace

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / "examples" / "logo.json"


def test_validate_prints_ok(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", str(LOGO)]) == 0
    assert capsys.readouterr().out.startswith("ok logo ")


def test_validate_reports_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps({"schema_version": "0.1", "id": "x", "nodes": [{"id": "all", "kind": "pool"}]})
    )
    assert main(["validate", str(bad)]) == 2
    assert "nodes[0].id" in capsys.readouterr().err


def test_run_writes_a_trace_that_reads_back(tmp_path: Path) -> None:
    out = tmp_path / "logo.jsonl"
    assert main(["run", str(LOGO), "--steps", "3", "--out", str(out)]) == 0
    trace = read_trace(out)
    states = [e["amounts"]["p"]["_"] for e in trace.events if e["kind"] == "state"]
    assert states == [7, 14, 28, 56]
    assert trace.steps_run == 3
    assert out.read_text().count("\n") == len(trace.events) + 1


def test_same_seed_same_trace_hash() -> None:
    a = NativeRunner().run(json.loads(LOGO.read_text())["diagram"], steps=5, seed=7).trace
    b = NativeRunner().run(json.loads(LOGO.read_text())["diagram"], steps=5, seed=7).trace
    assert a.hash == b.hash
    assert a.to_bytes() == b.to_bytes()


def test_runs_use_successive_seeds() -> None:
    result = NativeRunner().run(json.loads(LOGO.read_text())["diagram"], steps=1, runs=3, seed=4)
    assert [t.header["seed"] for t in result.traces] == [4, 5, 6]


def test_schema_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["schema"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Diagram"


def test_native_runner_is_registered() -> None:
    assert "native" in available_runners()
    assert get_runner("native").name == "native"
    with pytest.raises(LookupError):
        get_runner("nope")


def test_frames() -> None:
    commons = json.loads((ROOT / "examples" / "commons.json").read_text())["diagram"]
    frame = to_frame(NativeRunner().run(commons, steps=4, runs=2))
    assert list(frame["step"][:5]) == [-1, 0, 1, 2, 3]
    assert {"run", "seed", "fish", "fish._", "landed"} <= set(frame.columns)
    assert frame["fish"].iloc[0] == 20


def test_cadcad_frame() -> None:
    from mekhane.frames import to_cadcad_frame

    logo = json.loads(LOGO.read_text())["diagram"]
    frame = to_cadcad_frame(NativeRunner().run(logo, steps=3, runs=2))
    assert list(frame.columns[:6]) == ["simulation", "subset", "run", "substep", "timestep", "seed"]
    assert list(frame[frame["subset"] == 0]["p"]) == [7, 14, 28, 56]
    assert list(frame[frame["subset"] == 0]["timestep"]) == [0, 1, 2, 3]
