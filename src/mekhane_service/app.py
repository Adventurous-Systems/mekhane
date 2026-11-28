"""A thin, stateless HTTP service over the core (docs/BUILD_PLAN.md, phase 3a).

The browser holds the state: `step()` is pure and state is JSON, so each request carries everything
needed and the service keeps nothing between requests. The core never imports this package.
"""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from mekhane import ENGINE_VERSION
from mekhane.runners import NativeRunner
from mekhane.schema import SCHEMA_VERSION, DiagramError, State, diagram_json_schema
from mekhane.schema.structure import format_loc
from mekhane.semantics import CompiledDiagram, InputError, compile_diagram, initial_state, step
from mekhane.trace import diagram_hash, make_header

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = Path(os.environ.get("MEKHANE_EXAMPLES", ROOT / "examples"))
WEB_DIST = Path(os.environ.get("MEKHANE_WEB_DIST", ROOT / "web" / "dist"))
MAX_STEPS = 10_000


class Unprocessable(Exception):
    def __init__(self, errors: Sequence[Mapping[str, str]]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(e["msg"] for e in errors))


class ValidateRequest(BaseModel):
    diagram: dict[str, Any]


class InitRequest(BaseModel):
    diagram: dict[str, Any]
    seed: int = 0
    params: dict[str, int] | None = None


class StepRequest(BaseModel):
    diagram: dict[str, Any]
    state: dict[str, Any]
    params: dict[str, int] | None = None
    inputs: list[dict[str, Any]] = Field(default_factory=list)


class RunRequest(BaseModel):
    diagram: dict[str, Any]
    steps: int = Field(default=10, ge=0, le=MAX_STEPS)
    seed: int = 0
    params: dict[str, int] | None = None
    inputs: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    halt_on_violation: bool = False


def _compile(diagram: Mapping[str, Any], params: Mapping[str, int] | None) -> CompiledDiagram:
    try:
        return compile_diagram(diagram, params)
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
    def health() -> dict[str, str]:
        return {"engine_version": ENGINE_VERSION, "schema_version": SCHEMA_VERSION}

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

    @app.post("/api/validate")
    def validate(req: ValidateRequest) -> dict[str, Any]:
        try:
            cd = compile_diagram(req.diagram)
        except DiagramError as e:
            return {"ok": False, "errors": [i.to_json() for i in e.issues]}
        return {"ok": True, "diagram_hash": diagram_hash(cd.diagram), "errors": []}

    @app.post("/api/init")
    def init(req: InitRequest) -> dict[str, Any]:
        cd = _compile(req.diagram, req.params)
        state, events = initial_state(cd, req.seed)
        header = make_header(cd.diagram, seed=req.seed, params=cd.params, backend="native")
        return {"state": state.to_json(), "events": events, "header": header}

    @app.post("/api/step")
    def step_once(req: StepRequest) -> dict[str, Any]:
        cd = _compile(req.diagram, req.params)
        state = _state(req.state)
        try:
            new_state, events = step(cd, state, req.inputs)
        except InputError as e:
            raise Unprocessable([{"loc": "inputs", "msg": str(e)}]) from None
        return {"state": new_state.to_json(), "events": events}

    @app.post("/api/run")
    def run(req: RunRequest) -> dict[str, Any]:
        cd = _compile(req.diagram, req.params)
        try:
            inputs = {int(k): v for k, v in req.inputs.items()}
        except ValueError:
            raise Unprocessable(
                [{"loc": "inputs", "msg": "inputs are keyed by step number"}]
            ) from None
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
        }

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
