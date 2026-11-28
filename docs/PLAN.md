# Build plan: an open Machinations engine for AEC

Exported from the planning doc on 28 November 2026. Author: Theo Dounas, Adventurous Systems Ltd.

`mekhane` is a placeholder name [CONFIRM]. The normative behaviour of the engine is in `docs/semantics.md`; where the two files differ on behaviour, `docs/semantics.md` wins.

## Summary

Build a small pure-Python engine first, with one versioned diagram schema as its contract, and let everything else plug into that schema: runners, the web editor, TRACE and the Topologic twins. None of the existing open-source Machinations code is worth depending on, but three of the five libraries reviewed supply the specification.

Order of work:

1. Specification and conformance tests
2. Python core with a native runner
3. radCAD and cadCAD adapters
4. Hosted web editor with recording
5. AEC, token and commons component libraries
6. TRACE and Topologic hooks

Three decisions are needed before code starts:

- [ ] Licence: AGPL-3.0-or-later with a CLA, matching SpaceTope and CryptoTwin, or something more permissive for the TRACE commons.
- [ ] Whether the radCAD adapter ships as a separate package. Recommended, because radCAD is GPL-3.0.
- [ ] A name. This plan uses `mekhane` as a placeholder [CONFIRM].

Rough effort is 16 to 22 person-weeks to the end of the hooks phase. That is an estimate from the scope below, not a quote.

## What the existing libraries contain

The three Machinations implementations are a decade old and none is Python; radCAD is actively maintained and is the simulation backend worth targeting. All five repositories were cloned and read on 28 November 2026.

