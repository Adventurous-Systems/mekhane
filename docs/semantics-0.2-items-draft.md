# Items: draft amendment to the engine semantics (schema 0.2)

Status: **draft for the owner's sign-off**, written 28 November 2026 for phase 4.1
(`docs/BUILD_PLAN.md`, section 10). Nothing here is implemented. `docs/semantics.md` v0.1 stays
normative and unchanged until this is signed off; it then becomes section 16 of that document, its
decisions join section 14, and the conformance cases in 16.16 are written from the text by an author
who does not read or run the engine.

Items tagged `[DECISION Dn]` are the choices this draft makes where another was reasonable. They are
listed with their alternatives in 16.17: that table is what needs signing off.

## 16. Items

Schema 0.1 counts resources. A pool holds 12 beams and nothing tells one beam from another. Schema 0.2
adds **items**: resources that keep an identity and attributes as they move, so that one beam can be
followed from the building it leaves to the building it joins. Everything in sections 1 to 15 still
holds; this section says what changes for resource types declared as item types.

A 0.1 diagram is a valid 0.2 diagram and behaves exactly as before. `[DECISION D19]`

### 16.1 Types

A diagram with `"schema_version": "0.2"` may declare resource types:

```json
"types": {
  "beam": {
    "kind": "item",
    "attributes": {
      "grade":    {"type": "enum", "values": ["a", "b", "c", "d"], "default": "c"},
      "storey":   {"type": "int"},
      "ifc_type": {"type": "string"}
    }
  }
}
```

- A type that is not declared is **fungible** and behaves as in 0.1. A type may be declared
  `{"kind": "fungible"}` to say so.
- An item type lists its attributes. Attribute names match `[a-z][a-z0-9_]*`.
- Attribute types: `int` (any integer), `enum` (one of the declared `values`, each matching
  `[a-z][a-z0-9_]*`), `string` (at most 200 characters).
- Every attribute has a default: the declared `default`, otherwise 0, the first enum value, or the empty
  string. `[DECISION D20]` So every item always has a value for every attribute of its type.

### 16.2 Items

An item is a record with an id, a type and its attributes:

```json
{"id": "2O2Fr$t4X7Zf8NOew3FLOH", "type": "beam", "attrs": {"grade": "a", "storey": 2, "ifc_type": "IfcBeam"}}
```

- Ids given in a diagram match `[A-Za-z0-9_$.-]{1,64}`, which admits IFC GlobalIds, and are unique across
  the whole diagram, whatever the type.
- Ids the engine creates contain `~`, which a diagram's ids cannot, so the two never collide (16.8).
- An id is never used twice in a run, even after its item is destroyed.

### 16.3 State

For item types, state holds which items exist and where they are:

```json
{
  "amounts": {"yard": {"beam": 2}},
  "items":   {"b1": {"type": "beam", "attrs": {"grade": "a", "storey": 1, "ifc_type": "IfcBeam"}},
              "b2": {"type": "beam", "attrs": {"grade": "c", "storey": 2, "ifc_type": "IfcBeam"}}},
  "held":    {"yard": {"beam": ["b1", "b2"]}}
}
```

- `items` lists every live item: those in pools and in delay queues.
- `held` gives, for each pool and item type, the ids it holds **in pool order**.
- `amounts` still holds the count, so `amounts[p][t]` always equals the length of `held[p][t]`. Names in
  expressions, capacity and charts therefore work as in 0.1.
- A delay queue entry for an item type is `[due_step, amount, [ids]]`.

**Pool order.** The initial order is ascending id. Items that arrive are appended at commit, in the
order they were claimed during resolution. `[DECISION D9]`

### 16.4 Initial contents

A pool's `initial` for an item type is a list of items, or a count:

```json
"initial": {"beam": [{"id": "b1", "attrs": {"grade": "a", "storey": 1}}, {"id": "b2", "attrs": {"storey": 2}}]}
"initial": {"beam": 3}
```

Attributes left out take their defaults. A count `n` makes `n` items with default attributes and ids
`<pool id>~<type>~<k>`, `k` from 0. `[DECISION D15]` The order of the list in the file has no effect.

### 16.5 Choosing which items move: `filter` and `order`

A resource connection **whose origin is a pool**, and a trader leg, may say which items it takes and in
what order. `[DECISION D16]`

```json
{"id": "sell", "kind": "resource", "from": "graded", "to": "sold", "type": "beam", "rate": "1",
 "filter": {"grade": {"in": ["a", "b"]}, "storey": {"min": "1", "max": "$top"}},
 "order":  [{"by": "storey", "dir": "desc"}]}
```

