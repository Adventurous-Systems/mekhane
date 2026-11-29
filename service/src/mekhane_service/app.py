"""The HTTP service over the core (docs/BUILD_PLAN.md, phases 3a and 3).

The HTTP endpoints are stateless: `step()` is pure and state is JSON, so each request carries
everything needed and the service keeps nothing between requests. The one exception is the WebSocket
in `live.py`, which keeps a diagram and its state for as long as its connection is open. Nothing is
stored on disk. The core never imports this package.
"""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from mekhane import ENGINE_VERSION
from mekhane.ethics import PURPOSES, consent_text, text_hash
from mekhane.recording import ConsentError, as_project, make_recording, verify_recording
from mekhane.runners import NativeRunner
from mekhane.schema import SCHEMA_VERSION, DiagramError, State, diagram_json_schema
from mekhane.schema.structure import format_loc
from mekhane.semantics import CompiledDiagram, InputError, compile_diagram, initial_state, step
from mekhane.trace import diagram_hash, make_header
from mekhane_service import media
from mekhane_service.live import live

# The repository root, when the service runs from a checkout: service/src/mekhane_service/app.py.
ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = Path(os.environ.get("MEKHANE_EXAMPLES", ROOT / "examples"))
WEB_DIST = Path(os.environ.get("MEKHANE_WEB_DIST", ROOT / "web" / "dist"))
MAX_STEPS = 10_000
# The service is licensed under AGPL-3.0-or-later. Section 13 asks anyone who runs a modified version
# for users over a network to offer them its source: set MEKHANE_SOURCE_URL to that source.
LICENCE = "AGPL-3.0-or-later"
SOURCE_URL = os.environ.get("MEKHANE_SOURCE_URL", "https://github.com/Adventurous-Systems/mekhane")
MAX_SWEEP_RUNS = 500
MAX_SWEEP_STEPS = 200_000


class Unprocessable(Exception):
    def __init__(self, errors: Sequence[Mapping[str, str]]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(e["msg"] for e in errors))


# A run's override of the diagram's `items` field (semantics 16.12).
ItemsMode = Literal["tracked", "counted"] | None


class ValidateRequest(BaseModel):
    diagram: dict[str, Any]
    items: ItemsMode = None


class InitRequest(BaseModel):
    diagram: dict[str, Any]
    seed: int = 0
    params: dict[str, int] | None = None
    items: ItemsMode = None


class StepRequest(BaseModel):
    diagram: dict[str, Any]
    state: dict[str, Any]
    params: dict[str, int] | None = None
    inputs: list[dict[str, Any]] = Field(default_factory=list)
    items: ItemsMode = None


class RunRequest(BaseModel):
    diagram: dict[str, Any]
    steps: int = Field(default=10, ge=0, le=MAX_STEPS)
    seed: int = 0
    params: dict[str, int] | None = None
    inputs: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    halt_on_violation: bool = False
    items: ItemsMode = None


class RecordRequest(BaseModel):
    project: dict[str, Any]
    steps: int = Field(default=10, ge=0, le=MAX_STEPS)
    seed: int = 0
    params: dict[str, int] | None = None
    inputs: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    title: str = Field(default="", max_length=200)
    session: list[dict[str, Any]] = Field(default_factory=list, max_length=100_000)
    workshop: dict[str, Any] | None = None
    consent: list[dict[str, Any]] = Field(default_factory=list, max_length=10_000)
    items: ItemsMode = None


class VerifyRequest(BaseModel):
    recording: dict[str, Any]


class SweepRequest(BaseModel):
    diagram: dict[str, Any]
    steps: int = Field(default=10, ge=0, le=MAX_STEPS)
    seed: int = 0
    runs: int = Field(default=1, ge=1, le=MAX_SWEEP_RUNS)
    grid: dict[str, list[int]] = Field(default_factory=dict)
    params: dict[str, int] | None = None
    items: ItemsMode = None


def _inputs(raw: Mapping[str, Any]) -> dict[int, list[Any]]:
    try:
        return {int(k): list(v) for k, v in raw.items()}
    except ValueError:
        raise Unprocessable([{"loc": "inputs", "msg": "inputs are keyed by step number"}]) from None


def research_mode() -> bool:
    """Research wording is offered only when the operator switches it on, after the ethics process."""
    return os.environ.get("MEKHANE_RESEARCH_MODE", "").strip().lower() == "on"


def _compile(
    diagram: Mapping[str, Any], params: Mapping[str, int] | None, items: str | None = None
) -> CompiledDiagram:
    try:
        return compile_diagram(diagram, params, items)
    except DiagramError as e:
        raise Unprocessable([i.to_json() for i in e.issues]) from None


