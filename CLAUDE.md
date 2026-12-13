# CLAUDE.md

Standing instructions for Claude Code sessions in this repository.

## What this is

`mekhane`, from the Greek μηχανή (engine), is a Machinations-style simulation engine in pure Python for architecture, engineering and construction. It simulates common-pool resources and token economies, and will connect to TRACE and to Topologic tokenised digital twins. Owner: Adventurous Systems Ltd.

Read these before doing anything:

- `docs/PLAN.md`: architecture, phases and acceptance tests.
- `docs/semantics.md`: the normative behaviour of the engine.

## Current scope

Phases 0 and 1 of `docs/PLAN.md`: schema, `step()`, native runner, trace, command line, conformance suite.

Plus phase 3a of `docs/BUILD_PLAN.md`, added at the owner's request on 28 November 2026: the thin stateless service in `service/` (its own package, `mekhane-service`, since 29 November 2026) and the editor in `web/`, limited to the lists in `docs/BUILD_PLAN.md` sections 4 G and 4 H.

Plus phase 2 of `docs/PLAN.md`, added at the owner's request on 28 November 2026: the radCAD and cadCAD adapters in `adapters/`, each a separate package with its own environment. They run diagrams through `mekhane.runners.blocks`; the core never imports radCAD or cadCAD.

