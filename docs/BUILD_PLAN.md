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
   schedule. Since 29 November 2026 the component libraries and the hooks are developed in a private
   repository.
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

Updated 21 December 2026. The table below is the milestone of section 2, done on 28 November 2026.
Phase 3 is in section 9 and phase 4 in section 10.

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
  9 s on 4 cores.
- Since 13 December 2026 CI also compares the three backends with each other directly: each writes a
  fingerprint of every example and runnable conformance diagram in its own environment, and the
  fingerprints must agree (`tools/backend_fingerprints.py`). All 103 agree.

### Phase 5 groundwork

`mekhane.hooks` defines the `Source` and `Sink` protocols and their entry-point groups. The surveys of
TRACE-public and CryptoTwin1, and the phase 5 plan, moved to a private repository on 29 November 2026.

### Done since

- Phase 3, editor first (section 9): done on 28 November 2026.
- The sign-off of D1 to D20 and Q1 to Q28 (28 and 29 November 2026) and of Q29 to Q59 (13 December
  2026).
- Iteration 4.1, items (section 10): done and signed off.
- The influence study for 4.6 and 4.7 (section 10): done on 13 December 2026.
- Recording format 2, which carries item positions compactly (section 9), the editor's search and
  pages over a pool's items, and the direct comparison of the backends in CI: 13 December 2026.

### Next, in order

The owner's order of 13 December 2026:

1. **Iteration 4.2, units and conservation:** its semantics and questions first, for sign-off.
2. **Iteration 4.3, components,** with the naming of Q59.
3. **Iteration 4.6, parties, cause and influence,** then the **chain profiles** for EVM, Solana and Sui.
4. **Iteration 4.7, policy nodes.**
5. **Iteration 4.5, the reference scenarios.**

In the private repository, alongside or after: the 4.4 libraries, then phase 5.

Waiting on people, not on code:

- Phase 0's reader test: two people who did not write the semantics predict five cases from the text
  alone. Never run [CONFIRM who].
- The four chain facts behind the influence study's drawings, before any profile is written
  (`docs/studies/influence-graph.md`) [CONFIRM].
- How much calibration data the TRACE pilots hold (`docs/PLAN.md`, the first risk) [CONFIRM].

Known gaps in what is built:

- In replay mode nodes cannot be selected, so the items a pool holds can be inspected only while
  editing, not in a replayed recording.
- No model of real size, such as a building's IFC export, has been loaded in the browser.

### Where to pick up

Work paused on 21 December 2026 with nothing in progress and every check passing.

- **Branches.** Two pull requests are open and stacked. Pull request 1 (`editor-clarity`, the clearer
  canvas and results panel) goes first. Pull request 2 (`token-governance-plan`) sits on top of it.
  Pull request 2 holds the plans for 4.6 and 4.7, the sign-off of Q29 to Q59, the influence study,
  recording format 2, the editor's item search and pages, and the backend comparison in CI. Merge 1,
  then rebase 2 onto `main` and merge it. Start new work from `main` after both are in.
- **The next task** is iteration 4.2. Write its semantics as a new section 17 of `docs/semantics.md`,
  "Units and conservation (schema 0.3)", and raise its questions from Q60 onwards in section 15. The
  scope is the 4.2 row of section 10: units on types and attributes, sums over a pool's items, declared
  conservation on converters, and payments read from the items that moved. List the conformance ids
  the section needs. Write no code, schema change or case until the owner signs the questions off.
  Then build in the usual order: schema 0.3 with a line in `docs/schema-changelog.md`, hand-derived
  cases, the engine, the editor, and the status rows.
- **The checks** to run before any push are listed under "Tooling" in `CLAUDE.md`. The e2e scripts in
  `e2e/` need Playwright, which `e2e/README.md` describes.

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
  "version": 2,
  "title": "Renewable commons, catch 3",
  "project": {"format": "mekhane-project", "version": 1, "diagram": {}, "layout": {}},
  "run": {"seed": 0, "params": {"catch": 3}, "inputs": {"4": [{"action": "click", "node": "site"}]}, "steps": 20},
  "trace": "<the JSON Lines trace, header first; in compact form from version 2>",
  "trace_hash": "<SHA-256 of the full trace bytes>",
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