def _state(data: Mapping[str, Any]) -> State:
    try:
        return State.model_validate(data)
    except ValidationError as e:
        raise Unprocessable(
            [{"loc": "state." + format_loc(x["loc"]), "msg": str(x["msg"])} for x in e.errors()]
        ) from None


def _examples() -> list[dict[str, Any]]:
    out = []
    for path in sorted(EXAMPLES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") == "mekhane-project":
            out.append(
                {
                    "id": path.stem,
                    "title": data.get("title", path.stem),
                    "description": data.get("description", ""),
                }
            )
    return out


def create_app() -> FastAPI:
    app = FastAPI(title="mekhane", version=ENGINE_VERSION)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.exception_handler(Unprocessable)
    async def _unprocessable(_: Request, exc: Unprocessable) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.exception_handler(RequestValidationError)
    async def _bad_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": format_loc(e["loc"][1:]), "msg": str(e["msg"])} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"errors": errors})

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "engine_version": ENGINE_VERSION,
            "schema_version": SCHEMA_VERSION,
            "video_conversion": media.available(),
            "research_mode": research_mode(),
            "licence": LICENCE,
            "source": SOURCE_URL,
        }

    @app.get("/api/schema")
    def schema() -> dict[str, Any]:
        return diagram_json_schema()

    @app.get("/api/examples")
    def examples() -> list[dict[str, Any]]:
        return _examples()

    @app.get("/api/examples/{example_id}")
    def example(example_id: str) -> Any:
        known = {e["id"] for e in _examples()}
        if example_id not in known:
            return JSONResponse(
                status_code=404, content={"errors": [{"loc": "id", "msg": "no such example"}]}
            )
        return json.loads((EXAMPLES / f"{example_id}.json").read_text(encoding="utf-8"))

    @app.get("/api/consent", response_model=None)
    def consent(purpose: str = Query("internal")) -> dict[str, Any] | JSONResponse:
        """The current consent wording for one purpose, and its fingerprint. Research wording is
        offered only in research mode (docs/ethics/session-logging.md)."""
        if purpose == "internal":
            text = consent_text("internal")
        elif purpose == "research" and research_mode():
            text = consent_text("research")
        elif purpose == "research":
            msg = (
                "research use is not switched on here: it needs the ethics process in"
                " docs/ethics/session-logging.md, then MEKHANE_RESEARCH_MODE=on"
            )
            return JSONResponse(
                status_code=403, content={"errors": [{"loc": "purpose", "msg": msg}]}
            )
        else:
            msg = f"purpose is one of {', '.join(PURPOSES)}"
            return JSONResponse(
                status_code=422, content={"errors": [{"loc": "purpose", "msg": msg}]}
            )
        return {
            "purpose": purpose,
            "version": text.get("version", 1),
            "text_hash": text_hash(text),
            "text": text,
        }

    @app.post("/api/validate")
    def validate(req: ValidateRequest) -> dict[str, Any]:
        try:
            cd = compile_diagram(req.diagram, None, req.items)
        except DiagramError as e:
            return {"ok": False, "errors": [i.to_json() for i in e.issues]}
        return {"ok": True, "diagram_hash": diagram_hash(cd.diagram), "errors": []}

    @app.post("/api/init")
    def init(req: InitRequest) -> dict[str, Any]:
        cd = _compile(req.diagram, req.params, req.items)
        state, events = initial_state(cd, req.seed)
        header = make_header(
            cd.diagram, seed=req.seed, params=cd.params, backend="native", items=cd.items_mode
        )
        return {"state": state.to_json(), "events": events, "header": header}

    @app.post("/api/step")
    def step_once(req: StepRequest) -> dict[str, Any]:
        cd = _compile(req.diagram, req.params, req.items)
        state = _state(req.state)
        try:
            new_state, events = step(cd, state, req.inputs)
        except InputError as e:
            raise Unprocessable([{"loc": "inputs", "msg": str(e)}]) from None
        return {"state": new_state.to_json(), "events": events}

    @app.post("/api/run")
    def run(req: RunRequest) -> dict[str, Any]:
        cd = _compile(req.diagram, req.params, req.items)
        inputs = _inputs(req.inputs)
        try:
            trace = (
                NativeRunner()
                .run(
                    cd,
                    steps=req.steps,
                    seed=req.seed,
                    inputs=inputs,
                    halt_on_violation=req.halt_on_violation,
                )
                .trace
            )
        except InputError as e:
            raise Unprocessable([{"loc": "inputs", "msg": str(e)}]) from None
        assert trace.final_state is not None
        return {
            "header": trace.header,
            "events": trace.events,
            "final_state": trace.final_state.to_json(),
            "trace_hash": trace.hash,
            "steps_run": trace.steps_run,
            "trace_jsonl": trace.to_jsonl(),
        }

    @app.post("/api/record")
    def record(req: RecordRequest) -> dict[str, Any]:
        project = as_project(req.project)
        _compile(project.get("diagram") or {}, req.params, req.items)
        try:
            recording = make_recording(
                project,
                steps=req.steps,
                seed=req.seed,
                params=req.params,
                inputs=_inputs(req.inputs),
                title=req.title,
                session=req.session,
                workshop=req.workshop,
                consent=req.consent,
                items=req.items,
            )
        except ConsentError as e:
            raise Unprocessable([{"loc": "consent", "msg": m} for m in e.problems]) from None
        except ValidationError as e:
            raise Unprocessable(
                [{"loc": format_loc(x["loc"]), "msg": str(x["msg"])} for x in e.errors()]
            ) from None
        except InputError as e:
            raise Unprocessable([{"loc": "inputs", "msg": str(e)}]) from None
        return recording.to_json()

    @app.post("/api/verify")
    def verify(req: VerifyRequest) -> dict[str, Any]:
        run = req.recording.get("run")
        steps = run.get("steps") if isinstance(run, dict) else None
        if isinstance(steps, int) and steps > MAX_STEPS:
            raise Unprocessable(
                [{"loc": "recording.run.steps", "msg": f"at most {MAX_STEPS} steps"}]
            )
        try:
            result = verify_recording(req.recording)
        except ValidationError as e:
            raise Unprocessable(
                [
                    {"loc": "recording." + format_loc(x["loc"]), "msg": str(x["msg"])}
                    for x in e.errors()
                ]
            ) from None
        except DiagramError as e:
            raise Unprocessable([i.to_json() for i in e.issues]) from None
        except InputError as e:
            raise Unprocessable([{"loc": "recording.run.inputs", "msg": str(e)}]) from None
        return result.to_json()

    @app.post("/api/sweep")
    def sweep(req: SweepRequest) -> dict[str, Any]:
        combos = 1
        for values in req.grid.values():
            combos *= len(values)
        total_runs = combos * req.runs
        if total_runs > MAX_SWEEP_RUNS or total_runs * req.steps > MAX_SWEEP_STEPS:
            raise Unprocessable(
                [
                    {
                        "loc": "runs",
                        "msg": f"a sweep is limited to {MAX_SWEEP_RUNS} runs and {MAX_SWEEP_STEPS} steps in total; this one asks for {total_runs} runs of {req.steps} steps",
                    }
                ]
            )
        cd = _compile(req.diagram, req.params, req.items)
        result = NativeRunner().sweep(
            cd, steps=req.steps, grid=req.grid, runs=req.runs, seed=req.seed
        )
        runs = []
        for index, trace in enumerate(result.traces):
            series: dict[str, list[int]] = {
                v: []
                for v in [*cd.pools, *sorted([*cd.computed_registers, *cd.interactive_registers])]
            }
            violations = 0
            for e in trace.events:
                if e["kind"] == "violation":
                    violations += 1
                elif e["kind"] == "state":
                    for pool, held in e["amounts"].items():
                        series[pool].append(sum(held.values()))
                    for reg, value in e["registers"].items():
                        series[reg].append(value)
            runs.append(
                {
                    "index": index,
                    "seed": trace.header["seed"],
                    "params": trace.header["params"],
                    "steps_run": trace.steps_run,
                    "trace_hash": trace.hash,
                    "violations": violations,
                    "series": series,
                }
            )
        return {"runs": runs}

    @app.post("/api/convert")
    async def convert(request: Request, to: str = Query(...)) -> Response:
        body = await request.body()
        try:
            video = media.convert(body, to)
        except media.ConversionError as e:
            return JSONResponse(
                status_code=e.status, content={"errors": [{"loc": "body", "msg": str(e)}]}
            )
        return Response(content=video, media_type=media.MEDIA_TYPES[to])

    app.add_api_websocket_route("/api/live", live)

    if WEB_DIST.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    return app


app = create_app()


def main(argv: Sequence[str] | None = None) -> None:
    import uvicorn

    parser = argparse.ArgumentParser(prog="mekhane-service", description="Run the mekhane API.")
    parser.add_argument("--host", default=os.environ.get("MEKHANE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MEKHANE_PORT", "8000")))
    args = parser.parse_args(argv)
    uvicorn.run(app, host=args.host, port=args.port)
