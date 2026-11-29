# Build plan: first engine and editor running

Written 28 November 2026, at the start of the build. It turns `docs/PLAN.md` (architecture and phases)
and `docs/semantics.md` (normative behaviour) into a sequence of work that ends with the engine and a
browser editor running together, then iterates from there.

## 1. State of the repository when this plan was written

- `README.md`: two lines.
- `PLAN.md`, `semantics.md` and a draft `CLAUDE (1).md`, uploaded at the repository root. No code, no
  packaging, no tests, no licence file.
- `CLAUDE.md` and `PLAN.md` refer to `docs/PLAN.md` and `docs/semantics.md`, so the first commit moves
  the two documents into `docs/` and renames the draft to `CLAUDE.md`. No content was changed by the
  move.
- `docs/semantics.md` v0.1 is a draft: decisions D1 to D8 await sign-off, and section 12 lists 54
  conformance case ids. Reading it to build the engine raised nineteen questions, recorded as Q1 to Q19 (a twentieth, Q20, came from the conformance case author)
  in its section 15 with the conservative behaviour implemented for each.

## 2. Target: milestone "engine and editor running"

Done means all of the following, checked on a clean clone:

1. `uv sync --all-extras && uv run pytest -q` passes, including every conformance case in
   `conformance/cases/` and the hypothesis conservation test.
2. `uv run ruff check . && uv run ruff format --check . && uv run mypy --strict src` pass.
3. `uv run mekhane run examples/logo.json --steps 3` prints a trace whose states read 7, 14, 28, 56, and
   two runs with the same seed print the same trace hash.
4. `uv run mekhane-service` starts the API on port 8000; `cd web && npm install && npm run dev` starts the
   editor on port 5173.
5. In the browser: open the logo example, press Step three times, and see pool `p` read 56 and a chart
   with four points. Build a source, pool and drain from the palette, run 20 steps, scrub the result.
6. A Playwright smoke test does step 5 automatically.

### Scope change against `CLAUDE.md`

`CLAUDE.md` limits sessions to phases 0 and 1 and excludes the service and the web editor. On
28 November 2026 the owner asked for the first engine and frontend to be running. This plan therefore
adds a thin slice of phase 3, called **3a** below, and `CLAUDE.md` is updated to say so. Everything else
that `CLAUDE.md` excludes stays excluded: radCAD and cadCAD adapters, instance resources, components,
policy nodes, hooks, recording beyond the run trace, sign-in and storage.

Phase 3a is deliberately small so it does not swallow the budget, which `docs/PLAN.md` names as a risk:

- The service is **stateless**. `step()` is pure and state is JSON, so the browser holds the state and
  sends it back with each step. No sessions, no database, no WebSocket yet.
- The editor reads and writes diagrams exactly as the schema defines them. Node positions live in a
  separate `layout` object beside the diagram, so the schema and the diagram hash are untouched.

## 3. Architecture of the slice

Since 29 November 2026 the service is its own package in `service/` (`mekhane-service`), as the
backend adapters are, so that the engine's package carries only the engine's licence. Paths below
are as first planned.

```
web/  (React 18, Vite 6, @xyflow/react 12, zustand 5: the SpaceTope and AFlow stack, plain JSX)
  |  fetch /api/...  (Vite proxies to :8000 in development)
  v
src/mekhane_service/  (FastAPI, stateless; extra mekhane[service])
  |  imports
  v
src/mekhane/  (the core; runtime dependency pydantic v2 only)
  schema/     pydantic models, validation, JSON Schema export
  semantics/  expressions, draws, step()
  trace/      canonical JSON, hashing, trace writer and reader
  runners/    runner protocol, native runner, entry-point lookup
  frames.py   results as a pandas data frame (extra mekhane[frames])
  cli.py      mekhane validate | run | schema | hash
```

Dependency direction is `schema <- semantics <- trace <- runners <- cli`, and `mekhane_service` sits
outside the core: nothing in `src/mekhane/` imports it. `trace` sits below `runners` because the runner
writes the trace; `semantics` produces events as plain data and knows nothing about files.

The service is a second top-level package in the same distribution, behind an extra, rather than a
separate distribution. That keeps one `uv sync` for now; it can be split out when the service grows
(phase 3 proper), as the radCAD adapter will be.

## 4. Work breakdown

Each milestone ends in something that can be run or tested. Milestones A to F are phase 1; G to I are
phase 3a. B and C can proceed in parallel with F; H can proceed in parallel with everything from B, once
the API contract in section 5 is fixed.

### A. Foundation

