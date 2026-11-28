# Conformance cases

One JSON file per case in `cases/`, named `<id>.json`, using the ids in section 12 of
[`docs/semantics.md`](../docs/semantics.md). Cases are data: one parametrised test,
`tests/test_conformance.py`, loads and runs them all with the native runner.

Expected values are derived from `docs/semantics.md` by hand. Never run the engine and paste its
output into a case. If a case fails, the person fixing it re-derives the value from the document; the
code is changed, not the case, unless the derivation was wrong, and then the commit says so.

## Format

```json
{
  "id": "logo-01",
  "rule": "5, 8.1",
  "title": "Rate reads start-of-step state: 7, 14, 28, 56",
  "derivation": "p starts at 7. Step 0: rate p reads 7, so 7 flows and p is 14. ...",
  "diagram": { "schema_version": "0.1", "id": "logo", "resolution": "sorted", "nodes": [], "connections": [] },
  "seed": 0,
  "steps": 3,
  "params": {},
  "inputs": {},
  "expect": {
    "amounts": {"-1": {"p": 7}, "0": {"p": 14}, "1": {"p": 28}, "2": {"p": 56}},
    "events_include": [],
    "properties": []
  }
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Same as the file name. |
| `rule` | yes | The sections of `docs/semantics.md` the case pins down, including any `Q<n>` it relies on. |
| `title` | yes | One sentence. |
| `derivation` | yes | The hand derivation of every expected value, step by step, so a reviewer can check it without running anything. |
| `diagram` | yes | A complete diagram (section 2). |
| `seed` | yes | Integer. |
| `steps` | yes | The number of steps the runner is asked for. A run can stop earlier on an end condition. |
| `params` | no | Run-parameter overrides (section 11). |
| `inputs` | no | Keyed by step number as a string; each value is a list of input actions (section 4). |
| `expect` | yes | See below. |
| `error` | no | Instead of `expect`: the case passes if loading the diagram, or running it, raises an error. Value is `"diagram"` (validation must reject the diagram) or `"input"` (an input must be rejected). |

### `expect.amounts`

Keyed by the step just completed, as a string. `"-1"` is the initial state. Each value maps a pool id
to either:

- an integer: the pool's total across all types, or
- an object of type to amount: the exact amounts; types not listed must be 0.

Pools not listed are not checked.

### `expect.events_include`

A list of partial events. Each must match at least one event in the trace. An expected event matches an
actual one when every field it lists is equal; nested objects match recursively on the fields listed, so
`{"kind": "state", "step": 0, "registers": {"r": 3}}` checks one register only.

### `expect.properties`

Properties are for stochastic cases, where no hand-picked number can be predicted, and for whole-run
facts.

| Kind | Fields | Holds when |
| --- | --- | --- |
| `conservation` | none | After every step and for every type: amount held (pools plus delay queues) equals initial plus created minus destroyed. Created counts flows out of sources and converters; destroyed counts flows into drains and converters, and losses. |
| `deterministic` | none | Running the case twice gives the same trace hash. |
| `seed_sensitive` | `other_seed` | Running with `other_seed` gives different events after the header (the header alone always differs, since it carries the seed). |
| `order_invariant` | none | Reversing the `nodes` and `connections` lists of the diagram gives the same trace hash. |
| `flow_bounds` | `conn`, `min`, `max` | In every step, the amount moved on `conn` (0 if it has no `flow` event) is within `min..max`. |
| `amount_bounds` | `pool`, `min`, `max` | After every step, the pool's total is within `min..max`. |
| `pools_total` | `pools`, `step`, `equals` | After `step`, the totals of the listed pools sum to `equals`. |
| `gate_balance` | `gate` | In every step, flows into the gate equal flows out of it plus its losses. |
| `no_event` | `match` | No event in the trace matches the partial event `match`. |
| `steps_run` | `count` | The run executed exactly `count` steps. |

## Cases with items (semantics section 16)

Cases named `item-*` use schema 0.2. They may use these further fields.

| Field | Where | Meaning |
| --- | --- | --- |
| `items` | top level, optional | `"tracked"` or `"counted"`: the run's override of the diagram's `items` field (16.12). With `"error": "diagram"`, the diagram must be rejected when loaded in that mode. |
| `expect.held` | keyed by step | For each pool listed: item type to the exact list of ids, in pool order. An item type not listed must hold no items in that pool. Pools not listed are not checked. Read from the `held` field of that step's `state` event. |
| `expect.queued` | keyed by step | For each delay listed: the exact list of ids queued, in queue order. A delay listed with `[]` must hold none. Read from the `queued` field of that step's `state` event. |
| `expect.items` | keyed by step | For each id listed: `null` when the item must not be live after that step, otherwise an object. Its `type`, when given, must equal the item's type. Its `attrs`, when given, must equal the item's attributes exactly: every attribute of the type, and no other. Read from the engine's state after that step. |

`"-1"` is the initial state in all three, as in `expect.amounts`.

`expect.events_include` works unchanged. Lists match exactly, so
`{"kind": "flow", "step": 0, "conn": "inspect", "items": ["b2", "b3"]}` checks the ids and their order,
and `{"kind": "state", "step": 0, "held": {"graded": {"beam": ["b2", "b3"]}}}` checks one pool's list in
a `state` event.

Further properties:

| Kind | Fields | Holds when |
| --- | --- | --- |
| `identity` | none | Section 16.14: after every step each live item is in exactly one pool list or delay queue entry; every id first seen after the initial state is named by a `flow` out of a source or a converter in that step; every id that stopped being live is named in that step by a `flow` into a drain or a converter, or by a `loss`. |
| `counted_equal` | none | Running the same case with items counted gives the same `amounts` and `registers` in every `state` event. |
| `header` | `match`, `absent` | The trace header matches the partial object `match` (optional), and has none of the keys listed in `absent` (optional). |

## Writing a case

- Use `"resolution": "sorted"` whenever the outcome would otherwise depend on a seeded shuffle, and say
  so in the derivation. Use the default `mm` only where order cannot matter, or with properties.
- Prefer the smallest diagram that pins the rule down.
- A case that relies on an open question (`Q<n>` in section 15) names it in `rule`.
