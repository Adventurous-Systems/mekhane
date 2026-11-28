"""Phase 3 service endpoints (docs/BUILD_PLAN.md section 9)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mekhane_service import media
from mekhane_service.app import create_app

ROOT = Path(__file__).resolve().parents[1]
client = TestClient(create_app())
COMMONS: dict[str, Any] = json.loads((ROOT / "examples" / "commons.json").read_text())
TIMBER: dict[str, Any] = json.loads((ROOT / "examples" / "timber.json").read_text())


def test_run_returns_the_exact_trace_bytes() -> None:
    body = client.post("/api/run", json={"diagram": COMMONS["diagram"], "steps": 3}).json()
    import hashlib

    assert hashlib.sha256(body["trace_jsonl"].encode()).hexdigest() == body["trace_hash"]
    assert body["trace_jsonl"].count("\n") == len(body["events"]) + 1


def test_record_then_verify() -> None:
    r = client.post(
        "/api/record",
        json={
            "project": TIMBER,
            "steps": 7,
            "inputs": {"5": [{"action": "click", "node": "site"}]},
            "title": "t",
        },
    )
    assert r.status_code == 200, r.text
    rec = r.json()
    assert rec["format"] == "mekhane-recording" and rec["project"]["layout"] == TIMBER["layout"]
    v = client.post("/api/verify", json={"recording": rec}).json()
    assert v["ok"] is True and v["first_difference"] is None
    rec["run"]["seed"] = 99  # timber is deterministic, so a new seed changes only the header line
    v = client.post("/api/verify", json={"recording": rec}).json()
    assert v["ok"] is False and v["first_difference"]["line"] == 1


def test_record_rejects_bad_inputs_and_diagrams() -> None:
    r = client.post(
        "/api/record",
        json={
            "project": TIMBER,
            "steps": 3,
            "inputs": {"0": [{"action": "click", "node": "logs"}]},
        },
    )
    assert r.status_code == 422 and r.json()["errors"][0]["loc"] == "inputs"
    bad = {**COMMONS["diagram"], "nodes": []}
    assert client.post("/api/record", json={"project": bad, "steps": 3}).status_code == 422
    assert client.post("/api/verify", json={"recording": {"format": "nope"}}).status_code == 422


def test_sweep_series_and_caps() -> None:
    r = client.post(
        "/api/sweep",
        json={"diagram": COMMONS["diagram"], "steps": 6, "runs": 2, "grid": {"catch": [2, 3]}},
    )
    assert r.status_code == 200, r.text
    runs = r.json()["runs"]
    assert [(x["params"]["catch"], x["seed"]) for x in runs] == [(2, 0), (2, 1), (3, 0), (3, 1)]
    # By hand: at a catch of 2 the stock holds at 20 (examples/commons.json).
    assert runs[0]["series"]["fish"] == [20] * 7
    assert len(runs[2]["series"]["landed"]) == runs[2]["steps_run"] + 1
    too_many = client.post(
        "/api/sweep",
        json={"diagram": COMMONS["diagram"], "steps": 10, "runs": 300, "grid": {"catch": [1, 2]}},
    )
    assert too_many.status_code == 422
    too_long = client.post(
        "/api/sweep", json={"diagram": COMMONS["diagram"], "steps": 10_000, "runs": 21}
    )
    assert too_long.status_code == 422


def test_convert_rejects_bad_requests() -> None:
    assert client.post("/api/convert?to=avi", content=b"x").status_code == 422
    assert client.post("/api/convert?to=mp4", content=b"").status_code == 422


@pytest.mark.skipif(not media.available(), reason="ffmpeg is not installed")
def test_convert_webm_to_mp4_and_gif(tmp_path: Path) -> None:
    webm = tmp_path / "in.webm"
    made = subprocess.run(
        [
            shutil.which("ffmpeg") or "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=64x48:d=1:r=4",
            "-c:v",
            "libvpx",
            str(webm),
        ],
        capture_output=True,
        check=False,
    )
    if made.returncode != 0:
        pytest.skip("this ffmpeg cannot write a WebM test clip")
    for to, media_type in (("mp4", "video/mp4"), ("gif", "image/gif")):
        r = client.post(
            f"/api/convert?to={to}",
            content=webm.read_bytes(),
            headers={"content-type": "video/webm"},
        )
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == media_type and len(r.content) > 100
    garbage = client.post("/api/convert?to=mp4", content=b"#EXTM3U\nfile:///etc/passwd\n")
    assert garbage.status_code == 422


def test_live_stream() -> None:
    with client.websocket_connect("/api/live") as ws:
        ws.send_json({"op": "step"})
        assert ws.receive_json()["type"] == "error"
        ws.send_json(
            {"op": "start", "diagram": COMMONS["diagram"], "seed": 0, "params": {"catch": 3}}
        )
        started = ws.receive_json()
        assert started["type"] == "started" and started["state"]["step"] == 0
        ws.send_json({"op": "step", "inputs": []})
        first = ws.receive_json()
        assert first["type"] == "step" and first["state"]["step"] == 1
        # By hand: at a catch of 3 the stock reaches 0 and the run ends after step 5.
        ws.send_json({"op": "play", "steps": 50, "interval_ms": 0})
        kinds = []
        while True:
            msg = ws.receive_json()
            kinds.append(msg["type"])
            if msg["type"] in ("ended", "paused", "error"):
                break
        assert kinds == ["step"] * 5 + ["ended"]
        ws.send_json({"op": "step", "inputs": []})
        assert ws.receive_json()["type"] == "ended"
        ws.send_json({"op": "start", "diagram": {"schema_version": "0.1"}})
        assert ws.receive_json()["type"] == "error"


def test_live_pause() -> None:
    with client.websocket_connect("/api/live") as ws:
        ws.send_json({"op": "start", "diagram": COMMONS["diagram"]})
        ws.receive_json()
        ws.send_json({"op": "play", "steps": 1000, "interval_ms": 50})
        assert ws.receive_json()["type"] == "step"
        ws.send_json({"op": "pause"})
        while (msg := ws.receive_json())["type"] == "step":
            pass
        assert msg["type"] == "paused"
        ws.send_json({"op": "play", "steps": 0})
        assert ws.receive_json()["type"] == "error"


def test_consent_text_is_served() -> None:
    body = client.get("/api/consent").json()
    assert body["purpose"] == "internal" and body["version"] == 1 and len(body["text_hash"]) == 64
    assert [i["key"] for i in body["text"]["items"] if i["required"]] == ["log", "replay"]
    assert client.get("/api/health").json()["research_mode"] is False


def test_research_wording_needs_research_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    refused = client.get("/api/consent?purpose=research")
    assert refused.status_code == 403 and "ethics process" in refused.json()["errors"][0]["msg"]
    assert client.get("/api/consent?purpose=other").status_code == 422
    monkeypatch.setenv("MEKHANE_RESEARCH_MODE", "on")
    body = client.get("/api/consent?purpose=research").json()
    assert body["purpose"] == "research" and "quote" in [i["key"] for i in body["text"]["items"]]
    assert client.get("/api/health").json()["research_mode"] is True


def test_record_with_session_log_and_consent() -> None:
    text_hash = client.get("/api/consent").json()["text_hash"]
    session = [
        {
            "at": "2026-11-28T14:03:12.481Z",
            "role": "Hub A",
            "step": 5,
            "action": "click",
            "node": "site",
        }
    ]
    workshop = {
        "title": "Reuse hub game",
        "organiser": "A. Organiser",
        "contact": "organiser@example.org",
    }
    consent = [
        {
            "at": "2026-11-28T14:00:00Z",
            "role": "Hub A",
            "event": "grant",
            "text_hash": text_hash,
            "items": ["log", "replay", "share"],
        }
    ]
    body = {
        "project": TIMBER,
        "steps": 7,
        "inputs": {"5": [{"action": "click", "node": "site"}]},
        "session": session,
        "workshop": workshop,
        "consent": consent,
    }
    rec = client.post("/api/record", json=body).json()
    assert rec["session"] == session and len(rec["consent_hash"]) == 64
    verdict = client.post("/api/verify", json={"recording": rec}).json()
    assert verdict["ok"] and verdict["consent_ok"] and verdict["shareable"]
    refused = client.post("/api/record", json={**body, "consent": []})
    assert refused.status_code == 422 and refused.json()["errors"][0]["loc"] == "consent"
    bad = client.post(
        "/api/record",
        json={
            "project": TIMBER,
            "steps": 1,
            "session": [{"at": "x", "step": 0, "action": "dance"}],
        },
    )
    assert bad.status_code == 422