- `pyproject.toml` (hatchling, `src/` layout, Python `>=3.11`), `.python-version` 3.11.
- Extras: `frames` (pandas), `service` (fastapi, uvicorn). Dev group: pytest, hypothesis, ruff, mypy,
  httpx, pandas-stubs.
- Ruff, ruff format and `mypy --strict` configuration; `.gitignore`.
- GitHub Actions: Python 3.11 and 3.12 running tests, lint and types; Node 22 building `web/`.
- `docs/schema-changelog.md` with the 0.1 entry.

Acceptance: an empty test run, lint and types pass in CI.

### B. Schema (`mekhane.schema`)

- Pydantic v2 models, frozen, `extra="forbid"`, strict integers so `true` is never read as 1:
  `Diagram`, one model per node kind as a discriminated union on `kind`, one per connection kind,
  `State`, input actions, events.
- Structural validation beyond the field types, each error with a location and a sentence: unique ids,
  the id pattern and reserved words (Q6), endpoints exist, the kind rules of Q9 to Q13, a delay's single
  outgoing connection, `initial` within `max`, register cycles (Q8), gate cycles (Q10), expression parse
  and name resolution, rate-only forms only where Q5 allows.
- `effective_mode`, `effective_how` and the resolution group of each node kind (8.2, Q13).
- JSON Schema export for the editor and for `mekhane schema`.

Acceptance: unit tests for every validation rule; the logo diagram from section 2 of the semantics loads.

### C. Expressions (`mekhane.semantics.expr`)

- Tokeniser and recursive-descent parser written here; no `eval`, `exec` or `ast` on diagram content.
- Precedence, lowest first: `or`, `and`, `not`, comparison (non-associative, Q3), `+ -`, `* / %`,
  unary `-`, primary.
- AST as frozen dataclasses. A static pass lists the names an expression reads (for validation and for
  register ordering) and the random forms it contains (Q5).
- Evaluator over an environment of pool amounts, registers, parameters, step, seed and the draw key.
  Faults (Q4, Q5) return 0 and record a violation for the caller.

Acceptance: `expr-01` to `expr-07` plus unit tests for precedence, faults and parse errors.

### D. One step (`mekhane.semantics.step`)

`step(diagram, state, inputs) -> (state, events)`, pure, following section 8 phase by phase:

1. Inputs: apply `set`, collect `click`; reject invalid inputs (Q17).
2. Active set: the five rules of 8.1, minus nodes disabled by an activator (Q19).
3. Rates: every resource connection in ascending id order, then trader legs (Q12); negative to 0 (D8).
4. Resolve: the groups of 8.2, Fisher-Yates with counter-based draws (section 9, Q14); claims with
   `available` and `room` from start-of-step state less claims made (8.3, Q11); `any` and `all` with
   combined totals; once per connection per step (Q1); gates distributing instantly (6.5, Q10);
   converters and traders atomic (6.4, 6.7); due delays pushing in arrival order (6.6, Q9).
5. Commit: amounts, delay queues, gate counters, the next `triggered` from satisfied fired nodes (7.2,
   D5).
6. Post: registers in dependency order (Q8), assertions, end conditions; events in the order of section
   10, one flow per connection (Q2).

Acceptance: every conformance case except the determinism ones; the logo model gives 7, 14, 28, 56.

### E. Trace and native runner (`mekhane.trace`, `mekhane.runners`)

- Canonical JSON (sorted keys, `,` and `:`, UTF-8, newline-terminated), a guard that rejects floats.
- `diagram_hash` (Q15), header, the step -1 state event, trace hash.
- `Runner` protocol as in `docs/PLAN.md` (`run`, `stepper`), plus keyword-only `inputs` and
  `halt_on_violation`; `NativeRunner`; lookup through the `mekhane.runners` entry-point group, the only
  extension point used in this phase.
- `RunResult` with one trace per run (Q16); `mekhane.frames.to_frame()` behind the `frames` extra.

Acceptance: `det-01` to `det-03`; trace read back equals trace written.

### F. Command line and conformance suite

- `mekhane validate`, `mekhane run DIAGRAM --steps N --seed S [--param k=v] [--inputs FILE]
  [--out FILE] [--halt-on-violation]`, `mekhane schema`, `mekhane hash TRACE`. Standard library
  `argparse` only.
- `conformance/cases/*.json` for all 54 ids in section 12, each with a written hand derivation, authored
  from the document without running the engine, plus one case per open question that changes behaviour.
- `tests/test_conformance.py`, one parametrised test; property checks as in `conformance/README.md`.
- `tests/test_conservation.py`: hypothesis generates small diagrams of every node kind and checks
  conservation (8.6) after every step.
- `examples/`: the logo model and three small teaching diagrams (a renewable commons, a converter chain,
  a gate split), each as an editor project file.

