# Diagram schema changelog

Every change to the diagram schema bumps `schema_version` and adds a line here, newest first.

| Version | Date | Change |
| --- | --- | --- |
| 0.2 | 2026-11-28 | Items (`docs/semantics.md` section 16). New: `types` (item types with `int`, `enum` and `string` attributes), `items` (`tracked` or `counted`), a list of items as a pool's `initial` for an item type, and `filter`, `order` and `set` on resource connections and trader legs. Nothing is removed or changed: a 0.1 diagram stays valid, keeps its hash, and runs as before (decision D19). A 0.1 diagram may not use the new fields. |
| 0.1 | 2026-11-28 | First version, as defined in `docs/semantics.md` v0.1 sections 2 to 7 and open questions Q5, Q6, Q9 to Q13. |