Plus phase 3 of `docs/PLAN.md`, editor first, as set out in `docs/BUILD_PLAN.md` section 9 (owner's request, 28 November 2026): recordings, share links in the URL fragment, replay without the server, video export, runs and sweeps, run comparison, the WebSocket stream and a container image.

Phase 3 includes workshop session logs, with consent recorded in the tool as set out in `docs/ethics/session-logging.md`, and a library of projects and recordings kept in the browser (owner's decisions, 28 November 2026). Storage is local for now. Session logging is for internal use; the research tier stays switched off until the owner bolts on the ethics process (that document, "Switching on research use"). Consent wording is versioned data in `src/mekhane/ethics/`: never edit a version that has been used; add a new one.

Phase 4 is planned in `docs/BUILD_PLAN.md` section 10; build it iteration by iteration, each starting with its semantics and the owner's sign-off. Iteration 4.4 (the component libraries) and phase 5 (the owner's scenarios, with the TRACE and Topologic hooks) are developed in a private repository (owner's decision, 29 November 2026); this repository builds the engine features they rely on. Their material moved to that repository on 29 November 2026: add no private material to this public repository.

Iteration 4.1, items and schema 0.2, is built and signed off (decisions D9 to D20, 28 November 2026; Q21 to Q28, 29 November 2026): its semantics are `docs/semantics.md` section 16. Recordings carry item positions in the `changes` form of the D18 study (recording format version 2, owner's decision of 13 December 2026); the trace and its hash are unchanged.

Order of the remaining iterations (owner's decision, 13 December 2026): 4.2 units and conservation, then 4.3 components, then 4.6, the chain profiles and 4.7, then 4.5. Each still starts with its semantics and the owner's sign-off.

Iteration 4.6, parties, cause and influence, was added to `docs/BUILD_PLAN.md` section 10 at the owner's request on 13 December 2026. Its study is done (`docs/studies/influence-graph.md`) and its questions are signed off; it is built after 4.2 and 4.3. Chain profiles for EVM, Solana and Sui belong in this public repository (owner's decision, 13 December 2026): they are component types, conventions and checks, never chain-specific behaviour in `step()`, and they are written from the chains' public documentation without copying contract code.

Iteration 4.7, policy nodes, was added to `docs/BUILD_PLAN.md` section 10 at the owner's request on 13 December 2026: actors that observe state and return inputs, run outside `step()`. Its questions, Q46 to Q57, are signed off; it is built after 4.6. The owner's decision on fidelity, same day: mekhane models mechanism and behaviour, not execution (transaction ordering, atomic call sequences, fee markets).

Do not start any of these before their iteration: components (4.3); parties, cause, held registers and `mekhane.analysis` (4.6); chain profiles (after 4.6); policy nodes and the `Policy` protocol with its `mekhane.policies` entry-point group (4.7, Q54); any other hook beyond the `Source` and `Sink` protocols in `mekhane.hooks`. Not scheduled at all: server-side storage, accounts or sign-in; an AFlow node pack. If a task seems to need one, stop and say so.

## Source of truth

- `docs/semantics.md` is normative. If code and the document disagree, the code is wrong.
- If the document is ambiguous or looks wrong, do not guess. Add an entry under "Open questions" in `docs/semantics.md`, implement the most conservative behaviour, mark the code with `# SEMANTICS-OPEN: Q<n>`, and list it in the pull request description.
- Decisions D1 to D20 and open questions Q1 to Q20 were signed off by the owner on 28 November 2026, and Q21 to Q28 on 29 November 2026 (D9 to D20 and Q21 to Q28 are the items of schema 0.2, `docs/semantics.md` section 16). Q29 to Q59, for iterations 4.3, 4.6 and 4.7 and the chain profiles, were signed off on 13 December 2026; Q39's amendment and Q59 were decided by Claude under the owner's delegation of that day. Do not change them unasked; a change needs the owner's agreement and matching conformance cases. Any new open question is provisional until signed off.
- Expected values in conformance cases are derived from the document by hand. Never generate an expected value by running the implementation and pasting its output.

## Architecture rules

1. `step()` is a pure function. No I/O, no globals, no wall clock, no use of the `random` module. All randomness comes from the counter-based draw function in `docs/semantics.md` section 9.
2. Dependency direction is `schema <- semantics <- trace <- analysis <- runners <- cli`; `mekhane.analysis` is the module of iteration 4.6 (Q41, signed off on 13 December 2026) and does not exist yet. The core (`src/mekhane/`) imports nothing from adapters, hooks, services or web code; the service (`service/src/mekhane_service/`) imports the core, never the reverse.
3. The only runtime dependency of the core is pydantic v2. pandas is an optional extra (`mekhane[frames]`). Ask before adding any other runtime dependency.
4. State is JSON-serialisable. Amounts are non-negative integers. No floats anywhere in state or trace.
5. Determinism: the same diagram, seed and inputs give a byte-identical trace. Never iterate over a set. Sort by id wherever order could leak in.
6. Expressions are parsed by our own parser. Never use `eval`, `exec` or `ast.literal_eval` on diagram content.
7. The diagram schema carries `schema_version`. Any change to it needs a version bump and a line in `docs/schema-changelog.md`.
8. No speculative abstractions for later phases. The only extension points are the ones `docs/PLAN.md` names: the runner protocol and the entry-point groups.

## Provenance and licence rules

- Do not fetch, read or copy from `vrozen/MM-AiR`. It is EPL-1.0, which is not compatible with our licences. Our tests are written from `docs/semantics.md`.
- Do not copy from machinations.io or its documentation.
- `vrozen/MM-Lib` (BSD 3-clause) and `queirozfcom/rachinations` (MIT) may be read to understand behaviour. Write our own implementation. If a snippet is ever adapted, record its copyright notice in `NOTICE`.
- radCAD is GPL-3.0. Never import it, vendor it or add it as a dependency of the core package.
- Licences (owner's decision, 29 November 2026; the map is in `NOTICE`): the engine, meaning `src/mekhane`, tests, conformance cases, studies, tools, examples, e2e and the backend adapters, is Apache-2.0 (`LICENSE`). The editor (`web/`) and the service (`service/`) are AGPL-3.0-or-later, dual-licensed with a commercial licence from Adventurous Systems Ltd (`COMMERCIAL.md`). `docs/` is CC BY 4.0. Each part's licence file covers it; add no per-file licence headers.
- Put code where its licence belongs: anything the engine needs goes in `src/mekhane`, never in `web/` or `service/`.
- Never copy GPL, AGPL or LGPL code into the repository, not even into `web/` or `service/`: the commercial licence could not include it. Record every new runtime dependency and its licence in `NOTICE`, and ask before adding a copyleft one.
- Outside contributions need a DCO sign-off and the contributor licence agreement (`CONTRIBUTING.md`).

## Tooling

- Python 3.11 and 3.12. Layout: `src/mekhane/`, `tests/`, `conformance/cases/`; the service in `service/` and backend adapters in `adapters/`, each its own uv project with its own environment and lock.
- Environment: `uv sync --all-extras` (install uv with `pip install uv` if it is missing). An adapter: `cd adapters/<name> && uv sync`.
- Tests: `uv run pytest -q`
- Lint and format: `uv run ruff check . && uv run ruff format --check .`
- Types: `uv run mypy --strict` (the files are listed in `pyproject.toml`)
- The service and the adapters, in each of `service`, `adapters/mekhane-radcad` and `adapters/mekhane-cadcad`: `uv sync && uv run pytest -q && uv run mypy --strict`
- Editor: `cd web && npm ci && npm run build`
- Backends against each other, as CI's `backends` job does: `tools/backend_fingerprints.py`, whose docstring gives the commands

All of these must pass before pushing.

## Tests

- Every rule in `docs/semantics.md` has at least one conformance case in `conformance/cases/<id>.json`, using the ids in section 12 of that document.
- Conformance cases are data. One parametrised test loads and runs them all.
- Add property tests with hypothesis for conservation (semantics section 8.6).
- Never weaken, skip or delete a failing test to make the suite pass. If a test looks wrong, say so and stop.

## Working style

- Small commits with imperative subject lines. One pull request per phase or sub-phase.
- Pull request description: what was built, which acceptance tests pass, which open questions were raised.
- British English in documentation and comments. No emoji.
- Flag unverified claims instead of stating them. Use `[CONFIRM]` for anything a person must check.
- Prefer "among the first" to absolute novelty claims in any text.