**`filter`** maps attribute names to conditions; an item matches when every condition holds.
`[DECISION D11]`

| Attribute type | Condition | Holds when |
| --- | --- | --- |
| `int` | `{"min": e, "max": e}`, either part optional | the value is within the bounds, inclusive |
| `int` | `{"eq": e}` | the value equals `e` |
| `enum`, `string` | `{"in": [v, ...]}` | the value is one of those listed |

Each `e` is an integer expression (section 5, no rate-only forms). It is evaluated once per connection
per step, with the rates in phase 3, on the start-of-step state. A fault gives 0 and a `violation` naming
the connection (Q4). Expressions cannot read an item's attributes.

**`order`** is a list of `{"by": <attribute>, "dir": "asc" | "desc"}`; `dir` defaults to `asc`. Integers
order by value, enums by their position in `values`, strings by code point.

**Candidates.** At any moment in resolution, a connection's candidates are the items of its type that
its origin held at the start of the step, that match its filter on their start-of-step attributes, and
that no claim has taken yet in this step. They are taken in pool order, or, with `order`, sorted by its
keys with ties left in pool order. `[DECISION D10]`

For an item type, **`available` is the number of candidates**, and a connection that moves `n` items
moves its first `n` candidates. With that reading, 8.3 applies as written: `any` moves
`min(requested, available, room)`, and the rate `all` requests every candidate.

### 16.6 `all` with items

For a node with `how: all`, the connections it operates on are taken in ascending id order. Each takes
its first `requested` candidates among the items not already taken by an earlier connection of the same
node. If any connection cannot take its full number, or a target lacks room for the combined total
(8.3), nothing moves. `[DECISION D12]`

This is a greedy check. When two filters overlap, it can refuse a move that a cleverer assignment would
allow. For fungible types, and for item types without filters, it equals the combined-total check of 8.3.

### 16.7 Changing attributes: `set`

A resource connection or trader leg of an item type may set attributes of the items that move along it:

```json
{"id": "to_a", "kind": "resource", "from": "grader", "to": "graded", "type": "beam", "rate": "1",
 "set": {"grade": "a"}}
```

- An enum or string attribute is set to a literal. An int attribute is set to an integer expression (no
  rate-only forms), evaluated once per connection per step in phase 3 on the start-of-step state.
  `[DECISION D14]`
- The values are applied at commit to every item that moved along the connection in the step. An item
  that passes through gates in one step has the sets applied in the order of its path.
- `set` is the only way an item's attributes change.

An item keeps its identity across pools, gates and delays. A converter does not preserve identity: it
destroys the items it consumes and creates new ones. `[DECISION D13]`

### 16.8 Creating and destroying items

- **Sources and converter outputs** create items. A connection that creates `n` items in step `t` gives
  them the ids `<connection id>~<t>~<k>`, `k` from 0 in the order created. `[DECISION D15]` Their
  attributes are the type's defaults, overridden by the connection's `set`.
- **Drains and converter inputs** destroy the items they receive. A converter's incoming connections
  start at pools, so they may carry `filter` and `order`.
- **A gate that cannot deliver an item** destroys it (D6).

### 16.9 Gates and delays

- A gate routes items one at a time, in the order they entered it, exactly as it routes units (6.5). The
  deterministic position and the random draw index count items as they counted units.
- A delay releases items in arrival order: queue entries in order, and the ids within an entry in order.

### 16.10 Expressions

A pool id, or `pool.type`, counts items as it counted units. Expressions do not read attributes in this
version: sums over a pool's items and counts by attribute are part of iteration 4.2.

### 16.11 Trace

- The header's `schema_version` is the diagram's. For a 0.2 diagram the header also carries
  `"items": "tracked"` or `"counted"` (16.12).
- A `flow` event of an item type gains `items`: the ids moved, in order. Where the connection has a
  `set`, the event gains `set` with the values applied. Where the connection creates the items, `set`
  holds every attribute of the new items, defaults included, so the trace describes them fully.
- A `loss` event of an item type gains `items`.
- The initial `state` event (step -1) gains `items` and `held`, as in 16.3. Later `state` events are
  unchanged: amounts and registers only. `[DECISION D18]`

Where every item is, and its attributes, at any step follow from the initial `state` event and the
`flow` and `loss` events up to that step. A replay needs nothing else.

### 16.12 Counted mode

A diagram field `"items"` is `"tracked"` (the default) or `"counted"`; a run may override it. In counted
mode every item type behaves as a fungible type: an initial list counts as its length, `order` and `set`
are ignored, and events carry no `items`.

A diagram with a `filter` anywhere is rejected in counted mode. `[DECISION D17]` In return there is a
guarantee: for the same seed and inputs, a diagram gives the same amounts and registers at every step in
both modes. Counted mode is for large sweeps where identities are not needed.

