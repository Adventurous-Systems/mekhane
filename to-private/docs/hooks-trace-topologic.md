# Hooks for TRACE and the Topologic twins

Moved out of the public mekhane repository on 29 November 2026. Not licensed: all rights reserved, Adventurous Systems Ltd.

From `docs/PLAN.md` of the public repository, unchanged below except for the heading. The hooks implement the public `Source` and `Sink` protocols in `mekhane.hooks`.

Both tools connect through the same four hook groups (sources, sinks, policies, nodes), each shipped as its own small package so the core stays free of chain and geometry dependencies.

## TRACE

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

## Topologic tokenised twins

[CryptoTwin](https://github.com/Adventurous-Systems/CryptoTwin1) was read. It takes IFC through TopologicPy into a Kuzu graph and mints it with `BuildingGraphNFT`, an ERC-721 contract with ERC-998 parent and child tokens.

- **TopologicSource.** Takes a Topologic graph, or a Kuzu query, and returns one instance resource per component. Attributes come from the Topologic dictionaries, with the token id where one is minted.
- **Life-cycle component.** Pools for each state: in use, released, recovered, graded, listed, then reinstalled, downcycled or landfilled. The listed pool is where a twin meets the TRACE marketplace.
- **Adjacency as a constraint.** Disassembly flows can be gated by graph neighbours. Adjacency has no direction, so precedence needs a rule; this is an open question below.
- **Event parity.** The contract emits `ConstructionStatusUpdated` and `ComponentVerified`. A sink emits events of the same shape from a simulation, to drive the twin's interface or a local Anvil chain.
- **Parent and child tokens.** A building token owning component tokens maps onto component nesting. Moving a child token to another parent is a flow between buildings.

[SpaceTope](https://github.com/Adventurous-Systems/spacetope) supplies the demand side. Each candidate cell complex yields a schedule of components. Running that schedule against reclaimed supply over time scores design options by how much they can reuse, and the scores write back as dictionary values for display in 3D. This is the decentralised-design scenario.

CryptoTwin and SpaceTope are both AGPL-3.0, so an AGPL engine keeps those tools in one licence family. (Decided otherwise on 29 November 2026: the engine is Apache-2.0, and the editor and the service are AGPL-3.0-or-later; see `NOTICE` in the public repository.) TRACE-public is Apache-2.0. Its hook only calls the API and reads events, and could be Apache-2.0 to match.