Acceptance: all of phase 1 in `docs/PLAN.md`: all cases pass, the same seed gives the same trace hash,
the logo model gives 7, 14, 28, 56.

### G. Thin service (`mekhane_service`, phase 3a)

The API contract is in section 5. FastAPI app, `mekhane-service` console script running uvicorn, CORS
for the Vite dev server, and the built editor served from `web/dist` when it exists, so one process can
host both. Tests with FastAPI's test client.

Acceptance: logo stepped three times through `/api/step` gives 56; invalid diagrams give 422 with
located errors.

### H. Editor (`web/`, phase 3a)

- Canvas: one custom node per kind, with the conventional Machinations shapes drawn in SVG (pool
  circle, source and drain triangles, converter, gate diamond, delay, trader, register, end, assertion),
  pool amounts shown live. Resource connections solid with the rate as label; triggers dashed;
  activators dotted with the condition.
- Palette: click or drag to add any node kind with valid defaults. Connections drawn by dragging
  between handles; the kind is chosen in a toolbar (resource, trigger, activator).
- Inspector: edits every field of the selected node or connection, only the fields that kind accepts.
- Diagram settings: id, resolution, parameters.
- Run bar: seed, Reset, Step, Play and Pause with speed, Run N steps; clicking an interactive node while
  live queues a `click` for the next step; interactive registers get a value box.
- Results: a line chart of every pool and register over steps, a step scrubber over the last run, an
  event list, and a violations panel. Validation errors are listed with their location and highlight the
  node.
- Files: open an example; import and export a project file; import a bare diagram with an automatic
  layered layout.
- Project file: `{"format": "mekhane-project", "version": 1, "diagram": {...}, "layout": {"<node id>":
  {"x": 0, "y": 0}}}`.

Acceptance: `npm run build` passes; the browser checks of section 2 item 5.

### I. Integration

- `e2e/` Playwright smoke test against the service and the Vite preview build.
- `README.md`: what mekhane is, quick start for the engine, the command line and the editor.
- `CLAUDE.md`: scope line updated for phase 3a.

## 5. API contract (phase 3a)

All bodies are JSON. Diagram errors are HTTP 422 with `{"errors": [{"loc": "<path>", "msg": "<sentence>"}]}`.

| Method and path | Request | Response |
| --- | --- | --- |
| `GET /api/health` | | `{"engine_version", "schema_version"}` |
| `GET /api/schema` | | JSON Schema of the diagram |
| `GET /api/examples` | | `[{"id", "title", "description"}]` |
| `GET /api/examples/{id}` | | a project file |
| `POST /api/validate` | `{"diagram"}` | `{"ok": true, "diagram_hash", "errors": []}` or `{"ok": false, "errors": [...]}`, always 200 |
| `POST /api/init` | `{"diagram", "seed", "params"}` | `{"state", "events", "header"}`: the initial state and the step -1 events |
| `POST /api/step` | `{"diagram", "state", "params", "inputs": [action, ...]}` | `{"state", "events"}` for one step |
| `POST /api/run` | `{"diagram", "steps", "seed", "params", "inputs": {"<step>": [action, ...]}, "halt_on_violation"}` | `{"header", "events", "final_state", "trace_hash", "steps_run"}` |

`steps` for `/api/run` is capped at 10,000 in this slice. Invalid inputs (Q17) are 422 as well.

## 6. After the milestone

Ordered; each item is a pull request or a small group of them.

1. **Sign-off pass.** The owner reviews D1 to D8 and Q1 to Q19; any change becomes a semantics edit, a
   case edit and a code edit together. Phase 0's acceptance test: two people who did not write the
   semantics each predict five cases from the text alone [CONFIRM who].
2. **Decisions in `docs/PLAN.md`.** Licence, name, editor-first or AFlow node pack first. Until the
   licence is chosen, no `LICENSE` file is added.
3. **Editor depth.** Undo and redo, copy and paste, keyboard shortcuts, run comparison (two traces side
   by side), a parameter panel that turns any constant into a sweep (needs the batch API below).
4. **Batch runs.** `runs > 1` and parameter sweeps through the native runner and the API, as data frames
   in notebooks; this is the native half of phase 2 before radCAD.
5. **Phase 2 adapters.** `mekhane-radcad` and `mekhane-cadcad` as separate packages in their own
   environments; equivalence test of final states on all three backends.
6. **Phase 3 proper.** WebSocket step stream, recordings (run trace, session log, media), share by link,
   replay without the server, storage and sign-in once decided. A Pyodide spike to run the core in the
   browser, which could remove the server for single runs.
