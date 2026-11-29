# Phase 5: the owner's two scenarios

Moved out of the public mekhane repository on 29 November 2026. Not licensed: all rights reserved, Adventurous Systems Ltd.

From `docs/BUILD_PLAN.md` section 11 of the public repository, unchanged below except for the heading. Iteration numbers such as 4.1 and 4.3 refer to that plan's section 10, which stays public.

Set by the owner on 28 November 2026. Both join IFC, Topologic, CryptoTwin and TRACE through mekhane. The
surveys in `docs/research/` hold what each system offers today.

## Scenario 1: building A to building B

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

## Scenario 2: a neighbourhood's circular economy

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

## Order

Phase 4's iterations 4.1 to 4.4 come first. Within phase 5: 5.1 and 5.3 can start alongside 4.4, since they
only read outside systems. Then 5.2, 5.4 and 5.5, which complete scenario 1, then 5.6 to 5.8 for
scenario 2. The AFlow connection comes after scenario 1, as the owner noted.