| Library | Language | Licence | Last commit | What it gives us | Use it as |
| --- | --- | --- | --- | --- | --- |
| [MM-Lib](https://github.com/vrozen/MM-Lib) | C++, about 23,000 lines, with a .NET wrapper | BSD 3-clause | 5 Dec 2014 | Step order, component types with in and out references, pools of instances, live modification of a running model, observer callbacks | Specification |
| [MM AiR](https://github.com/vrozen/MM-AiR) | Rascal, inside Eclipse | EPL-1.0 in file headers; no licence file | 2 Jun 2013 | The grammar, 42 semantic regression tests, 12 example models, a trace language, export to Promela for the SPIN model checker | Specification and test design |
| [rachinations](https://github.com/queirozfcom/rachinations) | Ruby, about 3,000 lines | MIT | 14 May 2015 | Two-phase rounds, typed tokens, stop conditions, a readable text API | API model |
| [radCAD](https://github.com/CADLabs/radCAD) | Python 3.10 to 3.12, v0.14.0 | GPL-3.0 | 25 Jun 2026 | Parameter sweeps, Monte Carlo runs, a model you can iterate one step at a time, lifecycle hooks, Ray clusters | Optional backend |
| [cadCAD](https://github.com/cadCAD-org/cadCAD) | Python 3.9 or later, v0.5.3 | MIT | 19 Apr 2024 | The original state-update-block convention that radCAD follows | Optional backend |

Findings that shape the design:

- **Step order is not settled between implementations.** MM-Lib resolves nodes in four fixed groups (pull-all, pull-any, push-all, push-any) and picks randomly inside each. rachinations shuffles all automatic nodes, then commits, and locks arriving resources until the round ends. Our engine makes resolution order an explicit, seeded policy, with MM-Lib's order as the default.
- **The Micro-Machinations grammar is small.** It has source, drain, pool, converter, delay, gate, assertion, units and component types; four activation modes (passive, user, auto, start); pull or push; any or all. It has no trader, register or end condition. machinations.io has those, so we add them.
- **MM-Lib is not a base to port.** Its README calls it an academic prototype, and its last changelog entry still lists gates as a next step for the evaluator.
- **MM AiR's tests are the right format.** Each test is a model with assertions inside it, for example that gates never hold resources, or that pulling pools compete when resources are scarce. Our conformance suite should look the same.
- **radCAD fits a live canvas.** Its model object advances one timestep per iteration, and its execution class exposes before-step and after-step methods to override.
- **Dependencies are tight.** radCAD pins numpy below 1.26.4 and Python below 3.13. SpaceTope needs numpy 1.26 or later and Python 3.11 only. One environment holds both only at Python 3.11 with numpy 1.26.0 to 1.26.3.

Licence reading, to check with a solicitor alongside the CLA:

- BSD and MIT code (MM-Lib, rachinations, cadCAD) can be reused with attribution.
- GPL-3.0 radCAD can be combined with an AGPL-3.0 engine, but could not be part of a commercially licensed closed build. That is the reason to keep its adapter in a separate package.
- EPL-1.0 is not GPL-compatible, so MM AiR's test files should not be copied. Re-author the tests from the published semantics, the same read-and-reimplement approach used for topologic-rs.

## Architecture

The diagram schema is the only thing every part agrees on, so any part can be replaced without touching the others.

```
+------------------------------------------------------------------+
| Web editor                                                       |
| React Flow canvas, live charts, record and replay                |
+------------------------------------------------------------------+
                 | REST and WebSocket
                 v
+------------------------------------------------------------------+
| Service API                                                      |
| FastAPI: diagrams, runs, live step stream, recordings            |
+------------------------------------------------------------------+
                 | diagram JSON, run and step calls
                 v
+------------------------------------------------------------------+
| CORE: diagram model and step semantics                           |
| A versioned JSON schema is the single contract every part reads  |
| step(diagram, state, inputs) returns the next state and events   |
+------------------------------------------------------------------+
        | runner protocol                      ^ entry points
        v                                      v
+-------------------------------+  +-------------------------------+
| Backends, swappable           |  | Hooks, plug-ins               |
|  - Native runner              |  |  - TRACE                      |
|    pure Python, in-browser    |  |    platform state in,         |
|  - radCAD adapter             |  |    parameter proposals out    |
|    sweeps, Monte Carlo, Ray   |  |  - Topologic twins            |
|    (GPL-3.0)                  |  |    CryptoTwin graphs,         |
|  - cadCAD adapter             |  |    SpaceTope options          |
|    existing cadCAD models     |  |  - Agents                     |
|    (MIT)                      |  |    Mesa and LLM policies      |
+-------------------------------+  +-------------------------------+
```

The editor writes the schema, the core runs it, runners execute the core's step function at scale, and hooks translate between the schema and outside systems.

How the parts swap:

- **Runners** implement one protocol and register under a Python entry-point group. `pip install mekhane-radcad` adds a backend without touching the core.
- **Hooks** register the same way, in four groups: sources (outside state in), sinks (events out), policies (agents) and nodes (new node types).
- **The editor** talks only to the service API, so a notebook, a command line or an AFlow node pack can take its place.
- **The core** imports nothing from runners, hooks or the service.

## Core engine

The core is a pure function, `step(diagram, state, inputs) -> (state, events)`, with no input or output of its own. Everything else calls it.

```
mekhane/
  schema/      pydantic models and JSON Schema export: diagram, state, trace
  semantics/   step(), resolution policies, expression evaluator
  nodes/       pool, source, drain, converter, gate, trader, delay, register, policy
  resources/   quantities with units; instance resources
  runners/     the runner protocol and the native runner
  trace/       event log writer and reader, hashing
  library/     reusable components: tokens, commons, AEC
  cli.py       mekhane run diagram.json --steps 100 --seed 7
```

What the schema holds, and where each element comes from:

| Element | Origin | Notes |
| --- | --- | --- |
| Pool, source, drain, converter, gate, delay | Micro-Machinations grammar | Activation: passive, interactive, automatic, start. Pull or push; any or all. Pools take a minimum and maximum. |
| Resource connection | Micro-Machinations grammar | Rate is an expression: number, dice, range, percentage, or all. |
| State connection | Micro-Machinations grammar | Activators (a condition enables a node) and triggers (one node fires another). |
| Component type, instance pool | MM-Lib | A sub-diagram with in and out references, instantiated many times. One per hub, building or agent. |
| Assertion | MM AiR | An invariant checked every step; a failure is an event, not a crash. |
| Trader, register, end condition | machinations.io | Added because token and market models need them. |
| Policy node | New | A Python callable or agent that decides activations and rates. |
| Instance resource, units, topology reference | New | The AEC extensions below. |

One step, in order:

1. Collect inputs: interactive clicks, outside signals, policy decisions.
2. Find the active nodes: automatic ones, those triggered last step, start nodes on step 0, minus any an activator disables.
3. Resolve flows against the start-of-step state, in the configured resolution order, using seeded draws.
4. Commit all flows at once. A resource that arrives cannot move again in the same step.
5. Evaluate registers, triggers for the next step, assertions and end conditions.
6. Emit events to the trace: flow, trigger, violation, state.

Random draws are a pure function of the seed, the step and a draw key, so only the seed travels in the state. The same diagram, seed and inputs then give the same trace on any backend.

AEC extensions:

- **Instance resources.** A reclaimed beam is a record with an id, type, condition grade, mass, carbon figures, location and passport link. Flows can filter on those attributes. This is the simulation twin of an NFT.
- **Units and conservation.** Quantities carry units (kg, m3, kgCO2e), and a converter can assert that mass in equals mass out.
- **Topology references.** Any node or instance can point at a cell, face or vertex in a Topologic graph, so flows can depend on adjacency.
- **Commons library.** Each of Ostrom's principles is a component that can be switched off: boundaries, monitoring, graduated sanctions, conflict resolution, nested enterprises. A run with one removed is a failure-mode test.
- **Token library.** Fungible pool, instance pool, composable parent and child tokens, mint and burn, staking and slashing, bonding-curve trader, fee splitter, vesting delay, treasury.

## Swappable backends

A backend is anything that implements the runner protocol; the core never knows which one is running it.

```python
class Runner(Protocol):
    def run(self, diagram, *, steps, runs=1, params=None, seed=0) -> RunResult: ...
    def stepper(self, diagram, *, params=None, seed=0) -> Iterator[StepResult]: ...
```

`run` is for batches and sweeps. `stepper` yields one step at a time for the live canvas.

| Backend | Package | How the diagram gets in | Best for |
| --- | --- | --- | --- |
| Native | `mekhane` | A plain loop over `step()` | Single runs, the live canvas, teaching, the in-browser build |
| radCAD | `mekhane-radcad` | Compiled to a radCAD `Model`: pool amounts become state variables, and one state update block calls `step()` | Parameter sweeps, Monte Carlo, parallel and Ray execution |
| cadCAD | `mekhane-cadcad` | The same compiled functions, registered through cadCAD's configuration | Teams with existing cadCAD models and tooling |

Notes on the adapters:

- radCAD and cadCAD share function signatures: a policy takes `(params, substep, state_history, previous_state)` and a state update adds `policy_input`. One compiler serves both.
- Results come back in the cadCAD column convention (simulation, subset, run, substep, timestep), so existing analysis notebooks keep working.
- radCAD's iterable model gives `stepper` for free. Its before-run and after-run hooks are where recordings are opened and closed.
- radCAD copies the whole state every substep by default. Large instance registries should live outside the copied state, or deep copy should be switched off.
- The reverse direction is planned too: an existing cadCAD or radCAD model mounts as a sub-model node, and its state variables appear in the diagram as registers.

Equivalence is the acceptance test. The same diagram and seed must give the same final state on all three backends.

## Web frontend and recording

Build the editor on React 18, Vite, `@xyflow/react` and zustand. SpaceTope's canvas already uses exactly that stack, so the Machinations nodes can later ship as an AFlow node pack.

Editor scope for the first release:

- A palette of the node types, with rate expressions typed onto connections.
- Components that collapse into one node and open into their sub-diagram.
- Run controls: step, play, speed, number of runs, seed.
- Live charts of any pool or register, and a panel listing assertion failures.
- A parameter panel that turns any constant into a sweep.

Hosting: a static bundle for the editor and a containerised FastAPI service with a WebSocket for the step stream. Storage and sign-in are open decisions. A later option is to compile the native core to run in the browser with Pyodide, which removes the server for single runs; that needs a short feasibility spike first.

Recording has three layers, because a run, a workshop session and a video are different things:

| Layer | What is captured | Format | What it is for |
| --- | --- | --- | --- |
| Run trace | Every flow, trigger, violation and state, per step, with the diagram hash, engine version, backend, seed and parameters in a header | JSON Lines | Replay and scrub in the browser without re-running; compare two runs; data for papers |
| Session log | Timestamped human actions: clicks on interactive nodes, parameter changes, the role that acted | JSON Lines | Replay a workshop table's play; study decisions |
| Media | The canvas as drawn | WebM from the browser's MediaRecorder; GIF or MP4 converted on the server | Talks, teaching, publications |

MM AiR already defines a small trace language with flow, step, trigger, violate and state events. The run trace should carry the same event kinds.

Every recording gets a SHA-256 hash. An optional later step anchors that hash on chain, or issues it as a W3C Verifiable Credential, so a governance proposal can cite the exact run behind it.

Session logs record what participants do. Workshop use needs consent wording and an ethics note before the feature is switched on.

## Hooks for TRACE and the Topologic twins

Both tools connect through the same four hook groups (sources, sinks, policies, nodes), each shipped as its own small package so the core stays free of chain and geometry dependencies.

### TRACE

[TRACE-public](https://github.com/Adventurous-Systems/TRACE-public) was read on 28 November 2026. It is Apache-2.0 and deploys three of the seven contracts in its specification: MaterialRegistry, CircularMarketplace and QualityAssurance. The token, oracle, governance and hub-registry contracts are specified but not in the public repository, and its README lists them as planned sprints.

That gap is where the engine pays off first. The specification gives CircularBuildToken and TraceGovernance their interfaces but no values. Reward rates, stake sizes, slashing rules and voting thresholds can be chosen by simulation before those contracts are written.

Deployed contracts, and how each enters a diagram:

| Contract | What is on chain | Diagram element | Events the source reads |
| --- | --- | --- | --- |
| MaterialRegistry | A hash, owner and status per passport. Status runs Active, Listed, Reserved, Sold, Installed, Decommissioned. | One instance pool per status; each status change is a flow | `PassportRegistered`, `PassportStatusChanged`, `PassportTransferred` |
| CircularMarketplace | Listing and transaction records. Prices are in pence for information; payment is off-chain. Each transaction has a dispute deadline. | Listing and transaction state pools, a delay for the dispute window, a gate for disputes | `Listed`, `OfferAccepted`, `DeliveryConfirmed`, `DisputeFlagged`, `DisputeResolved`, `TransactionCompleted` |
| QualityAssurance | Report hashes with grades A to D. An inspector's score is the undisputed share of their reports, out of 100. | A probabilistic gate by grade; a register per inspector score | `ReportAnchored`, `ReportDisputed` |

Specified contracts, where simulation comes before code:

| Contract | Ostrom principle in the TRACE spec | Diagram element | What simulation should settle |
| --- | --- | --- | --- |
| CircularBuildToken | 5, graduated sanctions | Fungible pool with mint, stake and slash | Reward per registration, stake per material, slash share, lock period |
| IoTOracle | 4, monitoring | Outside input source | How far sensor evidence shifts grading and dispute rates |
| TraceGovernance | 3 and 6, collective choice and conflict resolution | Parameter-change trigger with a voting delay; an arbitration gate | Proposal threshold, quorum, voting period |
| HubRegistry | 7 and 8, recognition and nested enterprises | One component per hub | Cross-hub transfer rules; how costs fall on small hubs |

The commons library should follow this mapping, so a principle switched off in a diagram corresponds to a named TRACE contract.

The hooks run in three directions:

1. **Platform to simulation, read-only.** Passport detail lives in PostgreSQL behind the Fastify API; the chain holds hashes and status. The source reads attributes from the REST API (`/api/v1/passports`, `/api/v1/marketplace/listings`, `/api/v1/marketplace/transactions`) and timings from contract events. The SDK package is still an empty stub, so the source calls the API directly.
2. **Simulation against contracts.** TRACE already runs Thor Solo in Docker Compose and tests with Hardhat and the VeChain plugin. The engine exports a trace as a JSON fixture; a Hardhat test in the TRACE repository replays it and compares passport and transaction statuses step by step.
3. **Simulation to governance.** Until TraceGovernance exists, the output is a parameter recommendation with the recording hash attached. Once it exists, the same output becomes a proposal payload. A person signs it; the engine never holds keys.

The public repository holds no agent-simulation code. A `MesaPolicy` wrapper would let Mesa agents, or LLM agents, act as policy nodes. That is the route for the paper on AI agents stress-testing TRACE governance.

### Topologic tokenised twins

[CryptoTwin](https://github.com/Adventurous-Systems/CryptoTwin1) was read. It takes IFC through TopologicPy into a Kuzu graph and mints it with `BuildingGraphNFT`, an ERC-721 contract with ERC-998 parent and child tokens.

- **TopologicSource.** Takes a Topologic graph, or a Kuzu query, and returns one instance resource per component. Attributes come from the Topologic dictionaries, with the token id where one is minted.
- **Life-cycle component.** Pools for each state: in use, released, recovered, graded, listed, then reinstalled, downcycled or landfilled. The listed pool is where a twin meets the TRACE marketplace.
- **Adjacency as a constraint.** Disassembly flows can be gated by graph neighbours. Adjacency has no direction, so precedence needs a rule; this is an open question below.
- **Event parity.** The contract emits `ConstructionStatusUpdated` and `ComponentVerified`. A sink emits events of the same shape from a simulation, to drive the twin's interface or a local Anvil chain.
- **Parent and child tokens.** A building token owning component tokens maps onto component nesting. Moving a child token to another parent is a flow between buildings.

[SpaceTope](https://github.com/Adventurous-Systems/spacetope) supplies the demand side. Each candidate cell complex yields a schedule of components. Running that schedule against reclaimed supply over time scores design options by how much they can reuse, and the scores write back as dictionary values for display in 3D. This is the decentralised-design scenario.

CryptoTwin and SpaceTope are both AGPL-3.0, so an AGPL engine keeps those tools in one licence family. TRACE-public is Apache-2.0. Its hook only calls the API and reads events, and could be Apache-2.0 to match.

## Roadmap

Six phases, each ending in a test that either passes or does not. Effort is in person-weeks and is a rough estimate.

| Phase | Deliverable | Acceptance test | Effort |
| --- | --- | --- | --- |
| 0. Specification | Schema v0.1; a written semantics; about 40 conformance cases re-authored in our own format; licence and name decided | Two people who did not write the semantics can each predict the outcome of five cases from the text alone | 1 to 2 |
| 1. Core and native runner | The `mekhane` package and command line; trace output; results as a data frame | All conformance cases pass. The same seed gives the same trace hash twice. The Machinations logo model from the MM-Lib README gives 7, 14, 28, 56. | 3 to 4 |
| 2. Backends | `mekhane-radcad` and `mekhane-cadcad` as separate packages | Identical final state on all three backends for the same diagram and seed. A 1,000-run sweep completes through radCAD. | 2 |
| 3. Service, editor, recording | FastAPI service; React Flow editor; record, replay and export | A commons model is built in the browser, recorded, shared by link, replayed without the server, and exported as video | 4 to 6 |
| 4. Libraries | Instance resources and units; the token, commons and AEC component libraries | Three reference scenarios run from saved diagrams: a reuse hub, a design commons, a building as a material bank | 3 to 4 |
| 5. Hooks | TRACE source and conformance replay; Topologic source and event sink; SpaceTope demand schedule | A simulation starts from a real TRACE snapshot. One CryptoTwin building runs through a full life cycle with matching events. | 3 to 4 |

Later options, unscheduled: the in-browser build, bounded model checking of assertions in the manner of MM AiR's Promela export, an AFlow node pack, and on-chain anchoring of recordings.

Phases 3 and 4 can run in parallel once phase 1 is stable, because the editor depends only on the schema.

## Risks and open decisions

The largest risk is not technical: a simulator that looks authoritative but is not calibrated. The others are scope, speed and licence interplay.

| Risk | Why it matters | Mitigation |
| --- | --- | --- |
| Uncalibrated results read as predictions | Governance choices could rest on invented rates | Calibrate from TRACE pilot logs; print assumptions on every chart; check how much pilot data exists [CONFIRM] |
| Semantics differ from machinations.io | Diagrams built there will not behave identically here | Follow the published Micro-Machinations semantics; state the differences in the docs; no import of their format |
| Pure Python is slow with many instances | Thousands of passports across thousands of runs | An aggregate mode that treats instances as counts; profile in phase 4 before optimising |
| The editor swallows the budget | It is the largest phase, 4 to 6 weeks | Reuse the SpaceTope and AFlow canvas components; ship the command line and notebooks first |
| Dependency conflicts with radCAD | numpy and Python pins overlap SpaceTope's only narrowly | Separate adapter package, tested in its own environment |
| Licence interplay | GPL-3.0 radCAD and EPL-1.0 MM AiR sit beside an AGPL core with a commercial option | Adapter kept separate; tests re-authored; solicitor review with the CLA |
| Conformance replay crosses languages | TRACE's contracts, tests and tooling are TypeScript on Hardhat; the engine is Python | Exchange JSON trace fixtures; run the replay as a Hardhat test against TRACE's own Thor Solo container |

Open decisions:

- [ ] Licence for the core and for each adapter.
- [ ] Name of the package and the hosted tool.
- [ ] Standalone editor first, or an AFlow node pack from the start.
- [ ] Storage and sign-in for the hosted service.
- [ ] The precedence rule that turns undirected adjacency into a disassembly order.
- [ ] Whether session logs from workshops are in scope for the first release, given the consent work.
- [ ] Who owns each phase.

On novelty: this review found no maintained open-source Python implementation of Machinations. A wider search of PyPI and GitHub is needed before claiming more than "among the first" in a paper or bid.

## Sources

Repositories cloned and read on 28 November 2026:

- [vrozen/MM-Lib](https://github.com/vrozen/MM-Lib): README, evaluator source, example models
- [vrozen/MM-AiR](https://github.com/vrozen/MM-AiR): README, grammar, regression tests
- [queirozfcom/rachinations](https://github.com/queirozfcom/rachinations): diagram and node source, licence
- [CADLabs/radCAD](https://github.com/CADLabs/radCAD): README, package metadata, changelog, core and wrapper source
- [cadCAD-org/cadCAD](https://github.com/cadCAD-org/cadCAD): README, setup file, configuration documentation
- [Adventurous-Systems/TRACE-public](https://github.com/Adventurous-Systems/TRACE-public): README, specification, the three contracts, Hardhat and Docker Compose configuration
- [Adventurous-Systems/CryptoTwin1](https://github.com/Adventurous-Systems/CryptoTwin1): README, contract interface
- [Adventurous-Systems/spacetope](https://github.com/Adventurous-Systems/spacetope): README, package metadata, commercial licence note

Not read: the private Adventurous-Systems/TRACE repository, which may hold more than the public one, and the machinations.io product, which is closed source.
