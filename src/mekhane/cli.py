"""Command line: ``mekhane validate | run | schema | hash``."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from mekhane import ENGINE_VERSION
from mekhane.runners import get_runner
from mekhane.schema import DiagramError, diagram_json_schema
from mekhane.semantics import InputError, compile_diagram
from mekhane.trace import canonical_json, diagram_hash, trace_hash_of_file


def _load_json(path: str) -> Any:
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def _diagram_data(data: Any) -> Any:
    """Accept a bare diagram or an editor project file holding one."""
    if isinstance(data, dict) and data.get("format") == "mekhane-project":
        return data.get("diagram")
    return data


def _params(pairs: Sequence[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        if not sep:
            raise SystemExit(f"--param needs name=value, not {pair!r}")
        try:
            out[name] = int(value)
        except ValueError:
            raise SystemExit(f"--param {name}: {value!r} is not an integer") from None
    return out


def _report(error: DiagramError) -> int:
    for issue in error.issues:
        print(f"{issue.loc}: {issue.msg}", file=sys.stderr)
    return 2


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        cd = compile_diagram(_diagram_data(_load_json(args.diagram)))
    except DiagramError as e:
        return _report(e)
    print(f"ok {cd.diagram.id} {diagram_hash(cd.diagram)}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    inputs: dict[int, list[Any]] = {}
    if args.inputs:
        raw = _load_json(args.inputs)
        inputs = {int(k): list(v) for k, v in raw.items()}
    try:
        cd = compile_diagram(_diagram_data(_load_json(args.diagram)), _params(args.param))
        result = get_runner(args.backend).run(
            cd,
            steps=args.steps,
            runs=args.runs,
            seed=args.seed,
            inputs=inputs,
            halt_on_violation=args.halt_on_violation,
        )
    except DiagramError as e:
        return _report(e)
    except InputError as e:
        print(f"input: {e}", file=sys.stderr)
        return 2
    for i, trace in enumerate(result.traces):
        if args.out:
            out = Path(args.out)
            if len(result.traces) > 1:
                out = out.with_name(f"{out.stem}.run{i}{out.suffix}")
            trace.write(out)
        elif not args.quiet:
            sys.stdout.write(trace.to_jsonl())
        print(
            f"run {i} seed {trace.header['seed']} steps {trace.steps_run} trace {trace.hash}",
            file=sys.stderr,
        )
    return 0


def cmd_schema(args: argparse.Namespace) -> int:
    text = json.dumps(diagram_json_schema(), indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def cmd_hash(args: argparse.Namespace) -> int:
    print(trace_hash_of_file(args.trace))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mekhane", description="Machinations-style simulation engine.")
    p.add_argument("--version", action="version", version=f"mekhane {ENGINE_VERSION}")
    sub = p.add_subparsers(dest="command", required=True)

    v = sub.add_parser("validate", help="check a diagram and print its hash")
    v.add_argument("diagram", help="diagram or project JSON file, or - for standard input")
    v.set_defaults(func=cmd_validate)

    r = sub.add_parser("run", help="run a diagram and write its trace as JSON Lines")
    r.add_argument("diagram", help="diagram or project JSON file, or - for standard input")
    r.add_argument("--steps", type=int, default=10)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--runs", type=int, default=1, help="run i uses seed + i")
    r.add_argument("--param", action="append", default=[], metavar="NAME=VALUE")
    r.add_argument("--inputs", help='JSON file: {"<step>": [action, ...]}')
    r.add_argument("--out", help="write the trace here instead of standard output")
    r.add_argument("--backend", default="native")
    r.add_argument("--halt-on-violation", action="store_true")
    r.add_argument("--quiet", action="store_true", help="print only the summary line")
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("schema", help="print the diagram JSON Schema")
    s.add_argument("--out")
    s.set_defaults(func=cmd_schema)

    h = sub.add_parser("hash", help="print the SHA-256 of a trace file")
    h.add_argument("trace")
    h.set_defaults(func=cmd_hash)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

__all__ = ["canonical_json", "main"]