7. **Phase 4 libraries.** Components and instance pools, instance resources, units, then the token,
   commons and AEC libraries and the three reference scenarios.
8. **Phase 5 hooks.** TRACE source and Hardhat replay, Topologic source and event sink, SpaceTope demand
   schedule.
9. **AFlow node pack**, if chosen: the editor's node components already use AFlow's stack.

## 7. Risks for this slice

| Risk | Mitigation |
| --- | --- |
| Hand-derived expected values contain mistakes | Each case carries its derivation; a failing case is re-derived from the document before code or case is changed. |
| Open questions are answered differently at sign-off | Every dependent line of code is marked `# SEMANTICS-OPEN: Q<n>`, and every such question has a case, so a change is found by search and caught by a test. |
| The editor grows past the slice | The section 4 H list is the whole of it; anything else goes to section 6. |
| A stateless service sends the whole diagram on every step | Acceptable at teaching sizes; the WebSocket stream of phase 3 removes it. |
| The service in the same distribution as the core | It is a separate top-level package behind an extra, and no core module imports it. |

## 8. Status

Updated 28 November 2026.

| Milestone | State |
| --- | --- |
| A. Foundation | Done. CI runs Python 3.11 and 3.12, the editor build, and each adapter in its own environment. |
| B. Schema | Done, with JSON Schema export. |
| C. Expressions | Done. |
| D. One step | Done. Every dependent line is marked `# SEMANTICS-OPEN: Q<n>`. |
| E. Trace and native runner | Done, with the frames extra and a cadCAD-convention frame. |
| F. Command line and conformance | Done: 86 hand-derived cases (all 54 ids of section 12, 12 for open questions, 20 rejections), written from the document by an agent that never read or ran the engine. All pass. The author raised Q20 (operator precedence). |
| G. Service | Done. |
| H. Editor | Done. |
| I. Integration | Done: `e2e/smoke.mjs` passes against the service and the editor. |

All six checks of section 2 pass.

### Phase 2: backends (done, at the owner's request)

- `mekhane.runners.blocks` compiles a diagram into the state-update-block convention radCAD and cadCAD
  share, and rebuilds their result rows into mekhane traces. It imports neither library.
- `adapters/mekhane-radcad` (radCAD 0.14.0, GPL-3.0, numpy 1.26.3) and `adapters/mekhane-cadcad`
  (cadCAD 0.5.3, MIT, numpy 2) are separate packages, each with its own environment and lock, registered
  as runners `radcad` and `cadcad`. `mekhane run --backend radcad` works from an adapter's environment.
- Acceptance: on every example and every runnable conformance diagram, both backends give the same
  events and final state as the native runner; a 1,000-run sweep through radCAD completes in about
  9 s on 4 cores. Not yet done: a cross-environment check in CI that compares the three backends'
  outputs directly (equality to native on each side implies it).

### Phase 5 groundwork

`mekhane.hooks` defines the `Source` and `Sink` protocols and their entry-point groups. Surveys of
TRACE-public and CryptoTwin1 are in `docs/research/`. The simulations themselves wait for the owner's
go-ahead after phase 2, ideally once phase 4's instance resources exist.

### Next, in order

1. Phase 3, editor first (section 9), at the owner's request on 28 November 2026.
2. The sign-off pass on D1 to D8 and Q1 to Q20, and phase 0's reader test [CONFIRM who].
3. Phase 4; then the TRACE and CryptoTwin simulations, as the owner chooses.

## 9. Phase 3: record, share, replay, export (editor first)

The owner chose on 28 November 2026 to build the standalone editor first rather than an AFlow node pack.
The editor keeps AFlow's stack, so a node pack stays possible later.

Acceptance, from `docs/PLAN.md`: a commons model is built in the browser, recorded, shared by link,
replayed without the server, and exported as video.

### In scope

