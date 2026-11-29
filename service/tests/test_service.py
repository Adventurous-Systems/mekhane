"""The stateless service (docs/BUILD_PLAN.md section 5)."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from mekhane_service.app import create_app

client = TestClient(create_app())

LOGO: dict[str, Any] = {
    "schema_version": "0.1",
    "id": "logo",
    "nodes": [
        {"id": "s", "kind": "source", "activation": "automatic"},
        {"id": "p", "kind": "pool", "initial": {"_": 7}},
    ],
    "connections": [{"id": "f", "kind": "resource", "from": "s", "to": "p", "rate": "p"}],
}


def test_health() -> None:
    body = client.get("/api/health").json()
    assert (body["engine_version"], body["schema_version"]) == ("0.2.0", "0.2")
    assert isinstance(body["video_conversion"], bool)
    # AGPL-3.0 section 13: the service tells its users where its source is.
    assert body["licence"] == "AGPL-3.0-or-later"
    assert body["source"].startswith("https://")


def test_logo_stepped_three_times_gives_56() -> None:
    body = client.post("/api/init", json={"diagram": LOGO, "seed": 0}).json()
    state = body["state"]
    assert body["events"][-1]["amounts"] == {"p": {"_": 7}}
    seen = []
    for _ in range(3):
        r = client.post("/api/step", json={"diagram": LOGO, "state": state, "inputs": []})
        assert r.status_code == 200, r.text
        state = r.json()["state"]
        seen.append(state["amounts"]["p"]["_"])
    assert seen == [14, 28, 56]


def test_run_matches_the_stepped_result() -> None:
    body = client.post("/api/run", json={"diagram": LOGO, "steps": 3, "seed": 0}).json()
    assert body["steps_run"] == 3
    assert body["final_state"]["amounts"] == {"p": {"_": 56}}
    again = client.post("/api/run", json={"diagram": LOGO, "steps": 3, "seed": 0}).json()
    assert again["trace_hash"] == body["trace_hash"]


def test_invalid_diagram_gives_located_errors() -> None:
    bad = {
        **LOGO,
        "connections": [{"id": "f", "kind": "resource", "from": "s", "to": "p", "rate": "q"}],
    }
    r = client.post("/api/init", json={"diagram": bad})
    assert r.status_code == 422
    assert r.json()["errors"][0]["loc"] == "connections[0].rate"
    v = client.post("/api/validate", json={"diagram": bad}).json()
    assert v["ok"] is False and v["errors"]


def test_invalid_input_is_422() -> None:
    state = client.post("/api/init", json={"diagram": LOGO}).json()["state"]
    r = client.post(
        "/api/step",
        json={"diagram": LOGO, "state": state, "inputs": [{"action": "click", "node": "p"}]},
    )
    assert r.status_code == 422
    assert r.json()["errors"][0]["loc"] == "inputs"


def test_examples_include_logo() -> None:
    ids = [e["id"] for e in client.get("/api/examples").json()]
    assert "logo" in ids
    project = client.get("/api/examples/logo").json()
    assert project["format"] == "mekhane-project"
    assert client.get("/api/examples/nope").status_code == 404


def test_steps_are_capped() -> None:
    r = client.post("/api/run", json={"diagram": LOGO, "steps": 10_001})
    assert r.status_code == 422
