"""Run the D18 study: every model, at each size, through every encoding.

    uv run python studies/d18/run.py                  # the full matrix, as reported
    uv run python studies/d18/run.py --quick          # small sizes, a few seconds
    uv run python studies/d18/run.py --items 1000 --steps 100 --ids short --workloads stock

For each run the engine records the model once (encoding `every`, as the engine writes it) and steps
it once more to read its own state after every step. Each encoding is then projected from the
recorded trace and measured:

- size: canonical JSON Lines bytes; compressed with raw deflate, as a share link is; compressed with
  xz, as a file archive might be; and the length of the share link for the whole recording;
- cost: time to parse the trace and to rebuild every step's positions; and, for the step furthest
  from a full listing of positions, the flow events a replayer must read to show it and the time it
  takes;
- fidelity: the rebuilt positions compared with the engine's, step by step.

Sizes, link lengths, events read and fidelity are the same on every machine. Times are not.
"""

from __future__ import annotations

import argparse
import base64
import json
import lzma
import platform
import sys
import time
import zlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from positions import ENCODINGS, compare, encode, normalise, reads_per_step, replay, seek  # noqa: E402
from workloads import WORKLOADS  # noqa: E402

from mekhane import ENGINE_VERSION  # noqa: E402
from mekhane.recording import as_project, make_recording  # noqa: E402
from mekhane.runners import NativeRunner  # noqa: E402
from mekhane.schema import State  # noqa: E402
from mekhane.semantics import compile_diagram  # noqa: E402
from mekhane.trace.canonical import sha256_hex  # noqa: E402
from mekhane.trace.trace import to_jsonl  # noqa: E402

# web/src/lib/share.js: above this many characters a link is unreliable; share the file instead.
LINK_LIMIT = 1_500_000
LINK_PREFIX = len("https://example.org/#rec=")


def deflate_raw(data: bytes) -> int:
    """Raw deflate at zlib's default level, as the browser's CompressionStream('deflate-raw') [CONFIRM
    the level browsers use]."""
    c = zlib.compressobj(wbits=-15)
    return len(c.compress(data) + c.flush())