### 16.13 Validation

Rejected when the diagram is loaded:

- `types`, `filter`, `order`, `set`, an initial item list, or the `items` field in a diagram whose
  `schema_version` is `0.1`;
- `filter` or `order` on a connection whose origin is not a pool, or on a fungible type;
- `set` on a fungible type;
- an attribute the type does not declare; a condition that does not suit the attribute's type; an enum
  value that is not declared; a rate-only form in a bound or a `set` value;
- an initial item list for a fungible type; a duplicate item id; an id that does not match 16.2; an
  attribute value of the wrong type;
- a `filter` in a diagram run in counted mode.

### 16.14 Conservation

8.6 holds for item types as counts. In addition, identity is conserved:

- at the end of every step, each live item is in exactly one pool list or one delay queue entry;
- an id that appears for the first time after the initial state appears in a `flow` out of a source or a
  converter;
- an id that stops being live appears in exactly one `flow` into a drain or a converter, or one `loss`.

### 16.15 Worked example

Four beams are released from a building, graded two at a time from the top storey down, and the grade A
beams are sold one per step. Resolution is `sorted`.

```json
{
  "schema_version": "0.2", "id": "grading", "resolution": "sorted",
  "types": {"beam": {"kind": "item", "attributes": {
    "grade": {"type": "enum", "values": ["a", "b", "c", "d"], "default": "c"},
    "storey": {"type": "int"}}}},
  "nodes": [
    {"id": "released", "kind": "pool", "activation": "automatic", "mode": "push",
     "initial": {"beam": [{"id": "b1", "attrs": {"storey": 1}}, {"id": "b2", "attrs": {"storey": 2}},
                          {"id": "b3", "attrs": {"storey": 2}}, {"id": "b4", "attrs": {"storey": 1}}]}},
    {"id": "grader", "kind": "gate", "distribution": "deterministic"},
    {"id": "graded", "kind": "pool"},
    {"id": "sold", "kind": "pool", "activation": "automatic"}
  ],
  "connections": [
    {"id": "inspect", "kind": "resource", "from": "released", "to": "grader", "type": "beam", "rate": "2",
     "order": [{"by": "storey", "dir": "desc"}]},
    {"id": "to_a", "kind": "resource", "from": "grader", "to": "graded", "type": "beam", "rate": "1",
     "set": {"grade": "a"}},
    {"id": "to_b", "kind": "resource", "from": "grader", "to": "graded", "type": "beam", "rate": "1",
     "set": {"grade": "b"}},
    {"id": "sell", "kind": "resource", "from": "graded", "to": "sold", "type": "beam", "rate": "1",
     "filter": {"grade": {"in": ["a"]}}}
  ]
}
```

The initial order of `released` is b1, b2, b3, b4 (16.3). Each step, `sold` pulls first (pull-any), then
`released` pushes (push-any).

| Step | `sell` takes | `inspect` takes, in order | Gate deals | `released` after | `graded` after, in pool order | `sold` after |
| --- | --- | --- | --- | --- | --- | --- |
| start | | | | b1, b2, b3, b4 | | |
| 0 | nothing: `graded` is empty | b2, b3 (storey 2 first) | b2 by `to_a`, b3 by `to_b` | b1, b4 | b2 (a), b3 (b) | |
| 1 | b2, the only grade a | b1, b4 (tie on storey, so pool order) | b1 by `to_a`, b4 by `to_b` | | b3 (b), b1 (a), b4 (b) | b2 |
| 2 | b1 | nothing left | | | b3 (b), b4 (b) | b2, b1 |
| 3 | nothing: no grade a | nothing left | | | b3 (b), b4 (b) | b2, b1 |

Points the example fixes:

- In step 0, `sell` finds nothing although b2 is graded in the same step: filters read start-of-step
  attributes, and arrivals are locked until commit (8.4).
- The gate's weights of 1 and 1 deal alternately in ascending connection id, and its position carries
  across steps (6.5), so b1 goes by `to_a` in step 1.
- In step 1, `graded` keeps b3 and then gains b1 and b4 in the order they were dealt.
- The step 0 events include `{"kind": "flow", "conn": "inspect", "items": ["b2", "b3"], "amount": 2, ...}`
  and `{"kind": "flow", "conn": "to_a", "items": ["b2"], "set": {"grade": "a"}, "amount": 1, ...}`.

### 16.16 Conformance cases

To be written from this text after sign-off, in `conformance/cases/`, by an author who does not read or
run the engine.