Version 2 (13 December 2026, the owner's choice of option B of the D18 study): `trace` holds the trace
in compact form. Every `state` event after the initial one lists what arrived where in that step
(`arrived`, `entered`) instead of every item's position (`held`, `queued`); what left follows from the
flows. The full trace, which `trace_hash` covers and which is what D18 defines, is rebuilt exactly on
load by `mekhane.trace.compact.expand_trace` and by the editor's `expandTrace`, and `verify` checks the
hash of the rebuilt trace. A run without items has the same trace in both forms. Version 1 recordings
are still read and verified. Share links carry the compact form, so a year of daily steps with 5,000
items fits in a link where it did not (`docs/studies/d18-item-positions.md`); a run in which every item
moves every step still does not.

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

Planned on 28 November 2026. Phase 4 was planned as five iterations, ordered by what the phase 5 scenarios
need (section 11); 4.6 and 4.7 were added on 13 December 2026 at the owner's request. Those follow individual components from one building to another, so per-item records
come first. Iteration 4.4 and phase 5 are developed in a private repository from 29 November 2026.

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
| **4.3 Components** | A component type is a sub-diagram with in and out ports, instantiated many times with namespaced ids (`a.storage`, `b.storage`), flattened before running so `step()` does not change. Ids are joined with a dot, and a dotted name in an expression is resolved from the left (Q59, settled on 13 December 2026). Nodes and items may carry a reference to a Topologic cell, face or vertex. In the editor, a component collapses to one node and opens into its sub-diagram. | A two-building diagram built from one component type gives the same trace as the same diagram written out by hand | 1 |
| **4.4 Libraries** | Developed in a private repository from 29 November 2026 (the owner's decision): the AEC, TRACE, token, and commons and governance component sets, built on the public engine. | In the private repository | |
| **4.5 Reference scenarios** | PLAN's three: a reuse hub, a design commons, a building as a material bank, saved as projects. Built from the public node kinds; any that needs the 4.4 libraries moves to the private repository with them [CONFIRM with the owner]. | All three run from saved diagrams in the editor and on all three backends (PLAN's phase 4 acceptance) | 0.5 |
| **4.6 Parties, cause and influence** | Added on 13 December 2026 (the owner's request), built after 4.3 because a contract is a component. The engine features needed to answer where value and governance flow through a token and a set of contracts: parties that own pools; a cause on every flow event; registers that a mechanism inside the run can set, so that a vote can change a rule; an influence graph read from the diagram; a party-to-party flow matrix read from a trace. Plan below; questions Q29 to Q41 in `docs/semantics.md` section 15. The owner signed off Q29 to Q36 and Q39 to Q41 on 13 December 2026; Q37 and Q38 wait, as do Q42 to Q45 on chain profiles. | Below, provisional until the semantics are written | 1.5 to 2 person-weeks [CONFIRM] |
| **4.7 Policy nodes** | Added on 13 December 2026 (the owner's request). Actors who react: a policy observes part of the state and returns inputs, outside `step()`. Standard behaviours, including noisy, slow and mistaken ones; a protocol for outside agents; every action recorded so that any run replays; comparison of scenarios over several outcomes. Plan below; draft questions Q46 to Q57 in `docs/semantics.md` section 15, none signed off. | Below, provisional until the semantics are written | 2 to 3 person-weeks [CONFIRM] |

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
from those figures, not a measurement). That is the size of the trace; recordings carry it in compact
form, below.

The D18 study (`docs/studies/d18-item-positions.md`, 29 November 2026) measured the options. Listing
only the initial positions, as first drafted, loses the order of items whenever a gate fills one pool
through several connections, so the owner's choice avoided a real defect. The cost of D18 is in share
links: with IFC ids, a year of daily steps stops fitting in a link at about 1,250 items. The owner chose
the study's option B on 13 December 2026: D18 stands, and recordings and links carry only what arrived
where, expanded losslessly on load (0.41 to 0.56 million characters at 5,000 items, within the limit).
Built the same day as recording format 2 (section 9). `e2e/items.mjs` opens a version 2 recording of
450 beams from a link with the service blocked and checks the hash of the rebuilt trace.

Since 13 December 2026 the editor pages a pool's items 200 at a time, both those a pool starts with
and those it holds at a step, with a search over ids and attribute values. Not covered yet: no model
of real size has been loaded in the browser, and a replayed recording's items cannot be inspected
(section 8).

Questions to settle as each iteration's semantics are written, not before:

- the order in which items leave a pool (by id, or first in first out);
- how a converter or grading step changes an item's attributes while keeping its identity;
- string and enumerated attributes in the integer-only expression language;
- the integer units of mass, volume and carbon.

### Iteration 4.6: parties, cause and influence (plan)

Added on 13 December 2026 at the owner's request. Part of what mekhane is for is token engineering in
AEC, and that needs an answer to one question: where do value and governance flow through a token and
a set of smart contracts?

The engine already holds both halves as graphs. Value is the resource graph, and every movement is a
`flow` event. Governance is the graph of state connections: an activator whose condition reads a
holding is a permission, a trigger or an input is a call, and a rate that reads a register is a rule
that whoever sets the register controls. What the engine lacks is the vocabulary to report either "by
party" or "through this contract", and a way for a rule to change during a run.

What the iteration adds, all of it in the public engine:

| Part | What | Depends on |
| --- | --- | --- |
| Parties | A declared list of parties, and an owner on the nodes that hold or move resources | Q29 to Q31, Q33 |
| Contracts | A contract is a component instance; no new concept | 4.3; Q32 |
| Cause | Each `flow` event says which node fired and why it was active; an input may say who made it | Q34, Q35 |
| Governed registers | A register that holds its value and is set by a trigger from inside the run, for parameter changes and for snapshots of a balance | Q36, Q37 |
| Influence graph | From the diagram alone: which holdings, registers, parameters and inputs can affect a given flow | Q38, Q41 |
| Flow matrix | From a trace: what moved from each party to each party, per resource type, with minted and burned amounts | Q39 to Q41; 4.2 for valuation |

**Chain profiles (the owner's decision, 13 December 2026).** Contracts are modelled with particular
chains in mind, first EVM, Solana and Sui, and the profiles are public: they live in this repository
under the engine's licence, not in the private one. A profile is component types, drawing conventions
and checks (Q42); it does not change `step()`. The chains differ mainly in where a balance lives (a
table inside the token contract, a token account per holder, an object the holder owns) and in how a
permission is expressed (the caller's role, a named authority, a capability object that can itself be
transferred). Profiles need components, so they follow 4.3; the study draws one mechanism three ways,
once per chain, as a first test. The line with the private repository: how a chain works is public;
the token economics of the owner's platforms and scenarios stay private. Where the profiles live in
the tree, and the licences of the chain documentation they are written from, are to settle
[CONFIRM].

Out of scope: policy nodes and agents (iteration 4.7); keys, signing and
anything on chain; gas and transaction ordering; the token and governance components themselves, which
are iteration 4.4 in the private repository.

Order of work:

1. **Study, pulled forward.** `docs/studies/influence-graph.md` (done on 13 December 2026): the influence graph
   as defined in Q38, worked by hand on public example diagrams and then computed by a script. It
   needs no schema change and no change to `step()`, so it can run before 4.2 and 4.3. Its purpose is
   to find out whether reading governance as activators, triggers and registers is expressive enough,
   before any semantics are fixed. It draws one mechanism three ways, once for each of EVM, Solana
   and Sui (Q42), and includes one agent-driven case: a holder who watches a register and acts on
   it, written as a policy by hand (Q46 to Q55), to see how actors enter the cause of events and the
   graph. Findings on private diagrams stay in the private repository.
2. **Sign-off:** done on 13 December 2026, Q37 and Q38 as revised by the study.
3. The usual slice: semantics (a new section, after those of 4.2 and 4.3), the next schema version with its
   changelog line, cases written from the text, engine on all three backends, editor, sign-off.

Draft acceptance, to be fixed with the semantics:

- A diagram with two parties and a fee: the flow matrix of its recording matches a table worked out by
  hand, and minted, burned and held amounts reconcile with conservation (semantics 8.6).
- A diagram in which a vote changes a rate: the trace shows the register set in the step after the vote
  passes, the rate changed from the step after that, and each later flow carrying its cause.
- The influence graph of that diagram names the voting token's pools as able to affect the governed
  flow, and names no pool that cannot.
- A diagram without parties behaves and hashes as it did before (D19).
- The native runner, radCAD and cadCAD give the same events, causes included.

Risks:

- The influence graph is an over-approximation: it reports what could affect a flow, not what does.
  Read as a finding about a real contract set it would mislead; every output should say so.
- Governed registers come close to policy nodes. The line proposed in Q36 is that the new value is an
  ordinary expression over state, never a callable.
- A model of a contract is not the contract. Nothing here checks Solidity; conformance replay against
  deployed contracts is phase 5.

### Iteration 4.7: policy nodes (plan)

Added on 13 December 2026 at the owner's request. The purpose is research: to run a token economy with
actors who respond to it, compare scenarios, and choose a design knowing which compromises it makes.

The owner's decision on fidelity (13 December 2026): mekhane models the mechanism and the behaviour of
actors. It does not model execution: the ordering of transactions, atomic sequences of calls, fee
markets and exact contract arithmetic are out of scope, and no per-chain execution backend is planned.
The conformance replay of phase 5 is unaffected.

No third engine is needed. radCAD and cadCAD call `step()` and add sweeps; behaviour is decided in
`step()` and, from this iteration, in policies that run beside it.

What the iteration adds:

| Part | What | Questions |
| --- | --- | --- |
| Policy node | An actor declared in the diagram: its party, what it observes, what it may act on, and a named behaviour with parameters | Q46 to Q48 |
| Memory | Kept in the state, so a run can be saved and resumed | Q49 |
| Reproducibility | Seeded draws for policies; every action written to the trace, so that a run with a language model or a person in it still replays | Q50 |
| Order | Actors act at once on the same state; collisions are reported, not resolved silently | Q51, Q52 |
| Imperfect actors | Standard behaviours and wrappers for noise, inertia, lag and herding, with probabilities that a sweep can vary | Q53 |
| Outside agents | A `Policy` protocol and entry-point group; Mesa, language-model and human wrappers as separate packages | Q54 |
| Influence | Actors in the cause of events and in the influence graph | Q55 |
| Populations | One policy node per actor, through components | Q56; 4.3 |
| Trade-offs | Declared outcomes, their spread across seeds, and the settings no other setting beats | Q57 |

Unpredictable and non-logical actions are in scope in three forms: random departures from a rule
(Q53), actors with partial or stale information (Q48), and agents whose behaviour is not written as a
rule at all, such as a language model or a person in a workshop (Q50, Q54). The first two stay
reproducible from the seed. The third is recorded, and replays from the recording.

Depends on: the `input` event and the party on inputs (Q35), so the parties and cause parts of 4.6
come first; populations need 4.3. Held registers (Q36) are not required but most governance cases use
both.

Order of work:

1. **The study** of 4.6 carries one agent-driven case (below), so that policies, cause and the
   influence graph are designed together.
2. **Sign-off of Q46 to Q57**, revised by what the study finds.
3. The usual slice: semantics, schema, cases written from the text, engine on all three backends,
   editor (a policy node on the canvas, its actions in the event list, a person taking an actor's
   place), sign-off.
4. Outside wrappers (Mesa, language model) only after the standard behaviours are signed off, each as
   its own package.

Draft acceptance, to be fixed with the semantics:

- A diagram with two `threshold` actors and one `noise` wrapper: the trace matches a table worked out
  by hand from the seed's draws.
- The same diagram and seed give the same trace on the native runner, radCAD and cadCAD.
- A run driven by a policy that is not reproducible verifies from its recording with no policy
  installed.
- A saved state resumes to the same trace as an unbroken run.
- A sweep over one governance parameter and one behaviour probability reports the declared outcomes
  and the settings that are not beaten, matching a small case worked out by hand.

Risks:

- Invented behaviour reads as prediction. This is the first risk of `docs/PLAN.md`, and agents make it
  worse. Every report lists the behaviours and their parameters as assumptions, and a result is a
  comparison between designs under stated behaviour, not a forecast.
- Hypothesis tests for conservation must hold with arbitrary policies, since a policy can only supply
  inputs.
- A language-model policy sends model content to an outside service. Workshop use with people as
  actors falls under `docs/ethics/session-logging.md`.
- Many actors mean many nodes; unmeasured.

### Iterations 4.6 and 4.7: status

| Step | State |
| --- | --- |
| Study | Done on 13 December 2026: `docs/studies/influence-graph.md`, with its diagrams, hand-worked tables and code in `studies/influence` and its tests in `tests/test_influence_study.py`. One mechanism drawn for EVM, Solana and Sui, and one case driven by actors. Every hand-worked table matched the engine. |
| What it found | The approach holds. Q38 as drafted misses influence through competition for a balance and overstates who can act; a revised graph missed none of 112 observed influences. It recommends the alternative timing for Q37, a refinement of Q57 and a new question, Q58. The chain facts behind the drawings are still to check [CONFIRM]. |
| Sign-off | Done on 13 December 2026: Q29 to Q58, with Q37, Q38 and Q57 as revised by the study. Q39 was amended so that a converter that passes one type through counts as a transfer (finding 9), and Q59 settles the ids of 4.3. |
| Semantics, schema, cases, engine, editor | Not started. Built after 4.2 and 4.3, in the order of section 8. |

## 11. Phase 5: in a private repository

Phase 5, the owner's scenarios, is developed in a private repository from 29 November 2026, together
with the component libraries of iteration 4.4 (the owner's decision). This repository builds the engine
features they rely on: items with attributes and identity (4.1), units and conservation (4.2),
components and topology references (4.3), parties, cause and influence (4.6), policy nodes (4.7), the `Source` and `Sink` protocols in `mekhane.hooks`,
recordings, and the editor.
