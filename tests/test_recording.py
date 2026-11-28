"""Recordings (docs/BUILD_PLAN.md section 9) and native sweeps."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mekhane.cli import main
from mekhane.ethics import consent_text, text_hash
from mekhane.recording import ConsentError, make_recording, verify_recording
from mekhane.runners import NativeRunner
from mekhane.runners.protocol import param_grid

ROOT = Path(__file__).resolve().parents[1]
COMMONS = json.loads((ROOT / "examples" / "commons.json").read_text())
TIMBER = json.loads((ROOT / "examples" / "timber.json").read_text())


def test_recording_verifies_and_matches_a_native_run() -> None:
    rec = make_recording(COMMONS, steps=8, seed=2, params={"catch": 3}, title="collapse")
    assert verify_recording(rec).ok
    native = NativeRunner().run(COMMONS["diagram"], steps=8, seed=2, params={"catch": 3}).trace
    assert rec.trace == native.to_jsonl()
    assert rec.trace_hash == native.hash
    assert rec.project["layout"] == COMMONS["layout"]


def test_inputs_are_recorded_and_replayed() -> None:
    clicks = {5: [{"action": "click", "node": "site"}]}
    rec = make_recording(TIMBER, steps=7, inputs=clicks)
    assert rec.run.inputs == {"5": [{"action": "click", "node": "site"}]}
    assert verify_recording(rec.to_json()).ok
    assert '"conn":"install"' in rec.trace


def test_tampered_trace_reports_the_first_differing_line() -> None:
    rec = make_recording(COMMONS, steps=4).to_json()
    lines = rec["trace"].splitlines(keepends=True)
    # Line 5 is the regrowth flow of step 0: 20 / 5 = 4 fish.
    assert '"conn":"grow"' in lines[4] and '"amount":4' in lines[4]
    lines[4] = lines[4].replace('"amount":4', '"amount":5')
    rec["trace"] = "".join(lines)
    result = verify_recording(rec)
    assert not result.ok
    assert result.first_difference is not None and result.first_difference.line == 5


def test_changed_seed_is_caught_by_rerunning() -> None:
    rec = make_recording(COMMONS, steps=4).to_json()
    rec["run"]["params"] = {"catch": 3}
    result = verify_recording(rec)
    assert not result.ok
    assert result.stored_trace_hash == result.trace_hash  # the stored trace is intact
    assert result.recomputed_hash != result.trace_hash  # but it is not what this run gives


def test_bare_diagram_becomes_a_project() -> None:
    rec = make_recording(COMMONS["diagram"], steps=2)
    assert rec.project["format"] == "mekhane-project"
    assert rec.project["layout"] == {}


def test_cli_record_and_verify(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "rec.json"
    assert (
        main(
            [
                "record",
                str(ROOT / "examples" / "commons.json"),
                "--steps",
                "6",
                "--param",
                "catch=3",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert main(["verify", str(out)]) == 0
    assert capsys.readouterr().out.startswith("ok ")
    data = json.loads(out.read_text())
    data["trace_hash"] = "0" * 64
    out.write_text(json.dumps(data))
    assert main(["verify", str(out)]) == 1


def test_param_grid_order() -> None:
    assert param_grid(None) == [{}]
    assert param_grid({"a": [1, 2], "b": [3, 4]}) == [
        {"a": 1, "b": 3},
        {"a": 1, "b": 4},
        {"a": 2, "b": 3},
        {"a": 2, "b": 4},
    ]


def test_native_sweep_matches_individual_runs() -> None:
    result = NativeRunner().sweep(
        COMMONS["diagram"], steps=6, grid={"catch": [2, 3]}, runs=2, seed=5
    )
    assert [(t.header["params"]["catch"], t.header["seed"]) for t in result.traces] == [
        (2, 5),
        (2, 6),
        (3, 5),
        (3, 6),
    ]
    single = NativeRunner().run(COMMONS["diagram"], steps=6, seed=6, params={"catch": 3}).trace
    assert result.traces[3].to_bytes() == single.to_bytes()


HASH = text_hash(consent_text())
WORKSHOP = {
    "title": "Reuse hub game",
    "organiser": "A. Organiser",
    "contact": "organiser@example.org",
}
SESSION = [
    {
        "at": "2026-11-28T14:03:12.481Z",
        "role": "Hub A",
        "step": 5,
        "action": "click",
        "node": "site",
    },
    {"at": "2026-11-28T14:03:15.002Z", "role": "Hub B", "step": 6, "action": "step"},
]
CONSENT = [
    {
        "at": "2026-11-28T14:00:00Z",
        "role": "Hub A",
        "event": "grant",
        "text_hash": HASH,
        "items": ["log", "replay", "share"],
    },
    {
        "at": "2026-11-28T14:00:30Z",
        "role": "Hub B",
        "event": "grant",
        "text_hash": HASH,
        "items": ["log", "replay"],
        "team": True,
    },
]
CLICKS = {5: [{"action": "click", "node": "site"}]}


def logged(**overrides: object) -> dict[str, object]:
    args: dict[str, object] = {
        "steps": 7,
        "inputs": CLICKS,
        "session": SESSION,
        "workshop": WORKSHOP,
        "consent": CONSENT,
    }
    args.update(overrides)
    return make_recording(TIMBER, **args).to_json()  # type: ignore[arg-type]


def test_session_log_with_consent_has_its_own_hashes_and_leaves_the_trace_alone() -> None:
    plain = make_recording(TIMBER, steps=7, inputs=CLICKS)
    rec = logged()
    assert rec["trace"] == plain.trace and plain.session_hash is None and plain.consent_hash is None
    assert len(rec["session_hash"]) == 64 and len(rec["consent_hash"]) == 64
    result = verify_recording(rec)
    assert result.ok and result.consent_ok and not result.shareable  # Hub B did not grant 'share'
    assert rec["session"][1] == {
        "at": "2026-11-28T14:03:15.002Z",
        "role": "Hub B",
        "step": 6,
        "action": "step",
    }


def test_tampering_with_the_log_or_the_consent_is_caught() -> None:
    rec = logged()
    rec["session"][0]["role"] = "Hub C"
    result = verify_recording(rec)
    assert not result.ok and not result.session_ok and result.first_difference is None
    rec = logged()
    rec["consent"][1]["items"] = ["log", "replay", "share"]
    result = verify_recording(rec)
    assert not result.ok and "do not match their stored hash" in result.consent_problems[0]


def test_every_role_sharing_makes_the_recording_shareable() -> None:
    grants = [{**c, "items": ["log", "replay", "share"]} for c in CONSENT]
    assert verify_recording(logged(consent=grants)).shareable


@pytest.mark.parametrize(
    ("consent", "workshop", "fragment"),
    [
        ([], WORKSHOP, "not covered by a grant"),
        (CONSENT[:1], WORKSHOP, "role 'Hub B'"),
        (CONSENT, None, "workshop details are missing"),
        ([{**CONSENT[0], "text_hash": "0" * 64}, CONSENT[1]], WORKSHOP, "does not know"),
        (
            [{**CONSENT[0], "items": ["log"]}, CONSENT[1]],
            WORKSHOP,
            "lacks the required statements: replay",
        ),
        (
            [{**CONSENT[0], "at": "2026-11-28T14:03:13Z"}, CONSENT[1]],
            WORKSHOP,
            "not covered by a grant",
        ),
        (
            [
                *CONSENT,
                {
                    "at": "2026-11-28T14:05:00Z",
                    "role": "Hub A",
                    "event": "withdraw",
                    "text_hash": HASH,
                },
            ],
            WORKSHOP,
            "withdrew consent",
        ),
    ],
)
def test_logs_not_covered_by_consent_are_refused(
    consent: object, workshop: object, fragment: str
) -> None:
    with pytest.raises(ConsentError) as info:
        logged(consent=consent, workshop=workshop)
    assert any(fragment in p for p in info.value.problems), info.value.problems


def test_withdrawal_with_the_role_removed_is_accepted() -> None:
    withdraw = {
        "at": "2026-11-28T14:05:00Z",
        "role": "Hub B",
        "event": "withdraw",
        "text_hash": HASH,
    }
    rec = logged(session=SESSION[:1], consent=[*CONSENT, withdraw])
    assert verify_recording(rec).consent_ok


def test_session_entries_are_validated() -> None:
    with pytest.raises(ValueError):
        make_recording(TIMBER, steps=1, session=[{"at": "x", "step": 0, "action": "dance"}])
    entry = {
        "at": "2026-11-28T14:04:00Z",
        "role": "Hub A",
        "step": 2,
        "action": "set",
        "register": "r",
        "value": 3,
    }
    rec = make_recording(TIMBER, steps=1, session=[entry], workshop=WORKSHOP, consent=CONSENT[:1])
    assert rec.to_json()["session"] == [entry]


RESEARCH_HASH = text_hash(consent_text("research"))


def test_internal_is_the_default_purpose() -> None:
    rec = logged()
    assert rec["workshop"]["purpose"] == "internal"
    assert verify_recording(rec).consent_ok


def test_research_wording_cannot_cover_an_internal_session() -> None:
    research = [{**c, "text_hash": RESEARCH_HASH} for c in CONSENT]
    with pytest.raises(ConsentError) as info:
        logged(consent=research)
    assert any(
        "research wording, but the session's purpose is internal" in p for p in info.value.problems
    )


def test_research_sessions_need_an_approval_reference() -> None:
    research = [{**c, "text_hash": RESEARCH_HASH} for c in CONSENT]
    without = {**WORKSHOP, "purpose": "research"}
    with pytest.raises(ConsentError) as info:
        logged(consent=research, workshop=without)
    assert any("approval reference" in p for p in info.value.problems)
    approved = {**without, "approval": "REC-2027-014"}
    assert verify_recording(logged(consent=research, workshop=approved)).consent_ok
