# IFC models for the phase 5 examples

Two openly licensed building models for scenario 1 of `docs/BUILD_PLAN.md` section 11: building A is
disassembled, its components pass through TRACE, and they are matched into building B.

The files are not kept in this repository. `./fetch.sh` downloads both from pinned commits into
`examples/ifc/models/` and checks each against the SHA-256 below; a file that does not match is not
kept.

| | Building A, the donor | Building B, the receiver |
| --- | --- | --- |
| Model | "Maleva 18" apartment block by Esplan, Estonia | DigitalHub, RWTH Aachen University, E3D |
| File | `1807_EP_AR_v18.ifc`, saved as `building-a-esplanades.ifc` | `Version_2/DigitalHub_FM-ARC_v2.ifc`, saved as `building-b-digitalhub.ifc` |
| Source | [buildingsmart-community/Community-Sample-Test-Files](https://github.com/buildingsmart-community/Community-Sample-Test-Files), folder `IFC 2.3.0.1 (IFC 2x3)/Esplanades`, commit `31eb1dd` (Git LFS) | [RWTH-E3D/DigitalHub](https://github.com/RWTH-E3D/DigitalHub), commit `36565d5` |
| Licence | CC BY 4.0. The folder's `readme.md` says: "(c) Esplan http://www.esplan.ee/en. Published under the Creative Commons Attribution 4.0 International License." | MIT. `LICENSE` says: "Copyright (c) 2020 RWTH Aachen University - E3D Institute of Energy Efficiency and Sustainable Building". The text speaks of "Software"; the repository has no separate statement for the model data [CONFIRM if in doubt] |
| Schema | IFC2X3 (ARCHICAD 22 export, 2021) | IFC4 Reference View (Revit export, 2023) |
| Size | 12,109,172 bytes | 9,022,255 bytes |
| SHA-256 | `b97db10a2cb679a6543ccf4e34cfa8e77753f14e67f51b403e6cd9a819e3748f` | `19d7d02d53c2b88e86890ee236297b12bbb0f7748030cd32ff6a22762e9966bb` |
| Storeys | 7 | 3 |
| Walls | 846 (99 `IfcWall`, 747 `IfcWallStandardCase`) | 178 |
| Slabs | 15 | 23 |
| Beams | 37 | 14 |
| Columns | 37 | 62 |
| Windows | 297 | 47 |
| Doors | 211 | 64 |
| Stairs, roofs | 4, 80 | 5, 3 |
| Members, plates | 0, 0 | 80, 25 |
| Spaces | 285 | 64 |
| Materials | 17 `IfcMaterial` | 36 `IfcMaterial` |
| Quantities | 1,026 `IfcElementQuantity`; 1,575 weights (85 of them zero) and 1,616 volumes | 722 `IfcElementQuantity`; 728 volumes; no weights |

Counts are of lines in the STEP file matching each entity name, measured on 28 November 2026.

## Attribution

Any use or redistribution must keep these notices:

- Building A: "(c) Esplan, http://www.esplan.ee/en. Licensed under the Creative Commons Attribution 4.0
  International License (https://creativecommons.org/licenses/by/4.0/). From the buildingSMART
  Community-Sample-Test-Files repository." State any changes made to the model.
- Building B: the MIT copyright line above and the MIT permission notice from the repository's `LICENSE`.

## Why this pair

- Both have walls, slabs, beams, columns, windows, doors, stairs and roofs, so components of A have
  somewhere to go in B: about 1,700 elements of those types in A and about 550 in B.
- A carries what a donor needs: seven storeys for a top-down disassembly order, materials, and a weight
  and volume for most components. That gives mass without an assumptions table; carbon still needs one.
- B carries volumes, lengths and areas but no weights, which is enough for a receiver: its elements are
  demand to be matched.

## What the CryptoTwin source will have to handle

- The schemas differ (IFC2X3 and IFC4), and so do the declared length units and the naming language
  (Estonian and German). Both must be normalised on import.
- The match is partial by design. A text comparison of door sizes found 39 of B's 64 doors with a door in
  A within 100 mm in both dimensions, and no such windows [CONFIRM once parsed with IfcOpenShell]. A's
  beams and columns are small generic sections; B's are reinforced concrete. Unmatched demand in B takes
  new material, which the scenario counts.
- 85 components of A have a weight of zero and will need a fallback.

## Others considered

| Model | Why not chosen |
| --- | --- |
| Duplex Apartment (`Duplex_A_20110907.ifc`, CC BY 4.0 as republished by buildingSMART; the copy in CryptoTwin1 is this file) | Small, no columns and no element quantities. A good fallback receiver if one schema (IFC2X3) for both is preferred |
| Medical-Dental Clinic (CC BY 4.0) | No beams or columns in the architectural model |
| Schependomlaan | Permission is for "scientific and academic purposes" only, and the model is 49 MB |
| KIT FZK-Haus and Institute-Var-2 | No licence statement could be read (the KIT pages were unreachable from here) |
| IfcOpenHouse (CC0), BIM Whale samples (MIT), buildingSMART Simple-Scene (CC BY 4.0) | Too small to disassemble meaningfully |
