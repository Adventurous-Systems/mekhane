"""The influence study (studies/influence) as tests.

The hand-worked tables in ``studies/influence/expected`` must keep matching the engine and the
graph builder, the revised reading of the graph must miss nothing the engine shows, and question
Q38 read literally must keep missing what the study says it misses.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

STUDY = Path(__file__).resolve().parents[1] / "studies" / "influence"
DIAGRAMS = ("fee_evm", "fee_solana", "fee_sui", "starve")


@pytest.fixture(scope="module")
def study() -> ModuleType:
    spec = importlib.util.spec_from_file_location("influence_run", STUDY / "run.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def expected() -> Any:
    return json.loads((STUDY / "expected" / "runs.json").read_text(encoding="utf-8"))


def test_scripted_runs_match_the_hand_worked_tables(study: ModuleType, expected: Any) -> None:
    for name, result in study.check_runs(expected).items():
        assert result["flows_match"], name
        assert result["final_match"], name


def test_graph_matches_the_hand_worked_tables(study: ModuleType) -> None:
    exp_a = json.loads((STUDY / "expected" / "graph_a_fee_evm.json").read_text(encoding="utf-8"))
    exp_q = json.loads((STUDY / "expected" / "queries.json").read_text(encoding="utf-8"))
    result = study.check_graph(exp_a, exp_q)
    assert all(r["match"] for r in result["edges_a_fee_evm"].values())
    assert {k for k, r in result["queries"].items() if not r["match"]} == set()


@pytest.mark.parametrize("name", DIAGRAMS)
def test_revised_graph_misses_nothing_the_engine_shows(
    study: ModuleType, expected: Any, name: str
) -> None:
    result = study.differential(name, study.scripts_for(name, expected, 14), 14)
    assert result["B_all"]["missed"] == []


@pytest.mark.parametrize("name", ["fee_sui", "starve"])
def test_q38_as_drafted_misses_competition_for_a_balance(
    study: ModuleType, expected: Any, name: str
) -> None:
    result = study.differential(name, study.scripts_for(name, expected, 14), 14)
    assert result["A"]["missed"] != []
    assert result["B_direct"]["missed"] != []


def test_agent_case_matches_and_replays(study: ModuleType, expected: Any) -> None:
    result = study.agent_case(expected)
    assert result["clicks_match"]
    assert result["final_match"]
    assert result["replay_from_recorded_inputs_identical"]


def test_flow_matrices_match_the_hand_worked_tables(study: ModuleType, expected: Any) -> None:
    for name in ("fee_evm", "fee_solana", "fee_sui"):
        diagram = study.load(f"diagrams/{name}.json")
        notes = study.load(f"diagrams/{name}.notes.json")
        inputs = {int(k): v for k, v in expected[name]["inputs"].items()}
        assert (
            study.matrix(diagram, notes, study.run(diagram, inputs, 4)) == expected[name]["matrix"]
        )