| Id | What it pins down |
| --- | --- |
| `item-01` | A passive pool keeps its items and their order |
| `item-02` | A connection moves the first items in pool order; `amount` equals the number of ids |
| `item-03` | Arrivals are appended in claim order; the initial order is by id whatever the file order |
| `item-04` | `order` by an int attribute, descending, with ties in pool order |
| `item-05` | `order` by an enum uses the declared position |
| `item-06` | A filter on an enum takes only matching items; others stay |
| `item-07` | Filter bounds read a parameter and the start-of-step state |
| `item-08` | Two pulling pools compete for the same items: each item moves once |
| `item-09` | `all` with overlapping filters is greedy in connection id order |
| `item-10` | The rate `all` moves every candidate and no other item |
| `item-11` | `set` changes an attribute at commit; a filter in the same step sees the old value |
| `item-12` | The worked example of 16.15, step by step |
| `item-13` | A source creates items with ids `<connection>~<step>~<k>` and attributes from defaults and `set` |
| `item-14` | A drain destroys items; they leave `items`; the flow names them |
| `item-15` | A converter destroys its inputs and creates outputs with new ids |
| `item-16` | A gate without room loses the item, and the `loss` names it |
| `item-17` | A random gate routes items with the same draws as units |
| `item-18` | A delay releases items in arrival order |
| `item-19` | A trader swaps named items for a fungible amount, both legs or neither |
| `item-20` | Pool `max` counts items |
| `item-21` | Counted mode gives the same amounts as tracked mode, step by step |
| `item-22` | A 0.1 diagram gives the same events under the 0.2 engine |
| `item-cons-01` | Property test: identity is conserved on generated diagrams |
| `item-invalid-01` onwards | Each rule of 16.13 |

### 16.17 Decisions for sign-off

| Id | Decision in this draft | Alternative |
| --- | --- | --- |
| D9 | Pool order is arrival order; the initial order is by id | Always order a pool by id |
| D10 | A connection takes the first candidates in pool order, or sorted by its `order`; no random choice in this version | Random choice with seeded draws; choice by a rule on the pulling node |
| D11 | Filters are structured conditions per attribute, all of which must hold; bounds may be integer expressions over the start-of-step state | Extend the expression language to read an item's attributes, with strings |
| D12 | `all` with items is checked greedily in connection id order | Search for any assignment that satisfies every connection |
| D13 | Identity is kept across pools, gates and delays; converters destroy and create | A one-to-one converter keeps the item's identity and changes its type |
| D14 | `set` values are fixed per connection per step and are the only way attributes change | Per-item expressions, such as nine tenths of the item's own mass |
| D15 | Created items are named `<connection>~<step>~<k>`; counted initial items `<pool>~<type>~<k>` | A counter in state; ids drawn from the seed |
| D16 | `filter` and `order` are allowed only where the origin is a pool | Filters on gate outputs, with unmatched items lost or held back |
| D17 | Counted mode refuses diagrams with filters, and then guarantees the same amounts | Counted mode ignores filters and gives an approximation |
| D18 | Flow and loss events name items; only the initial state event lists them all | Every state event lists every item's position |
| D19 | A 0.1 diagram behaves identically under 0.2. A recording made by an older engine verifies if everything but the header's `engine_version` matches, and the difference is reported | A recording verifies only on the engine version that made it |
| D20 | Attribute defaults are 0, the first enum value and the empty string unless declared | Every attribute must be given for every item |

### 16.18 Left for later iterations

- Reading attributes in expressions: sums over a pool's items, counts by attribute, units and mass
  balance (iteration 4.2).
- Per-item `set` expressions, and provenance from a converter's inputs to its outputs (4.2).
- References from items and nodes to Topologic cells, faces and vertices, and components (4.3).
- Random choice of items; filters on gate outputs; inputs that name an item, such as a participant
  choosing which beam to release.
- Filling a pool's initial items from an outside system through a `Source` hook (phase 5).

## Notes for implementation (not normative)

- **Engine version.** Releasing this bumps `engine_version`, which is in every trace header. D19 keeps
  existing recordings verifiable: `verify` compares everything except that field.
- **Backends.** radCAD copies the state at every step. With thousands of items that copy is the main
  cost, so the adapters should switch deep copy off for the item registry or use counted mode for large
  sweeps (`docs/PLAN.md` already notes this).
- **Editor.** Types and attributes in the diagram settings; an item table for a selected pool; `filter`,
  `order` and `set` in the connection inspector; item ids in the event list and the replay.
- **Trace size.** A flow of `n` items lists `n` ids. A building of a few thousand components can add
  hundreds of kilobytes to a recording (an estimate, not measured), more than a share link carries well;
  such recordings travel as files.