| Part | What is built |
| --- | --- |
| Recording | A recording file: the project (diagram and layout), the seed, parameters and per-step inputs that drove the run, the run trace as canonical JSON Lines, and its SHA-256. The service produces the trace, so its bytes and hash are exactly the engine's. Anyone can re-run the recording and check the hash. |
| Share by link | The recording, compressed (`deflate-raw`) and base64url-encoded, in the URL fragment: `#rec=...`. A fragment never reaches a server, so sharing needs no storage, no accounts, and reveals nothing to the host. Large recordings fall back to a file. |
| Replay without the server | A replay mode that reads the trace's states and events, with play, scrub and step, and makes no API call. It works from a share link or a file with the service stopped. Verify re-runs the recording through the service when one is reachable. |
| Video | WebM recorded in the browser: each replayed step is drawn to a canvas and captured with `MediaRecorder`. The service converts WebM to MP4 or GIF with ffmpeg when it is installed. |
| Runs and sweeps | Run controls take a number of runs; a parameter panel turns any parameter into a sweep. Charts overlay the runs. |
| Compare two runs | Load a second recording beside the first: overlaid charts and the first step where they differ. |
| Live stream | A WebSocket that holds one compiled diagram and its state for the connection and streams steps, so Play no longer resends the diagram each step. The stateless endpoints stay. |
| Hosting | A container image: the editor built into the service, one process on port 8000. |
| Session log | Added by the owner on 28 November 2026. While logging is on, the editor records timestamped human actions: clicks on interactive nodes, register values set, parameter changes, and step, play, pause and reset, each with the role that acted (a label the participant types) and the step it applied to. The log travels in the recording beside the trace, with its own SHA-256; it never changes the trace. The editor shows plainly whenever actions are being logged. Consent is recorded in the tool (owner's request, 28 November 2026): each role sees the wording in `docs/ethics/session-logging.md`, its grant or withdrawal is saved with the wording's fingerprint, and a recording whose consent does not cover its log is refused. The ethics note's `[CONFIRM]` items must be settled before any workshop. |
| Local library | Added by the owner on 28 November 2026 ("local for now"). Projects and recordings can be saved in the browser's own storage on this device, listed, reopened and deleted, alongside files and share links. Nothing is stored on the server. |

### Out of scope, and why

- **Server-side storage, accounts and sign-in:** open decisions in `docs/PLAN.md`. Fragment links do
  not need them.
- **Components** (collapsible sub-diagrams): they need schema support from phase 4.
- **Running the engine in the browser with Pyodide:** a feasibility spike, scheduled after this phase.

### API additions

| Method and path | Request | Response |
| --- | --- | --- |
| `POST /api/run` | as before | adds `trace_jsonl`, the trace's exact bytes as text |
| `POST /api/record` | `{"project", "seed", "params", "inputs", "steps", "title"}` | a recording (format below) |
| `POST /api/verify` | `{"recording"}` | `{"ok", "trace_hash", "stored_trace_hash", "recomputed_hash", "first_difference": null or {"line", "expected", "actual"}, "session_ok", "consent_ok", "consent_problems", "shareable"}` |
| `POST /api/sweep` | `{"diagram", "steps", "seed", "runs", "grid": {"<param>": [values]}, "params"}` | `{"runs": [{"index", "seed", "params", "steps_run", "trace_hash", "violations", "series": {"<pool or register>": [value per step, from step -1]}}]}`; at most 500 runs and 200,000 steps in total |
| `POST /api/convert?to=mp4` or `gif` | the WebM bytes, `Content-Type: video/webm` | the converted video; 503 when ffmpeg is missing; at most 50 MB |
| `WS /api/live` | messages below | messages below |

WebSocket messages, all JSON. Client to server: `{"op": "start", "diagram", "seed", "params"}`,
`{"op": "step", "inputs": [...]}`, `{"op": "play", "steps", "interval_ms"}`, `{"op": "pause"}`.
Server to client: `{"type": "started", "header", "state", "events"}`, `{"type": "step", "state",
"events"}`, `{"type": "paused"}`, `{"type": "ended"}`, `{"type": "error", "errors": [{"loc", "msg"}]}`.
A `play` stops at its step count, at the end of the run, or on `pause`; inputs for played steps are not
accepted.

### Recording format

```json
{
  "format": "mekhane-recording",
  "version": 1,
  "title": "Renewable commons, catch 3",
  "project": {"format": "mekhane-project", "version": 1, "diagram": {}, "layout": {}},
  "run": {"seed": 0, "params": {"catch": 3}, "inputs": {"4": [{"action": "click", "node": "site"}]}, "steps": 20},
  "trace": "<the JSON Lines trace, header first>",
  "trace_hash": "<SHA-256 of the trace bytes>",
  "session": [{"at": "2026-11-28T14:03:12.481Z", "role": "Hub A", "step": 4, "action": "click", "node": "site"}],
  "session_hash": "<SHA-256 of the session log as canonical JSON Lines, or null when there is none>"
}
```

Session entries: `at` (ISO 8601 time from the browser), `role`, `step` (the step the action applied to),
`action` (`click`, `set`, `param`, `step`, `play`, `pause` or `reset`) and, as the action needs, `node`,
`register`, `param` and `value`. `/api/record` takes the log as `session` and computes `session_hash`;
`/api/verify` checks it.

With a session log, a recording also carries `workshop` (title, organiser, contact, approval reference,
withdrawal deadline, retention date), `consent` (grant and withdraw events, each with the fingerprint of
the wording shown) and `consent_hash`. `GET /api/consent` serves the current wording and its
fingerprint. The rules, and what `verify` reports (`consent_ok`, `consent_problems`, `shareable`), are in
`docs/ethics/session-logging.md`, part 3.

`mekhane record` and `mekhane verify` do the same from the command line.

`run.steps` is the number of steps asked for; a run that ends early has fewer, and its trace shows how
many. A share link whose session log was left out (not every role agreed to sharing) says so with
`&log=omitted` after the fragment's recording, since the recording format has no field for it. The
editor strips the session block from a link if any role named in the consent records lacks `share`,
which is stricter than the service's `shareable` (roles with logged actions only). A session log covers
everything logged since logging was switched on, including runs before the recorded one.

### Work breakdown

| Id | Work | Done when |
| --- | --- | --- |
| P3-A | Core: `mekhane.recording` (make and verify), `NativeRunner.sweep`, CLI `record` and `verify` | A recording made by the CLI verifies; a tampered one reports the first differing line |
| P3-B | Service: the API additions above | Tests for each endpoint, including the WebSocket and the size caps |
| P3-C | Editor: record, share link, replay mode, video, runs and sweeps, compare, live stream | `npm run build` passes; the flows work against the service |
| P3-D | Container image and compose file | The image builds and serves the editor and API on port 8000 |
| P3-E | Acceptance test, `e2e/phase3.mjs` | Builds the commons run, records it, opens the share link with every `/api` request blocked, replays to the end, and exports a WebM over 1 KB |

### Status of phase 3

Done on 28 November 2026. `e2e/phase3.mjs` passes against the editor served by the service, which is
PLAN's acceptance test:

1. It builds the commons model in the browser from the palette (nodes, values and connections set by
   hand, with the parameter catch at 3).
2. It runs that model live over the WebSocket, with logging under the internal purpose and consent.
3. It records the run and shares it by link.
4. It opens the link with every `/api` request blocked and replays it to the end: fish 0, an end event,
   and no request made.
5. It exports the replay as WebM (VP9, 1280 by 720).

A second variant loads the commons example with consent to sharing and checks that the session log
travels in the link. The script also checks that the browser library reopens a project after a reload.
`e2e/smoke.mjs` still passes. CI builds and runs the container image and converts a WebM to MP4 inside
it.

Session logging is set up for internal use; the research tier stays off until the ethics process is
bolted on (`docs/ethics/session-logging.md`).

## 10. Phase 4: libraries, in iterations

Planned on 28 November 2026. Phase 4 is built in five iterations, ordered by what the phase 5 scenarios
need (section 11). Scenario 1 follows individual components from building A into building B, so
per-item records come first.

Every iteration is a vertical slice, done in this order:

1. **Semantics:** new sections in `docs/semantics.md`, with open questions raised as `Q<n>`.
2. **Schema:** a version bump and a `docs/schema-changelog.md` line, when the schema changes.
3. **Cases:** conformance cases written from the text by an author who does not read or run the
   engine.
4. **Engine:** the change in the core, with the native runner and the radCAD and cadCAD backends still
   matching event for event.
5. **Editor:** the editor support the iteration needs.
6. **Sign-off:** the owner signs off the iteration's semantics, and only then does the next iteration's
   code start.

Effort figures are rough estimates from the scope, not a quote [CONFIRM].

| Iteration | What it adds | Acceptance | Effort |
| --- | --- | --- | --- |
| **4.1 Per-item records** (schema 0.2) | Resource types declared with typed attributes, for example a beam with `guid`, `ifc_type`, `grade` (A to D), `mass_g`, `carbon_g`, `token_id`, `building`, `topology_ref`. Pools of such types hold individual items, not counts. Flows move items in a stated order. A connection may filter on attributes. Flow events name the items moved. A counted mode runs a diagram without filters as amounts. Semantics: `docs/semantics.md` section 16, decisions D9 to D20 signed off on 28 November 2026 (the alternative chosen for D11, D13 and D18), and Q21 to Q28 on 29 November 2026. | Conformance cases for moving, filtering and ordering items; identity is conserved (no item duplicated, every item lost or destroyed is named); counted mode gives the same amounts for diagrams without filters, and refuses diagrams with them; all three backends match | 1 to 1.5 person-weeks |
| **4.2 Units and conservation** | Units on resource types and attributes (count, g, m³ as mm³, gCO2e), integers in the smallest unit. Sums over a pool's items, such as total mass. A converter can declare that a quantity is conserved and raise a violation when it is not. A payment whose amount is read from the items that moved, such as paying each item's price or face value, so that money can follow an item. | Mass-balance cases; a converter that loses mass raises a violation | 0.5 |
| **4.3 Components** | A component type is a sub-diagram with in and out ports, instantiated many times with namespaced ids (`a.storage`, `b.storage`), flattened before running so `step()` does not change. Nodes and items may carry a reference to a Topologic cell, face or vertex. In the editor, a component collapses to one node and opens into its sub-diagram. | A two-building diagram built from one component type gives the same trace as the same diagram written out by hand | 1 |
| **4.4 Libraries** | Component sets, each with an example and cases: **AEC life cycle** (in use, released, recovered, graded, listed, then reinstalled, downcycled or landfilled); **TRACE platform** (passport statuses, the off-chain order machine with its 72 h response and 48 h dispute windows, quality grading, inspector score; from `docs/research/20261128_trace_public_survey.md`); **token** (a fungible CircularBuildToken with mint, rewards, staking, slashing, vesting, treasury and fee splitting; items as non-fungible tokens); **commons and governance** (Ostrom's principles as switchable components; proposal, voting period, quorum, and the parameter change it makes). | Each component's rules have cases; each library has a failure-mode run with one principle or rule switched off | 1 to 1.5 |
| **4.5 Reference scenarios** | PLAN's three: a reuse hub, a design commons, a building as a material bank, saved as projects. | All three run from saved diagrams in the editor and on all three backends (PLAN's phase 4 acceptance) | 0.5 |

### Iteration 4.1: status

Built on 28 November 2026, in the order above.

| Step | State |
| --- | --- |
| Semantics | Done: `docs/semantics.md` section 16. Decisions D9 to D20 signed off; the detail written for the three alternatives the owner chose is in Q21 to Q27, and Q28 records the order in which a node goes through its connections. |
| Schema | Done: version 0.2, with its line in `docs/schema-changelog.md`. A 0.1 diagram is still valid and keeps its hash. |
| Cases | Done: 86 cases (`item-01` to `item-29`, `item-cons-01`, 56 invalid diagrams), written from the text by an author who did not read or run the engine. All 86 passed the first time they were run against the engine. |
| Engine | Done: engine 0.2.0. The native runner, the block compiler, radCAD and cadCAD give the same events on every item case and on both item examples. Fingerprints written by engine 0.1.0 pin every 0.1 run (`tests/data/engine-0.1.0-fingerprints.json`), and `verify` accepts a recording whose header differs only in the engine version (D19). Property tests check identity conservation, and that a counted run gives the same amounts. |
| Editor | Done: item types and attributes in the diagram settings; a pool's initial items as a count or a list; filter, order and set on connections and trader legs; the items a pool or delay holds at the step on show, with their attributes; item ids in the event list. `e2e/items.mjs` passes, and so do `e2e/smoke.mjs` and `e2e/phase3.mjs`. |
| Sign-off | Done: the owner signed off Q21 to Q28 as written on 29 November 2026. |

Measured on the build machine, native runner, 100 steps: 500 items take 0.05 s and give a 0.5 MB trace;
5,000 items take 0.35 s and give a 4.9 MB trace, against 0.03 MB counted. Nearly all of that is decision
D18, which lists every item's position in every state event: about one id per item per step. With
22-character IFC GlobalIds and a year of daily steps, 5,000 items come to roughly 45 MB (an estimate
from those figures, not a measurement). Such recordings travel as files, not share links; a way to list
positions less often is noted in semantics 16.17.

The D18 study (`docs/studies/d18-item-positions.md`, 29 November 2026) measured the options. Listing
only the initial positions, as first drafted, loses the order of items whenever a gate fills one pool
through several connections, so the owner's choice avoided a real defect. The cost of D18 is in share
links: with IFC ids, a year of daily steps stops fitting in a link at about 1,250 items. Recommended,
for the owner's decision: keep D18, and let recordings and links carry only what arrived where,
expanded losslessly on load (0.41 to 0.56 million characters at 5,000 items, within the limit).

Not covered yet: the editor shows at most 200 items of a pool at once and has no search, and no model
of real size has been loaded in the browser.

Questions to settle as each iteration's semantics are written, not before:

- the order in which items leave a pool (by id, or first in first out);
- how a converter or grading step changes an item's attributes while keeping its identity;
- string and enumerated attributes in the integer-only expression language;
- the integer units of mass, volume and carbon;
- integer pricing for a bonding curve.

## 11. Phase 5: the owner's two scenarios

Set by the owner on 28 November 2026. Both join IFC, Topologic, CryptoTwin and TRACE through mekhane. The
surveys in `docs/research/` hold what each system offers today.

### Scenario 1: building A to building B

Building A is disassembled; its components become tokens, pass through TRACE, and are built into
building B.

```
IFC model A -> CryptoTwin: Topologic graph, one token per component
            -> disassembly (AEC life cycle; order from adjacency)
            -> TRACE: passport, listing, order, quality grade, completion, token rewards
            -> matching against building B's IFC model -> assembly of B
```

| Id | Work | Notes |
| --- | --- | --- |
| 5.1 | **CryptoTwin source:** a separate package with its own environment (TopologicPy, IfcOpenShell, Kuzu). It reads an IFC file or a CryptoTwin graph and gives one item per element, with its type, GUID, storey, position, neighbours and token id, plus a GLB per element for the 3D view. | CryptoTwin's graph carries no material, mass or carbon. These come from an assumptions table per IFC type [CONFIRM the source, for example the ICE database]. CryptoTwin is AGPL-3.0, so a package that imports its code is AGPL-bound. |
| 5.2 | **Disassembly order** from undirected adjacency | Open decision in PLAN. A proposal for sign-off: top down by storey and elevation, then by type (windows and doors, walls, slabs, beams, columns) [CONFIRM]. |
| 5.3 | **TRACE model, source and sink:** passports from items; a source that starts a run from a TRACE snapshot (the REST shapes in the survey); a sink that emits TRACE-shaped events such as `PassportStatusChanged` | The time step must suit TRACE's 72 h and 48 h windows, for example one step per hour or per day [CONFIRM]. |
| 5.4 | **Matching into B:** B's IFC elements become demand slots; recovered items fill them under a rule; unmatched slots take new material, counted for carbon | The rule, for example same IFC type, dimensions within a tolerance and grade at least B [CONFIRM]. |
| 5.5 | **Run and view:** a 3D panel in the editor (Three.js through `@react-three/fiber`, as in SpaceTope) that colours each element by its state at the replayed step, A and B side by side, beside the TRACE and token charts; a CryptoTwin-shaped sink (`ConstructionStatusUpdated`, `ComponentVerified`) | Needs 4.1, 4.3 and the AEC, TRACE and token libraries of 4.4. |

Acceptance: from two IFC files, a recorded run accounts for every component of A as reinstalled in B,
downcycled or landfilled. TRACE passport events and token rewards match the run. `mekhane verify`
passes, and the replay shows A coming apart and B going up.

Data: two openly licensed IFC models, chosen on 28 November 2026 and described in
`examples/ifc/README.md`. Building A, the donor, is Esplan's "Maleva 18" apartment block (IFC2X3,
CC BY 4.0), which carries a weight and volume for most components. Building B, the receiver, is RWTH
Aachen's DigitalHub (IFC4, MIT). `examples/ifc/fetch.sh` downloads both and checks their SHA-256. The
Duplex that CryptoTwin ships is CC BY 4.0 as republished by buildingSMART and is the fallback receiver.