def link_chars(recording: dict[str, Any]) -> int:
    """The share link's length: deflate-raw of the recording's JSON, base64url without padding."""
    packed = zlib.compressobj(wbits=-15)
    data = json.dumps(recording, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    raw = packed.compress(data) + packed.flush()
    return LINK_PREFIX + len(base64.urlsafe_b64encode(raw).rstrip(b"="))


def truth_of(diagram: dict[str, Any], steps: int, seed: int) -> list[tuple[int, Any]]:
    """The engine's own positions after every step, read from its state, not from the trace."""
    out = []
    for r in NativeRunner().stepper(diagram, seed=seed):
        if r.step >= steps:
            break
        out.append((r.step, positions_of_state(r.state)))
    return out


def positions_of_state(state: State) -> Any:
    held = {p: {t: list(ids) for t, ids in row.items()} for p, row in state.held.items()}
    queued = {d: [i for e in q if len(e) == 3 for i in e[2]] for d, q in state.delays.items()}
    return normalise(held, queued)


def timed(fn: Any, *args: Any) -> tuple[Any, float]:
    start = time.perf_counter()
    value = fn(*args)
    return value, time.perf_counter() - start


def run_one(
    workload: str, n: int, steps: int, ids: str, seed: int, xz: bool
) -> list[dict[str, Any]]:
    diagram = WORKLOADS[workload](n, ids)
    kinds = {node.id: node.kind for node in compile_diagram(diagram).diagram.nodes}
    recording = make_recording(as_project(diagram), steps=steps, seed=seed).to_json()
    lines = [json.loads(line) for line in recording["trace"].splitlines()]
    header, events = lines[0], lines[1:]
    truth = truth_of(diagram, steps, seed)
    by_step = dict(truth)
    moves = sum(len(e.get("items", ())) for e in events if e["kind"] == "flow")
    rows = []
    for name in ENCODINGS:
        encoded = encode(events, name, kinds)
        text = to_jsonl([header, *encoded])
        data = text.encode("utf-8")
        _, parse_s = timed(lambda t: [json.loads(x) for x in t.splitlines()], text)
        rebuilt, replay_s = timed(replay, encoded, name, kinds)
        # The step furthest from a full listing: the most a replayer must read to show one step.
        worst_step, worst_reads = max(reads_per_step(encoded), key=lambda r: (r[1], -r[0]))
        (at_worst, read), seek_s = timed(seek, encoded, name, kinds, worst_step)
        assert read == worst_reads
        fidelity = compare(truth, rebuilt)
        link = link_chars({**recording, "trace": text, "trace_hash": sha256_hex(data)})
        rows.append(
            {
                "workload": workload,
                "items": n,
                "steps": steps,
                "ids": ids,
                "item_moves": moves,
                "encoding": name,
                "bytes": len(data),
                "deflate_bytes": deflate_raw(data),
                "xz_bytes": len(lzma.compress(data, preset=6)) if xz else None,
                "link_chars": link,
                "link_fits": link <= LINK_LIMIT,
                "parse_s": round(parse_s, 4),
                "replay_s": round(replay_s, 4),
                "worst_step": worst_step,
                "worst_flows_read": read,
                "worst_seek_s": round(seek_s, 4),
                "worst_seek_exact": at_worst == by_step[worst_step],
                "wrong_order_steps": fidelity.wrong_order,
                "wrong_place_steps": fidelity.wrong_place,
                "first_wrong_step": fidelity.first_wrong,
            }
        )
    return rows


def mb(n: int | None) -> str:
    if n is None:
        return ""
    return f"{n / 1e6:.2f}" if n >= 10_000 else f"{n / 1e6:.3f}"


def table(rows: list[dict[str, Any]]) -> str:
    head = (
        "| Model | Items | Encoding | Trace MB | Deflate MB | xz MB | Link fits | Steps wrong (order / place) "
        "| Flows read to show a step, at worst | Replay all s | Show that step s |\n"
        "| --- | ---: | --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |\n"
    )
    body = []
    for r in rows:
        wrong = (
            "none"
            if not r["wrong_order_steps"] and not r["wrong_place_steps"]
            else (f"{r['wrong_order_steps']} / {r['wrong_place_steps']} of {r['steps'] + 1}")
        )
        body.append(
            f"| {r['workload']} | {r['items']} | `{r['encoding']}` | {mb(r['bytes'])} | {mb(r['deflate_bytes'])} "
            f"| {mb(r['xz_bytes'])} | {'yes' if r['link_fits'] else 'no'} | {wrong} | {r['worst_flows_read']} "
            f"| {r['replay_s']:.3f} | {r['worst_seek_s']:.4f} |"
        )
    return head + "\n".join(body) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument(
        "--workloads",
        default=",".join(WORKLOADS),
        help="comma-separated, from: " + ", ".join(WORKLOADS),
    )
    p.add_argument("--items", default="100,1000,5000", help="comma-separated sizes")
    p.add_argument(
        "--steps", type=int, default=365, help="steps per run; 365 is a year of daily steps"
    )
    p.add_argument(
        "--ids",
        choices=("ifc", "short"),
        default="ifc",
        help="22-character IFC GlobalIds, or b1, b2, ...",
    )
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--no-xz", action="store_true", help="skip xz, the slowest measure")
    p.add_argument("--quick", action="store_true", help="items 50,200 and 60 steps")
    p.add_argument("--out", type=Path, default=None, help="write results.json and results.md here")
    args = p.parse_args(argv)
    sizes = [50, 200] if args.quick else [int(x) for x in args.items.split(",")]
    steps = 60 if args.quick else args.steps
    rows: list[dict[str, Any]] = []
    for workload in args.workloads.split(","):
        for n in sizes:
            started = time.perf_counter()
            rows.extend(run_one(workload, n, steps, args.ids, args.seed, not args.no_xz))
            print(f"{workload} {n} items: {time.perf_counter() - started:.1f} s", file=sys.stderr)
    md = table(rows)
    sys.stdout.write(md)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        meta = {
            "engine_version": ENGINE_VERSION,
            "python": platform.python_version(),
            "machine": platform.machine(),
            "run_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
            "seed": args.seed,
            "ids": args.ids,
        }
        (args.out / "results.json").write_text(
            json.dumps({"meta": meta, "rows": rows}, indent=1) + "\n", encoding="utf-8"
        )
        note = (
            f"Generated by `studies/d18/run.py` on {meta['run_at']}: engine {ENGINE_VERSION}, Python "
            f"{meta['python']} on {meta['machine']}, {args.ids} ids, seed {args.seed}, {steps} steps. Sizes, link "
            "fits, wrong steps and flows read are the same on every machine; times are this machine's.\n\n"
        )
        (args.out / "results.md").write_text(
            "# D18 study: results\n\n" + note + md, encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
