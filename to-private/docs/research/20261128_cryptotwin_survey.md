# CryptoTwin1: what a simulation must match

Survey of `Adventurous-Systems/cryptotwin1` (default branch, shallow clone, 28 November 2026), read for
the CryptoTwin life-cycle simulation planned in phase 5. Paths are relative to that repository. Licence:
AGPL-3.0 (`LICENSE`; the Solidity files say AGPL-3.0-or-later).

## BuildingGraphNFT (contracts/src/BuildingGraphNFT.sol)

- `TokenType {PROJECT, BUILDING, STOREY, SPACE, COMPONENT}`; token ids are a type offset (1e12 to 5e12)
  plus a contract-wide counter.
- `ConstructionStatus {DESIGNED, APPROVED, IN_PROGRESS, COMPLETED, VERIFIED}` (uint8 0 to 4).
  `updateConstructionStatus` enforces no transitions. Minting forces DESIGNED.
- `addVerificationRecord(tokenId, documentHash, notes, approved)`: if approved and COMPLETED, status
  silently becomes VERIFIED with no `ConstructionStatusUpdated` event.
- Events to mirror: `ConstructionStatusUpdated(uint256 indexed tokenId, ConstructionStatus oldStatus,
  ConstructionStatus newStatus, address indexed updatedBy)` and `ComponentVerified(uint256 indexed
  tokenId, address indexed verifier, string documentHash, bool approved)`; also `GraphNodeMinted`,
  `GraphEdgeCreated`, `BuildingGraphMinted`, and the ERC-998 child-transfer events.
- Intended tree PROJECT -> BUILDING -> STOREY -> SPACE -> COMPONENT, but the Python pipeline always sends
  `parentTokenId: 0`, so in practice every node is a direct child of the project. Lateral links are
  edges (`GraphEdge`, connection type "topological").

## Graph (Kuzu; src/models/kuzu_models.py, src/services/kuzu_service.py)

- Written in practice: `IfcFile`, `IfcBuilding`, `IfcElement` (id, ifc_type, ifc_guid, name, x, y, z)
  and `TopologicalConnection` (element to element). Spaces are stored as `IfcElement`.
- **No material, mass, volume or carbon fields exist.** Property maps are always empty; TopologicPy
  dictionaries are discarded.
- Adjacency: one directed `TopologicalConnection` per TopologicPy edge, queried as undirected elsewhere.
- `KuzuService.__init__` deletes the database at its path: never point it at data to keep.

## Sample data

`data/Ifc2x3_Duplex_Architecture.ifc` (2.4 MB). The committed Kuzu WAL holds one ingest of it: 89
elements (21 spaces, 24 windows, 21 slabs, 14 doors, 8 beams, 1 wall). The IFC itself has 57 walls, 4
storeys and no columns. No JSON export exists; a mint batch is built in memory only
(`blockchain_service.py:389-396`: `{fileId, projectName, nodes, edges, nodeCount, edgeCount}`).

## Implications for the mekhane model

- Until instance resources exist (phase 4), simulate counts by IFC type: one resource type per class,
  pools per life-cycle state, connections typed per class.
- Mass and carbon must come from elsewhere (an assumption table per class) [CONFIRM a source].
- Input: a small JSON export of elements and edges, which CryptoTwin does not yet write; the hook should
  define it and CryptoTwin could add an exporter.
- Disassembly order from undirected adjacency remains an open decision (docs/PLAN.md).