### Scenario 2: a neighbourhood's circular economy

Several buildings form a small circular economy through IFC, Topologic, CryptoTwin and TRACE. It tests
TRACE's token economy and its governance, and shows the buildings' assembly and disassembly together
with the token economy.

| Id | Work | Notes |
| --- | --- | --- |
| 5.6 | **Neighbourhood builder:** buildings as components (4.3), each with its own construction and demolition timeline, connected through one or more reuse hubs and the TRACE marketplace; SpaceTope options can supply new buildings' demand, as PLAN describes | Which and how many buildings [CONFIRM] |
| 5.7 | **Token and governance economy:** CircularBuildToken supply, rewards (TRACE's proposed values: 10 per passport, 5 per quality report, 2 per completed transaction, 50 per hub referral), staking for quality and slashing on disputes, treasury; governance proposals (100 tokens to propose, 7-day voting, 10 % quorum) that change reward rates or stake sizes through registers | These values are proposals that TRACE exports but does not use yet. Actors start as scripted or random; Mesa or LLM agents as policy nodes are a later choice [CONFIRM]. |
| 5.8 | **Neighbourhood view and sweeps:** a map of the buildings, each coloured by assembly and disassembly progress, beside dashboards of token balances, stakes, treasury and proposals; radCAD sweeps over governance parameters | Builds on the 3D panel of 5.5 |

Acceptance: a saved neighbourhood scenario runs over its timeline. A radCAD sweep over at least one
governance parameter shows its effect on the reuse rate and on how tokens are distributed. The replay
shows assembly, disassembly and the token economy together.

### Order

Phase 4's iterations 4.1 to 4.4 come first. Within phase 5: 5.1 and 5.3 can start alongside 4.4, since they
only read outside systems. Then 5.2, 5.4 and 5.5, which complete scenario 1, then 5.6 to 5.8 for
scenario 2. The AFlow connection comes after scenario 1, as the owner noted.
