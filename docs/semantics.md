# Engine semantics, v0.2

Status: normative. Sections 1 to 15 define schema 0.1 and were signed off by the owner on 28 November 2026, together with decisions D1 to D8 (section 14) and the behaviour chosen for open questions Q1 to Q20 (section 15). Section 16 adds items for schema 0.2; the owner signed off its decisions D9 to D20 on the same day, choosing the alternative for D11, D13 and D18. The detail written for those three alternatives is recorded as open questions Q21 to Q27, and Q28 records the order in which a node goes through its connections; the owner signed off all eight as written on 29 November 2026. Q29 to Q41 (section 15) were drafted on 13 December 2026 for iteration 4.6. The owner signed off Q29 to Q36 and Q39 to Q41 as proposed on the same day, and later that day Q37, Q38 and Q42 to Q58 as recommended by the influence study (`docs/studies/influence-graph.md`). Q39 was amended under the owner's delegation, and Q59 settles how component ids are written. None of Q29 to Q59 is implemented yet. Phase 0's reader test, two people predicting five cases from the text alone, is still to be run [CONFIRM].

This document defines what one simulation step does. It is written so that two people can predict the outcome of a conformance case from the text alone. It follows the Micro-Machinations family of semantics where those are clear, and says so where it chooses differently. No compatibility with machinations.io is claimed.

## 1. Terms

- **Diagram**: the model. Nodes, connections, parameters. Immutable during a run.
- **State**: everything that changes. Amounts, registers, queues, counters, the seed and the step number.
- **Step**: one application of `step()`. Steps are numbered from 0.
- **Resource**: a countable unit of a named type. Amounts are non-negative integers.
- **Fire**: what an active node does in a step.
- **Claim**: an amount reserved during resolution. Claims become real at commit.

## 2. Diagram

A diagram is a JSON object:

```json
{
  "schema_version": "0.1",
  "id": "logo",
  "resolution": "mm",
  "params": {},
  "nodes": [
    {"id": "s", "kind": "source", "activation": "automatic"},
    {"id": "p", "kind": "pool", "initial": {"_": 7}}
  ],
  "connections": [
    {"id": "f", "kind": "resource", "from": "s", "to": "p", "rate": "p"}
  ]
}
```

This is the Machinations logo model: an automatic source feeds pool `p` at a rate equal to `p`'s own amount, so `p` doubles each step: 7, 14, 28, 56.

Rules:

- Ids are unique across nodes, connections and parameters, and match `[a-z][a-z0-9_]*`.
- The default resource type is `"_"`. A connection carries exactly one type (`"type"`, default `"_"`).
- The order of entries in `nodes` and `connections` has no effect on behaviour. Wherever order matters, ids are sorted ascending as strings.

Common node fields:

| Field | Values | Default |
| --- | --- | --- |
| `kind` | `pool`, `source`, `drain`, `converter`, `gate`, `delay`, `trader`, `register`, `end`, `assertion` | required |
| `activation` | `passive`, `interactive`, `automatic`, `start` | `passive` |
| `mode` | `pull`, `push` | `pull` |
| `how` | `any`, `all` | `any` |

## 3. State

```json
{
  "step": 0,
  "seed": 7,
  "amounts": {"p": {"_": 7}},
  "registers": {},
  "triggered": [],
  "delays": {},
  "gate_counters": {},
  "ended": false
}
```

- `step` is the number of the next step to run. The initial state has `step` 0.
- `triggered` lists node ids triggered in the previous step.
- State contains integers, strings, booleans, lists and objects only. No floats.

## 4. Function signature

```
step(diagram, state, inputs) -> (state', events)
```

- Pure. The seed is part of the state, and random draws are a function of seed, step and a draw key (section 9). This realises the `rng` argument named in `docs/PLAN.md`.
- `inputs` is a list of actions for this step:
  - `{"action": "click", "node": "<id>"}` activates an interactive node for this step.
  - `{"action": "set", "register": "<id>", "value": <int>}` sets an interactive register.
- `state'` has `step` increased by one.

## 5. Expressions

Rates and conditions are strings in a small expression language. It is parsed by our own parser, never by `eval`.

- Integer literals: `0`, `12`.
- Names: a pool id gives its total amount; `p.wood` gives the amount of type `wood` in `p`; a register id gives its value; `$name` gives a parameter.
- Arithmetic: `+ - *`, floor division `/`, remainder `%`, unary `-`, parentheses.
- Comparison: `< <= > >= == !=`. Logic: `and`, `or`, `not`.
- Functions: `min(a, b)`, `max(a, b)`, `abs(a)`.
- Rate-only forms:
  - `all`: everything available at the origin (for a source: not allowed).
  - `dice(n)`: uniform integer in 1..n.
  - `range(a, b)`: uniform integer in a..b inclusive.
  - `every(n, x)`: `x` when `step % n == 0`, otherwise 0.

Evaluation rules:

- All names read the **start-of-step** state. Nothing computed during a step is visible to expressions in that step.
- A rate is evaluated exactly once per connection per step, before resolution, in ascending connection id order.
- A rate that evaluates below zero is treated as 0. `[DECISION D8]`
- Division by zero in a rate gives 0 and emits a `violation` event naming the connection.

## 6. Nodes

### 6.1 Pool

Holds resources. Fields: `initial` (type to amount), optional `max` (capacity, total across types).

- `pull`: when it fires, it requests the rate on each **incoming** resource connection.
- `push`: when it fires, it requests the rate on each **outgoing** resource connection.

### 6.2 Source

Creates resources. Always `push`. Supply is unlimited. Has no amount.

### 6.3 Drain

Destroys resources. Always `pull`. Room is unlimited. Has no amount.

### 6.4 Converter

Consumes inputs and creates outputs. Incoming connection rates are the amounts required for one conversion; outgoing rates are the amounts produced.

When it fires it attempts one conversion, atomically: if every input is available in full **and** every output has room in full, the inputs are destroyed and the outputs created. Otherwise nothing happens. Partial inputs are not accumulated across steps. `[DECISION D4]`

### 6.5 Gate

Routes resources. A gate never holds resources at the end of a step.

Anything claimed into a gate during resolution is immediately distributed along the gate's outgoing connections, within the same step. Field `distribution`:

- `deterministic`: outgoing rates are integer weights. Units are dealt one at a time in ascending connection id order, each connection receiving its weight before the next. The position in that cycle is kept in `state.gate_counters` so the pattern continues across steps.
- `random`: outgoing rates are integer percentages summing to at most 100. Each unit is routed by one draw. With the remaining probability the unit is destroyed and a `loss` event is emitted.

A unit routed to a target without room is destroyed with a `loss` event. `[DECISION D6]`

A passive gate only passes through what is pushed into it. An automatic or interactive gate with `mode: pull` first pulls on its incoming connections like a pool, then distributes.

### 6.6 Delay

Holds resources for a fixed number of steps. Field `delay` (integer expression, at least 1), evaluated when a unit enters. Exactly one outgoing connection in v0.1.

A unit that arrives at the commit of step `t` becomes due in step `t + delay`. In that step the delay pushes it along its outgoing connection during resolution. A due unit without room stays queued and is retried the next step. Units leave in arrival order.

### 6.7 Trader

Swaps resources between two parties, atomically. Field `legs`: exactly two entries of `{"from", "to", "type", "rate"}`. When it fires, both legs move in full or neither moves.

### 6.8 Register

A computed value. Field `expression`. Holds no resources.

- Its value is computed in the post phase from the committed state, and is visible to expressions from the next step.
- Initial values are computed from the initial state before step 0.
- An interactive register has `initial` instead of `expression`, and changes only through a `set` input.

### 6.9 End condition

Field `condition`. Evaluated in the post phase. When true, an `end` event is emitted, `state.ended` becomes true, and the run stops after this step.

### 6.10 Assertion

Fields `condition`, `message`. Evaluated in the post phase. When false, a `violation` event is emitted. The run continues unless the runner was started with `halt_on_violation`.

## 7. Connections

### 7.1 Resource connection

`{"id", "kind": "resource", "from", "to", "type", "rate"}`. Moves resources of one type.

### 7.2 Trigger

`{"id", "kind": "trigger", "from", "to"}`. If the `from` node fired and was **satisfied** in step `t`, the `to` node is active in step `t + 1`. `[DECISION D1]`

A fired node is satisfied when it operated on at least one connection and every connection it operated on moved its full requested amount. A request of 0 that moves 0 counts as moved in full. `[DECISION D5]` A converter or trader is satisfied when its conversion or swap happened.

### 7.3 Activator

`{"id", "kind": "activator", "from", "to", "condition"}`. The `to` node may fire in a step only if the condition of every activator pointing at it is true on the start-of-step state. The condition is an ordinary expression (section 5). By convention it reads the `from` node, for example `"condition": "stock >= 3"` on an activator from `stock`; the `from` field records the dependency for editors and diagrams.

A node that was triggered but is disabled by an activator does not fire, and the trigger is not carried over. `[DECISION D2]`

## 8. One step

### 8.1 Phases

1. **Inputs.** Apply `set` actions. Collect `click` actions.
2. **Active set.** A node is active if any of these holds, and no activator disables it:
   - its activation is `automatic`;
   - its activation is `start` and `state.step == 0`;
   - its activation is `interactive` and it was clicked;
   - it is listed in `state.triggered`;
   - it is a delay with at least one due unit.
3. **Rates.** Evaluate every resource connection's rate once (section 5).
4. **Resolve.** Visit active nodes in resolution order (8.2). Each computes claims (8.3).
5. **Commit.** Apply all claims at once. Enqueue arrivals at delays. Set `triggered` for the next step.
6. **Post.** Compute registers, then assertions, then end conditions. Emit events. Increase `step`.

### 8.2 Resolution order

Set by the diagram's `resolution` field.

- `mm` (default): four groups, visited in this order: pull-all, pull-any, push-all, push-any. Inside each group the nodes are sorted by id and then shuffled with seeded draws. Sources and due delays are push nodes. Drains are pull nodes. Converters and traders belong to pull-all.
- `sorted`: the same four groups, ascending id, no shuffle. Useful for teaching and for hand-checked cases.
- `shuffled`: one group of all active nodes, sorted then shuffled.

### 8.3 Claims

For each connection a firing node operates on:

- `requested` is the evaluated rate (`all` resolves to `available`).
- `available` is the origin's start-of-step amount of that type, minus claims already made against it this step. For a source it is unlimited.
- `room` is the target's `max` minus its start-of-step total, minus claims already made into it this step. Without `max`, and for drains and gates, it is unlimited.

Then:

- `any`: each connection moves `min(requested, available, room)`, independently.
- `all`: if every connection can move its full `requested` amount, they all do; otherwise none moves. Connections of the same node that share an origin, or share a target, are checked against the combined total.

### 8.4 Locking

Resources that arrive in a step are not available until commit. A unit therefore moves at most one connection per step, with one exception: passing through a gate, which is instantaneous.

### 8.5 Capacity

Resources leaving a pool in a step do not free room in it for the same step. `[DECISION D3]`

### 8.6 Conservation

For every type, over any run:

```
final total = initial total + created - destroyed
```

where created counts source flows and converter outputs, and destroyed counts drain flows, converter inputs and losses. Amounts in delay queues count as held. This is the property the hypothesis tests check.

## 9. Randomness and determinism

There is no generator object. Every random draw is a pure function:

```
draw(seed, step, key, index) = first 8 bytes, big-endian, of
    SHA-256("{seed}:{step}:{key}:{index}")
uniform(a, b) = a + draw(...) % (b - a + 1)
```

`[DECISION D7]` Rationale: nothing to serialise, identical on every backend, reproducible in any language.

Keys:

| Use | Key | Index |
| --- | --- | --- |
| `dice` or `range` in a rate | `rate:<connection id>` | 0 |
| Shuffle of a resolution group | `order:<group name>` | Fisher-Yates position, counting down from the last |
| Random gate routing | `gate:<gate id>` | running count of units routed by that gate in this step |

The shuffle is Fisher-Yates over the id-sorted list: for `i` from `n - 1` down to 1, swap position `i` with `uniform(0, i)` using index `i`.

Guarantee: the same diagram, seed and inputs produce a byte-identical trace, on any machine, whatever the order of entries in the diagram file.

## 10. Trace

The trace is JSON Lines. Each line is canonical JSON: keys sorted, separators `,` and `:`, UTF-8, newline-terminated.

Line 1 is the header:

```json
{"kind":"header","schema_version":"0.1","engine_version":"0.1.0","diagram_hash":"<sha256>","seed":7,"params":{},"resolution":"mm","backend":"native"}
```

Events:

| Kind | Fields | Emitted |
| --- | --- | --- |
| `flow` | `step`, `conn`, `from`, `to`, `type`, `amount` | Per connection that moved more than 0, in resolution order |
| `loss` | `step`, `node`, `type`, `amount` | When a gate destroys units |
| `trigger` | `step`, `conn`, `from`, `to` | In the step the trigger is raised; it takes effect next step |
| `violation` | `step`, `source`, `message` | Failed assertion or expression fault |
| `state` | `step`, `amounts`, `registers` | Once per step, after commit |
| `end` | `step`, `source` | When an end condition holds |

Within a step, events are ordered: flows, losses, triggers (by connection id), violations (by source id), state, end.

- `diagram_hash` is the SHA-256 of the diagram as canonical JSON, with `nodes` and `connections` sorted by id.
- The trace hash is the SHA-256 of the full trace bytes, header included.

## 11. Runs

A run applies `step()` from the initial state until `steps` have run or `state.ended` is true. Parameters given to a run override `diagram.params`. The initial `state` event (step `-1`) is written after the header so a replay knows the starting amounts.

## 12. Conformance cases

One JSON file per case in `conformance/cases/`:

```json
{
  "id": "logo-01",
  "rule": "5, 8.1",
  "title": "Rate reads start-of-step state: 7, 14, 28, 56",
  "diagram": {},
  "seed": 0,
  "steps": 3,
  "inputs": {},
  "expect": {
    "amounts": {"0": {"p": 14}, "1": {"p": 28}, "2": {"p": 56}},
    "events_include": [],
    "properties": []
  }
}
```

`expect.amounts` is keyed by the step just completed. Stochastic cases assert properties (conservation, bounds, equality between two runs), not hand-picked numbers.

| Id | What it pins down |
| --- | --- |
| `pool-01` | A passive pool with no active neighbours never changes |
| `source-01` | Automatic source at rate 1 adds 1 per step |
| `source-02` | Rate 3 adds 3 per step |
| `source-03` | A passive source never fires |
| `drain-01` | Automatic drain at rate 1 removes 1 per step |
| `drain-02` | Drain with `any` on a short pool takes what is there |
| `drain-03` | Drain with `all` on a short pool takes nothing |
| `pull-any-01` | Pull from two origins, one short: partial move |
| `pull-all-01` | The same with `all`: nothing moves |
| `push-any-01` | Push to two targets, one full: partial move |
| `push-all-01` | The same with `all`: nothing moves |
| `all-shared-01` | Two `all` connections from one origin are checked against their sum |
| `lock-01` | In a chain a to b to c, a unit moves one connection per step |
| `logo-01` | The logo model gives 7, 14, 28, 56 |
| `start-01` | A start node fires in step 0 only |
| `interactive-01` | An interactive node fires only in a step where it is clicked |
| `compete-01` | Two pulling pools, one unit: exactly one unit moves; with `sorted` the lower id wins |
| `compete-02` | A pull-all node is served before a pull-any node |
| `capacity-01` | `max` is respected under `any` |
| `capacity-02` | An `all` push fails when the target lacks room |
| `capacity-03` | A departure does not free room in the same step |
| `trigger-01` | The target fires in the step after its source was satisfied |
| `trigger-02` | An unsatisfied source raises no trigger |
| `trigger-03` | A chain of triggers advances one link per step |
| `activator-01` | A node is disabled while its activator condition is false |
| `activator-02` | A triggered but disabled node does not fire, and the trigger is lost |
| `gate-01` | A gate holds nothing at the end of any step |
| `gate-02` | Deterministic weights 1 and 2 split six units into 2 and 4 |
| `gate-03` | The deterministic cycle position persists across steps |
| `gate-04` | Random routing conserves units and repeats for the same seed |
| `gate-05` | Percentages summing to 60 lose units; routed plus lost equals input |
| `converter-01` | Two of type a become one of type b |
| `converter-02` | Short inputs: nothing is consumed |
| `converter-03` | No room for the output: nothing is consumed |
| `delay-01` | A unit arrives exactly `delay` steps later |
| `delay-02` | Several units in transit keep their order |
| `delay-03` | A blocked release waits and retries |
| `trader-01` | Both legs move |
| `trader-02` | One leg short: neither moves |
| `register-01` | A register is computed after commit and read in the next step |
| `register-02` | An interactive register changes only through `set` |
| `end-01` | An end condition stops the run and emits `end` |
| `assert-01` | A failed assertion emits `violation` and the run continues |
| `expr-01` | Integer arithmetic and floor division |
| `expr-02` | `dice(6)` stays in 1..6 and repeats for the same seed |
| `expr-03` | `range(2, 4)` stays in 2..4 |
| `expr-04` | `all` moves everything available |
| `expr-05` | `every(3, 2)` moves 2 on steps 0, 3, 6 |
| `expr-06` | A run parameter overrides the diagram's |
| `expr-07` | A negative rate moves nothing |
| `det-01` | Two runs with the same seed have the same trace hash |
| `det-02` | Two seeds give different traces for a stochastic diagram |
| `det-03` | Reordering `nodes` and `connections` in the file does not change the trace |
| `cons-01` | Property test: conservation holds on generated diagrams |

## 13. Reserved for later phases

Named here so the schema leaves room; not implemented. Items with attributes, and filters on flows, were reserved here in v0.1 and are now section 16; what that section leaves for later is listed in 16.17.

- Component types and instances (sub-diagrams with in and out references).
- Units of measure and unit conversion.
- Topology references.
- Parties, a cause on events, registers set from inside a run, and the influence and flow analyses (iteration 4.6; questions Q29 to Q41 in section 15, all signed off). Chain profiles: Q42 to Q45, signed off.
- Policy nodes (callables and agents that produce inputs): iteration 4.7, questions Q46 to Q57 in section 15, signed off.
- Gates with trigger outputs, and queues.
- Converters that accumulate partial inputs.
- Fractional rates.

## 14. Decisions

Signed off by the owner on 28 November 2026: D1 to D8 for schema 0.1, and D9 to D20 for the items of schema 0.2 (section 16). The tags `[DECISION Dn]` in the text point here. Changing one now needs the owner's agreement and a matching change to the conformance cases.

D9 to D20 were put to the owner as a draft with one alternative each. For D11, D13 and D18 the owner chose the alternative, so the table gives the chosen behaviour first and the draft's proposal second.

| Id | Decision | Alternative |
| --- | --- | --- |
| D1 | A trigger takes effect in the next step, as in MM-Lib | Same-step triggering |
| D2 | A trigger on a disabled node is lost | Carry it over until the node is enabled |
| D3 | Departures do not free capacity in the same step | Net capacity within the step |
| D4 | Converters are atomic and do not accumulate inputs | Accumulate across steps |
| D5 | A zero request counts as satisfied | Require at least one unit moved |
| D6 | A gate destroys units it cannot deliver | Block them at the origin |
| D7 | Counter-based draws from SHA-256 | A stateful generator carried in state |
| D8 | A negative rate is treated as 0 | Emit a violation |
| D9 | Pool order is arrival order; the initial order is by id | Always order a pool by id |
| D10 | A connection takes the first candidates in pool order, or sorted by its `order`; no random choice in this version | Random choice with seeded draws; choice by a rule on the pulling node |
| D11 | A filter is an expression that reads the attributes of the item under consideration, with text values for enums and strings | Structured conditions per attribute, all of which must hold (the draft's proposal) |
| D12 | `all` with items is checked greedily in connection id order | Search for any assignment that satisfies every connection |
| D13 | Identity is kept across pools, gates and delays, and through a one-to-one converter, which changes the item's type; other converters destroy and create | Every converter destroys and creates (the draft's proposal) |
| D14 | `set` values are fixed per connection per step | Per-item expressions, such as nine tenths of the item's own mass |
| D15 | Created items are named `<connection>~<step>~<k>`; counted initial items `<pool>~<type>~<k>` | A counter in state; ids drawn from the seed |
| D16 | `filter` and `order` are allowed only where the origin is a pool | Filters on gate outputs, with unmatched items lost or held back |
| D17 | Counted mode refuses diagrams with filters, and then guarantees the same amounts | Counted mode ignores filters and gives an approximation |
| D18 | Flow and loss events name items, and every state event lists every item's position | Only the initial state event lists items (the draft's proposal) |
| D19 | A 0.1 diagram behaves identically under 0.2. A recording made by an older engine verifies if everything but the header's `engine_version` matches, and the difference is reported | A recording verifies only on the engine version that made it |
| D20 | Attribute defaults are 0, the first enum value and the empty string unless declared | Every attribute must be given for every item |

## 15. Open questions

Sessions add entries here as `Q1`, `Q2`, with the section they concern and the conservative behaviour implemented. Code that depends on an entry is marked `# SEMANTICS-OPEN: Q<n>`.

Q1 to Q20 were signed off by the owner on 28 November 2026, and Q21 to Q28 on 29 November 2026: the behaviour in their last column is normative. A new entry is provisional until the owner signs it off. Q29 to Q59, at the end of this section, were all signed off on 13 December 2026: the behaviour in their fourth column is normative once built.

Raised on 28 November 2026, while starting phase 1.

| Id | Section | Question | Conservative behaviour implemented |
| --- | --- | --- | --- |
| Q1 | 7.1, 8.3 | If the origin of a connection pushes and its target pulls in the same step, does the connection move twice? | A resource connection moves at most once per step. The first node in resolution order that moves more than 0 on it wins; a later node skips it, and a skipped connection does not count as operated on for satisfaction. Distribution out of a gate is exempt: a gate's outgoing connection can receive several deliveries in one step. |
| Q2 | 10 | Section 10 says one `flow` event "per connection", but a gate's outgoing connection can receive several deliveries in a step. | One `flow` event per connection per step, carrying the total, placed where the connection first moved. `loss` events are likewise one per gate and type, in order of first loss. |
| Q3 | 5 | What value does a comparison or a logical operator have, given that state holds integers only? | Comparisons and `and`, `or`, `not` give 1 or 0. Non-zero counts as true. A condition holds when it evaluates to non-zero. `and` and `or` short-circuit, so a right operand that is not needed is not evaluated and cannot fault. Comparisons do not chain: `a < b < c` is a parse error. |
| Q4 | 5 | Division by zero is defined for rates only; `%` by zero, and faults in conditions, registers and delay times, are not covered. | `/` and `%` by zero give 0 and emit a `violation` whose `source` is the connection or node that owns the expression, wherever the expression is. `%` takes the sign of the divisor, which is consistent with floor division. |
| Q5 | 5, 9 | Where may the rate-only forms appear, and what if a rate draws twice? The draw key gives one draw per connection per step. | `all` is valid only as an entire rate. A rate holds at most one `dice` or `range`. Rate-only forms anywhere else are a validation error. `dice(n)` with `n < 1`, `range(a, b)` with `b < a`, and `every(n, x)` with `n < 1` give 0 and a `violation`. |
| Q6 | 5 | Which node ids may an expression name? Several words of the language are also valid ids. | Only pool ids, `pool.type`, register ids and `$param` may be named; any other node id in an expression is a validation error. The words `all`, `and`, `or`, `not`, `dice`, `range`, `every`, `min`, `max` and `abs` may not be used as ids. Resource types match `_` or `[a-z][a-z0-9_]*`. |
| Q7 | 4, 8.1 | Is a `set` input visible to the expressions of the step it arrives in? | Yes. `set` actions are applied in phase 1, before rates are evaluated, so the start-of-step state includes them. |
| Q8 | 5, 6.8 | Section 5 says every name reads the start-of-step state; section 6.8 says registers are computed from the committed state. In what order are registers computed when one reads another? | The start-of-step rule covers rates and activator conditions. Registers, assertions and end conditions read the committed state. Computed registers are evaluated in dependency order, ties broken by id, so a register reads another register's new value. A cycle between registers is a validation error. |
| Q9 | 6.6 | The delay's outgoing rate, its activation, pulls from a delay, and delay times below 1 are not defined. | The outgoing connection of a delay must have rate `all`, and every incoming connection must carry the same type. A delay's activation must be `passive` and it cannot be the target of a trigger: it is active only when a unit is due. A delay time below 1 is treated as 1 and emits a `violation`. A node pulling from a delay finds 0 available. |
| Q10 | 6.5 | Gate details: the default distribution, how a random draw maps to a connection, weights summing to 0, percentages summing above 100, an active push gate, gate cycles. | `distribution` is required. A random gate draws `uniform(0, 99)` per unit and walks the outgoing connections in ascending id order by cumulative percentage; a draw at or above the sum is lost. Deterministic weights summing to 0 lose every unit. Percentages summing above 100 emit a `violation` and lose every unit that step. The deterministic position advances for every unit dealt, delivered or lost, and is kept modulo the current cycle length. An active push-mode gate operates on nothing and is not satisfied. All of a gate's resource connections, in and out, carry one type. Triggers out of gates are a validation error (section 13 reserves them), as is `all` on a gate's outgoing rate and a cycle made only of gates. |
| Q11 | 8.3 | Section 8.3 gives room and availability for pools, sources, drains and gates only. | Pushing into a converter finds room 0. Pulling from a gate, a converter or a delay finds 0 available. A source as target, a drain as origin, and any resource connection touching a trader, register, end condition or assertion are validation errors. `all` is not valid on a connection whose origin is a source or a converter. |
| Q12 | 6.7, 10 | Trader legs have no connection id, which `flow` events and draw keys need. | Leg `from` and `to` must be pools. Leg rates may use `all` but not `dice` or `range`. `flow` events for legs use `conn` set to `<trader id>[0]` and `<trader id>[1]`. Leg rates are evaluated in phase 3 after the connection rates. A trader takes no resource connections. |
| Q13 | 2 | Which common fields apply to which node kinds? The default `mode` of `pull` contradicts "a source is always push". | Sources are push and drains are pull whatever the default; an explicit contrary `mode` is a validation error. `mode` and `how` apply to pools, gates, sources, drains (fixed `mode`) and delays (`how` only). Converters and traders take neither and always behave as pull-all. Registers, end conditions and assertions take no `activation`, except an interactive register. A resource connection's `rate` has no default. |
| Q14 | 8.2, 9 | What is the group name used in the draw key `order:<group name>`? | Under `mm` and `sorted` the groups are `pull-all`, `pull-any`, `push-all` and `push-any`. The single group under `shuffled` is `all`. |
| Q15 | 10, 11 | Is `diagram_hash` taken over the file as written or as validated, and with or without run parameters? Where do faults raised while computing the initial registers go? | The hash is over the validated diagram with defaults filled in, so writing out a default does not change it, and without run-parameter overrides; the header's `params` carries the effective parameters. Faults while computing the initial registers are `violation` events with step -1, written before the initial `state` event. |
| Q16 | 11 | Which seeds do successive runs use when a runner is asked for several runs? | Run `i` (from 0) uses seed `seed + i`. |
| Q17 | 4 | What happens on an invalid input, or a step on an ended state? | Both are errors raised to the caller, not events: a `click` on a node that is not interactive, a `set` on a register that is not interactive, an unknown id, or a call to `step()` with `ended` true. |
| Q18 | 3 | Which nodes appear in `amounts`, and how are zero amounts and delay queues written? | `amounts` holds pools only, every pool, and omits types whose amount is 0. A delay queue is a list of `[due_step, amount]` pairs in arrival order. |
| Q19 | 7.3 | What does a fault in an activator condition do? | The condition evaluates to 0, so the target is disabled, and a `violation` names the activator connection. |
| Q20 | 5 | Operator precedence is not stated, including whether unary minus binds tighter than `/`. | From loosest to tightest: `or`; `and`; `not`; comparison; `+` and `-`; `*`, `/` and `%`; unary `-`. Binary operators group from the left, so `2 - 3 - 4` is -5 and `-7 / 2` is `(-7) / 2`, which is -4. Raised by the conformance case author. |

Raised on 28 November 2026, while writing section 16 after the sign-off of D9 to D20. The owner chose the alternative for D11, D13 and D18 from a one-line description; these entries record the detail filled in. Signed off by the owner, as written, on 29 November 2026.

| Id | Section | Question | Conservative behaviour implemented |
| --- | --- | --- | --- |
| Q21 | 16.5 | D11 lets a filter read attributes, with text. What values does text take, and how do enum values compare? | Text literals are written in single quotes, with no escapes and at most 200 characters. Enum and string attributes are text. `==` and `!=` compare two texts exactly. `<`, `<=`, `>` and `>=` are allowed between an enum attribute and a literal, and compare positions in the declared `values`. A literal compared with an enum attribute must be one of its values. Every other use of text, and a filter whose result is text, is a validation error. Strings are not ordered in filters. |
| Q22 | 16.5 | When is a filter evaluated, and what does a fault in it do? | In phase 3, after the rates: once for each item of the connection's type that its origin holds at the start of the step, on start-of-step attributes and state, whether or not the connection is operated on. A fault gives 0 for that operation (Q4). A connection emits at most one `violation` for its filter per step, however many items fault. |
| Q23 | 16.5, 16.7 | Where may `@name` and text literals appear? | Only in a `filter`. Rates, `set` values, conditions, registers and delay times cannot read an item; `@name` or a text literal there is a validation error. D14 keeps `set` values per connection. |
| Q24 | 16.8 | D13 keeps identity through "a one-to-one converter". What makes a converter one-to-one? | Its shape: among its connections of item types there is exactly one incoming and exactly one outgoing, and each has the literal rate `1`. Fungible connections do not count. No field switches this off; a converter of any other shape destroys and creates. |
| Q25 | 16.8 | Which attributes survive when a one-to-one converter changes an item's type? | An attribute is kept when the new type declares the same name with the same attribute type and, for an enum, the value is one the new type declares. Other attributes of the new type take their defaults, attributes the new type lacks are dropped, and the outgoing connection's `set` is applied last. The outgoing `flow` event carries the item's full new attributes. |
| Q26 | 16.11 | D18 puts every item's position in every state event. What exactly is listed, and when? | `held` (pool, type, ids in pool order) and `queued` (delay, ids in queue order), in every `state` event of a tracked run of a diagram that declares an item type. Attributes are listed in the initial `state` event only; later values follow from `set` on `flow` events. A recording grows by about one id per item per step. |
| Q27 | 16.6 | Under `how: all`, is the number requested by a rate of `all` fixed before or after earlier connections of the same node take their items? | Before: every connection's `requested` is fixed first, as in 8.3, and the greedy check follows. Two rates of `all` over the same items therefore move nothing unless there are none. |
| Q28 | 8.3, 16.3 | In what order does a firing node go through its own connections? Under `any`, an earlier connection can leave less for a later one that shares its origin or its target, and with items the order decides the order of arrival. | Ascending connection id. A converter takes its incoming connections before its outgoing ones, and a trader leg 0 before leg 1. This is what the 0.1 engine already did. Raised by the conformance case author. |

Raised on 13 December 2026, for iteration 4.6 (parties, cause and influence, `docs/BUILD_PLAN.md` section 10). They follow the form used for D9 to D20, a proposal with one alternative each. Nothing is implemented, and no code carries their mark.

Signed off by the owner on 13 December 2026, with the proposed behaviour in each case: Q29 to Q36 and Q39 to Q41. For these the fourth column is the behaviour to build, and changing it needs the owner's agreement. Q40 is signed off as a rule; the units it names are fixed in iteration 4.2. Q41 changes the dependency direction, which is recorded in `CLAUDE.md`.

On Q32 the owner chose the box: a contract, or a market, is a component instance. On Q36 the owner's reason is that a simulation must be able to show a rule changing while it runs; the held register is the mechanism, and its timing and conflicts are Q37.

Q37 and Q38 were signed off later the same day, as revised by the influence study. "new" in the second column means a section not written yet: those of 4.3, 4.6 and 4.7 come after section 17, which is reserved for 4.2 (units and conservation, the owner's order of 13 December 2026).

| Id | Concerns | Question | Proposed behaviour (nothing implemented) | Alternative |
| --- | --- | --- | --- | --- |
| Q29 | 2 | How is a party declared, and which nodes can have one? | The diagram gains an optional `parties` list of `{"id", "label"}`, with ids in the one id namespace of section 2. A pool, source, drain, converter, gate or delay may carry `party`, naming one of them. A trader has none: each leg is read from the parties of its two pools. A node with no `party` is unowned, and reports write it as `~`. Naming an undeclared party is a validation error. | A free-text `owner` label with no declaration. Or parties as a node kind, so that a party can be drawn and connected. |
| Q30 | 4, 8, 10 | Does a party change what `step()` does, and what happens to existing diagrams and recordings? | No. A party is read only by validation, the analyses and the editor; two diagrams that differ only in parties give the same events apart from the header's `diagram_hash`. The schema version rises. A diagram that declares no parties behaves and hashes as before, and its recordings still verify (D19). | The engine enforces ownership: a node may pull only from pools of its own party unless a connection is marked as a transfer. That would make a party an access rule inside `step()`. |
| Q31 | 3, 16 | A token has many holders. How is a balance per holder written, and who owns an item? | One pool per holder, written once as a component and instantiated per party (4.3). No pool keyed by party. An item is owned by the party of the pool or delay that holds it, so a transfer of ownership is a flow, and every transfer is already a `flow` event that names the item. | A pool whose amounts are keyed by party as well as by type. Or an `owner` attribute on the item, changed by `set`, so that ownership can change without the item moving. |
| Q32 | 13 (components) | What is a contract? | A component instance (4.3): the contract of a node is the instance its id is namespaced under, and a node at the top level belongs to no contract. No `contract` field. "Through this contract" then means the flows on connections that cross the instance's ports. | A `contract` label on nodes, independent of components, so that the question can be answered before 4.3 and for diagrams drawn flat. |
| Q33 | new | Custody: when a holder's tokens sit in a contract's pool, staked or in escrow, whose are they? | Party and contract are separate axes and both are reported. The pool's `party` is the party with the claim on its contents, as the modeller declares it: a stake pool inside a staking contract keeps the staker as its party, and a treasury names the treasury. A contract is not a party unless the modeller declares one for it. | Custody moves ownership: whatever a contract holds belongs to the contract's party, and the holder's claim is a separate receipt token that the modeller must draw. |
| Q34 | 10 | What does a `flow` event say about why it happened? | Under the new schema version, `flow` and `loss` events gain `cause`: `{"node": <the node that fired>, "why": "automatic" \| "start" \| "click" \| "trigger", "by": [<trigger connection ids, ascending>]}`, with `by` present only for `trigger`. Activators are not listed: which ones held follows from the diagram and the previous `state` event. Where one event totals several deliveries (Q2), the cause is that of the first. All three backends must emit the same causes. Counted and tracked runs carry the same causes. | No change to the trace: derive causes afterwards by replaying the recording. Or record more: the activators that permitted the firing and the register values the rate read. |
| Q35 | 4, 10 | Who made an input, and is that checked? | A `click` or `set` input may carry `party`. It is written to the trace as a new `input` event, ordered before the flows of its step, and copied into the `cause` of what it fires. The engine does not check that the party may act: permission is drawn with activators, as every other rule is. An input without `party` is recorded with none. | An interactive node declares `allowed`, a list of parties, and an input from any other party is an error (Q17). This is `onlyOwner` in the engine rather than in the diagram. |
| Q36 | 6.8, 7.2 | How does a rule change during a run, for example a vote that changes a fee, without a policy node? | A third form of register, `held`: it has `initial` and keeps its value from step to step. A trigger connection into a held register carries `value`, an ordinary expression (section 5). When the trigger takes effect the register is set to that value. The value is an expression over state and never a callable, which is the line between this and a policy node. The same form takes a snapshot, for example of a balance when a proposal opens. A trigger into any other kind of register stays a validation error, and a held register takes no `set` input. | Wait for policy nodes. Until then a parameter changes only through a `set` input from outside the run (today's behaviour), with the vote scripted by whoever supplies the inputs. |
| Q37 | 8.1, 6.8 | When does a held register change, and what if two triggers set it in one step? | The trigger's origin fires satisfied in step `t`; the register is set in the post phase of step `t`, after commit and before the computed registers, from the committed state of step `t`; the new value is visible to expressions from step `t + 1`. This is the timing of a pool that the same step fills, so a rule kept in a register and the same rule kept in a pool change in the same step (the influence study, finding 6). It departs from D1 for this one use: a trigger into a node still takes effect in the next step. If several triggers into one register take effect in the same step, none is applied, the value is kept, and a `violation` names the register. A fault in `value` keeps the old value and emits a `violation` naming the trigger (Q4). A `register` event records each change: `step`, `register`, `value`, `conn`. Revised by the influence study and signed off on 13 December 2026; the draft applied the value one step later. | As first drafted: set in the post phase of step `t + 1`, visible from `t + 2`, following D1 exactly. |
| Q38 | new | What exactly is the influence graph, and what does "can influence" mean? | A directed graph computed from the validated diagram alone. Vertices: nodes, connections, parameters and parties. Edges, each with a kind: `moves` (origin to connection, connection to target); `fires` (a node that can be active, meaning not passive or the target of a trigger or a delay, to each connection it operates); `rates` (every name a rate, filter or delay time reads, to its connection or node); `permits` (every name an activator's condition reads, to its target); `calls` (a trigger's origin to its target); `computes` (every name a register, end condition or assertion reads, to it); `sets` (a trigger's origin, and every name its `value` reads, to a held register); `acts` (from each party that may call an interactive node, Q58, to it); `governs` (from the holder of an authority, Q43, to the nodes it covers); and, for competition over a balance, `drains` (a connection to the pool or delay it takes from), `together` (between the connections one node moves all-or-nothing, from any of them that can fall short) and `room` (a pool with a limit to the connections that fill it). `holds` (a party to its nodes) labels ownership and is not followed. A vertex can influence a flow when a path leads from it to the connection. Two answers are reported apart: direct influence, by paths without `drains`, `together` and `room`, which says who can change a rule or a permission; and influence through competition, by all paths. Only the second is sound. Both over-approximate: they say what could matter, not what does or by how much, and every output says so. Revised by the influence study, which found that the draft missed influence through competition and gave every party an edge to every interactive node; signed off on 13 December 2026. | Q38 as first drafted: no competition edges, `fires` from every node, and `acts` from every party to every interactive node. |
| Q39 | 10 | How does the flow matrix attribute a movement? | From a trace and its diagram. For each `flow` event the amount is added to the cell (party of `from`, party of `to`, type). A source as origin counts as minted by its party and a drain as target as burned by its party; `loss` events count as burned at the gate's party. A converter's inputs are burned and its outputs minted, unless it is one-to-one (Q24), where the item passes through. A gate or delay in the middle is a stop of its own party, not skipped. Unowned is `~`. Movements within one party are on the diagonal. Amounts are never added across types. For every type, opening holdings plus minted minus burned equals closing holdings (section 8.6), and the analysis checks it. Amended on 13 December 2026, by Claude under the owner's delegation of that day, after the influence study (finding 9): a converter with exactly one incoming connection, all of whose connections carry the same fungible type, passes amounts through. Each output's amount is moved from the party of the input's origin to the party of the output's target; if the outputs total less than the input, the difference is burned at the converter's party, and if more, the excess is minted there. So a payment split by a contract function counts as a transfer, not as a burn and a mint. Any other converter is as above. | Follow each unit from pool to pool, skipping gates, delays and one-to-one converters, so that the matrix shows only holder to holder. With items this is exact; with amounts it needs an assumption about which units left a pool first. |
| Q40 | 13 (units) | Value is not amount. How are different resource types compared? | They are not, by default: the matrix is per type. A valuation is given to the analysis, not written into `step()`: a map from type to an expression that gives the price of one unit in a named unit of account, as an integer, evaluated on the `state` event before each flow. Types without a price stay out of the valued matrix and are listed. Units come from iteration 4.2. The valued matrix prints its price map, as the PLAN's first risk asks. | A `price` expression on the resource type in the diagram, so that the valuation is part of the model, is hashed with it and appears in the recording. |
| Q41 | architecture | Where do the analyses live, and what form do their results take? | A new core module, `mekhane.analysis`, of pure functions with no dependency beyond the core. The dependency direction becomes `schema <- semantics <- trace <- analysis <- runners <- cli`. Results are canonical JSON with integers only; a share is written as a numerator and a denominator. Each analysis has conformance cases with expected values worked out by hand, and a `mekhane` subcommand. This changes architecture rule 2 of `CLAUDE.md`, so it needs the owner's agreement. | A separate package outside the core, as the adapters are, which may then use floats and pandas. The core's rules stay as they are, but two implementations of the engine's own vocabulary could drift. |

Raised on 13 December 2026, after the owner asked for chain profiles for EVM, Solana and Sui in this repository. Signed off by the owner as proposed on the same day; nothing is implemented.

| Id | Concerns | Question | Proposed behaviour (nothing implemented) | Alternative |
| --- | --- | --- | --- | --- |
| Q42 | new | What is a chain profile, and does the engine behave differently per chain? | A profile is data and checks, never engine behaviour: `step()` knows no chain. A profile is (a) a set of component types (4.3) for the chain's own building blocks, such as a token, a holder's balance, a role or capability, an authority; (b) written conventions for drawing balances, permissions and custody on that chain; (c) checks, reported as warnings and never as validation errors. A diagram may name one in an optional `profile` field, which changes nothing but which checks run. The first three are EVM, Solana and Sui, kept in this repository under the engine's licence (the owner's decision, 13 December 2026). They are written from each chain's public documentation; no contract code is copied. | Chain-specific node kinds or a per-chain mode of `step()`, so that, for example, an EVM diagram and a Sui diagram resolve differently. |
| Q43 | 13 (components), Q38 | Who can replace or administer a contract, given that a diagram cannot change during a run? | A component instance may carry `authorities`: a list of `{"kind": "upgrade" \| "admin" \| "mint" \| "freeze" \| "pause", "held_by": <a pool, or an item type whose holder has the power>}`. It has no effect on `step()`. The influence graph adds a `governs` edge from the holder to every node of the instance for `upgrade`, and to the nodes the profile names for the other kinds. A run does not replace a contract; a pause or a changed parameter is drawn with activators and held registers as usual. | Model the upgrade itself: a component instance has several versions and a trigger switches between them during a run. That makes the diagram mutable and changes `step()`. |
| Q44 | 4, 7.2 | What does one step stand for on a chain, and can several calls be atomic within it? | A diagram may carry `step_means`, a label for reports only: `transaction`, `block`, `epoch` or a duration. D1 stands: a trigger takes effect in the next step. The only atomic bundles are those the engine already has, the trader and the converter. A sequence of calls that a chain runs atomically in one transaction, such as a flash loan, is outside the model, as are fees for execution, the ordering of transactions and parallel execution; each profile says so. | An atomic group: nodes marked as one transaction fire in a stated order within one step, each seeing the result of the one before, and all are undone if one fails. This reopens D1 and section 8. |
| Q45 | 7.3, Q35 | Delegated spending: an EVM allowance or a Solana delegate lets one party move another's tokens. How is it drawn? | By convention, with no new feature. The allowance is a pool or held register belonging to the owner; the spender's pulling node has an activator that reads it and a rate capped by it. The influence graph then shows the spender's power as `permits`, the cause names the spender's node, and the flow matrix counts the movement from the owner's party. Each profile supplies the component. | A field `on_behalf_of` on inputs and connections, so that the engine records and can check delegation itself. |

Raised on 13 December 2026, for iteration 4.7 (policy nodes, `docs/BUILD_PLAN.md` section 10), which the owner asked for on that day. Signed off by the owner on the same day, Q57 as revised by the influence study; nothing is implemented.

| Id | Concerns | Question | Proposed behaviour (nothing implemented) | Alternative |
| --- | --- | --- | --- | --- |
| Q46 | 4, 13 | Where does a policy run, given that `step()` is pure? | Outside `step()`, in the runner. Before each step the runner gives every policy its observation of the start-of-step state and collects the inputs it returns; those inputs, with any from a person or a script, are then passed to `step()` as today. `step()` does not change and never calls a policy. This is the reading section 13 already gives: a policy produces inputs. | A node kind evaluated inside `step()`, which would let a policy act in the middle of a step but ends purity (architecture rule 1). |
| Q47 | 2 | How does a diagram declare an actor? | A new node kind, `policy`: `{"id", "kind": "policy", "party", "policy": <a registered name>, "params": {...}, "observes": [<pool and register ids>], "acts_on": [<interactive nodes and interactive registers>]}`. It holds no resources and takes no connections. `params` values are integers or text, and an integer may be given as `$param` so that a sweep can vary behaviour. Every id in `acts_on` must be interactive. Running a diagram whose named policy is not installed is an error, never a silent run without it. The schema version rises; a diagram without policy nodes behaves and hashes as before (D19). | The diagram knows nothing of actors: policies are handed to the runner at run time and may click anything interactive. Simpler, but the diagram no longer says who can do what, and the influence graph cannot see the actors. |
| Q48 | 3 | What may a policy see? | Only what `observes` names: those pools' amounts and items and those registers' values, on the start-of-step state, with the step number and its own `params`. It cannot read the diagram, other policies' memory or the seed. An actor with partial or late information is then drawn by what it observes; a register that lags another gives stale information. | Every policy sees the whole state. Easier to write, but every actor is then perfectly informed and the influence graph shows every actor depending on everything. |
| Q49 | 3 | May a policy remember? | Yes, inside the state. A policy returns its inputs and a new memory, which the runner stores in `state.policies.<id>` and hands back at the next step. Memory is JSON with integers and text only, no floats, and has a size limit to be fixed. A run can therefore be stopped, saved and resumed, and two runs with the same seed still match. | Memory kept in the policy object, outside the state. Natural for Mesa agents, but a saved state no longer holds the whole run. |
| Q50 | 9, 10 | How is a run with policies reproducible, and what of a policy that cannot be, such as a language model or a person? | A policy is handed a draw function bound to `(seed, step, "policy:<id>:<k>")` as in section 9, and may use no other randomness and no clock. A policy that keeps to this is `reproducible`, and the run gives a byte-identical trace as always. A policy may instead declare itself not reproducible; the header then says so. In both cases every input is in the trace as an `input` event (Q35) with `policy` naming the node, so a recording replays and verifies from its inputs without calling any policy. The header lists each policy's name, version and parameters, since they are assumptions of the run. | Admit reproducible policies only. Recordings stay simpler, but agents driven by a language model, and people playing a role in a workshop, are excluded. |
| Q51 | 4, 8.1 | In what order do policies act, and what if their actions collide? | Simultaneously: every policy sees the same start-of-step state, and none sees another's action of the same step. They are called in ascending id order and their inputs are joined in that order. Several clicks on one node fire it once, and the cause lists every party. Several `set` actions on one register in one step are not applied, and a `violation` names the register, as in Q37. A policy that returns an input outside its `acts_on` is an error raised to the caller (Q17). With one pool per holder (Q31) each actor has its own nodes, so collisions are rare by construction. | In turn: policies act one after another in an order drawn from the seed each step, each seeing the state after the one before. Closer to a queue of transactions, but one step then contains several, which reopens section 8. |
| Q52 | 4 | What can an actor do beyond a click: an amount, a choice of item? | Nothing new in this iteration. An actor sets an interactive register, such as how much to sell, and clicks the node whose rate reads it; Q7 makes the value visible in the same step. Choosing a particular item stays reserved (16.17). | A `click` that carries an `amount`, capping what the node moves this step. Or the reserved input that names items. |
| Q53 | 9 | Actors who are noisy, slow, mistaken or not rational: how are they modelled? | With a small set of standard policies and wrappers in the core, all pure and integer. Policies: `scripted` (a list of actions by step), `random` (each allowed action with a probability in parts per 10,000), `threshold` (act when an observed value crosses a level). Wrappers around any policy: `noise` (with a given probability, replace the action by a random allowed one), `inertia` (with a given probability, do nothing), `lag` (act on the observation of `k` steps ago), `herd` (with a given probability, copy the commonest action observed in others' pools, read from state and not from their policies). The probabilities are parameters, so a sweep can run from fully rational to fully erratic. Anything richer is an outside policy (Q54). | Inside the diagram instead: allow `dice` and `range` in activator conditions, so that an automatic node fires with a probability. No policy is needed for simple noise, but Q5's rule of one draw per rate has to be widened. |
| Q54 | 13, architecture | How do outside frameworks plug in, and do the backends agree? | The core defines a `Policy` protocol in `mekhane.hooks` and the entry-point group `mekhane.policies`, which `docs/PLAN.md` already names as a hook group. Wrappers for Mesa agents, for language-model agents and for a person at the editor are separate packages with their own environments; the core imports none of them. A language-model policy is never `reproducible`, and what leaves the machine in its prompts is the modeller's responsibility and is stated by the package. The native runner, radCAD and cadCAD call policies at the same point and give the same events for reproducible policies. The standard policies of Q53 sit in the core at the runners' level, which is to confirm against architecture rule 2. | Standard policies only, with no entry-point group yet, until a first outside agent is actually needed (architecture rule 8). |
| Q55 | Q34, Q38 | How do actors appear in the cause of an event and in the influence graph? | A flow fired by a policy's click has `why: "click"` and names the policy node and its party in its cause. The influence graph gains two edge kinds: `observes` (each observed pool or register, to the policy) and `acts` (the policy, to each node in `acts_on`), replacing the blanket `acts` edge of Q38 for diagrams that declare policies. Influence can then pass through behaviour: a price register, to the holder who watches it, to the sale that holder can make. The graph says the actor could respond, not how. | Leave actors out of the static graph and read their influence only from recordings. |
| Q56 | 13 (components) | A population: hundreds of holders of the same kind. | One policy node per actor, inside the holder component that 4.3 instantiates per party, with behaviour varied through `params`. No population node. The cost in nodes is measured before anything is optimised. | A population policy that acts for many parties at once, or a pool keyed by holder (Q31's alternative), for models too large to draw one by one. |
| Q57 | 11, Q41 | How are scenarios compared when goals conflict, so that a compromise is an informed choice? | A diagram may declare `outcomes`: a list of `{"register", "better": "higher" \| "lower", "label"}`. A sweep separates design parameters, which the researcher chooses, from behaviour parameters, which describe the actors and are assumed (a parameter is marked `"role": "design" \| "behaviour"` in the sweep, not in the diagram). For each behaviour setting, `mekhane.analysis` reports each outcome per design, its spread across seeds as integer quantiles (lowest, median, highest), and the designs that no other design beats on every outcome's median. It then shows how that set changes across behaviour settings. It gives no weights and no single score: the choice between the remaining designs stays with the researcher, and the report lists the behaviours assumed. Revised by the influence study, which found that the unbeaten designs change with the behaviour assumed; signed off on 13 December 2026. | A weighted score per run, with weights declared in the diagram, and one best setting reported. |

Raised on 13 December 2026 by the influence study (`docs/studies/influence-graph.md`), and signed off by the owner as proposed on the same day; nothing implemented. The rows of Q37, Q38 and Q57 above carry the study's revisions, and Q39 its amendment.

| Id | Concerns | Question | Proposed behaviour (nothing implemented) | Alternative |
| --- | --- | --- | --- | --- |
| Q58 | Q29, Q38 | Who may call a node? Q29 gives a node one party, its owner, but a contract function belongs to one party and is called by others. | An interactive node may carry `callers`, a list of parties. It is descriptive: the engine does not check it (Q35), and it is read by the influence graph, whose `acts` edges run from a node's callers, or from its own party when none are given. A policy node's `acts_on` (Q47) says the same thing from the actor's side; validation requires the two to agree where both are present. | No field. Until policy nodes exist the graph assumes that a node is called by its own party, and a function called by others is drawn inside the caller's box. |
| Q59 | 13 (components), 5 | How are the ids of nodes inside a component instance written, given that `p.wood` already means pool `p`'s amount of type `wood`? | With a dot, as the plan writes them: a flattened id is the instance path and the node id joined by `.`, such as `a.storage` or `site.a.storage`. A dotted name in an expression is resolved from the left: while a segment names an instance, the path continues; the next segment must name a node; at most one segment may follow, and it names a type. Instance ids share the id namespace of section 2 with nodes, so `a.b` is never both an instance path and a pool with a type, and the reading is fixed by the diagram, not by guessing. Inside a component type, names are written relative to the type and prefixed when flattened. Created item ids (D15) and draw keys (section 9) take the flattened ids unchanged; neither uses a dot as a separator. The id pattern for flattened ids becomes `[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*`; ids written by hand keep the old pattern. Settled by Claude under the owner's delegation, 13 December 2026, for the semantics of iteration 4.3. | Another separator that expressions do not use, such as `__` (valid in ids today, so a diagram written by hand could clash) or `:` (which section 9 uses inside draw keys). |

## 16. Items (schema 0.2)

Schema 0.1 counts resources. A pool holds 12 beams and nothing tells one beam from another. Schema 0.2 adds **items**: resources that keep an identity and attributes as they move, so that one beam can be followed from the building it leaves to the building it joins. Everything in sections 1 to 15 still holds; this section says what changes for resource types declared as item types.

A 0.1 diagram runs on this engine exactly as before: the same events and the same state, so its trace differs only in the header's `engine_version`. A recording made by an older engine verifies when everything but that field matches, and the difference is reported. `[DECISION D19]`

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

- A type that is not declared is **fungible** and behaves as in 0.1. A type may be declared `{"kind": "fungible"}` to say so.
- An item type lists its attributes. Attribute names match `[a-z][a-z0-9_]*`.
- Attribute types: `int` (any integer), `enum` (one of the declared `values`, each matching `[a-z][a-z0-9_]*`, at least one, none repeated), `string` (at most 200 characters).
- Every attribute has a default: the declared `default`, otherwise 0, the first enum value, or the empty string. `[DECISION D20]` So every item always has a value for every attribute of its type.

### 16.2 Items

An item is a record with an id, a type and its attributes:

```json
{"id": "2O2Fr$t4X7Zf8NOew3FLOH", "type": "beam", "attrs": {"grade": "a", "storey": 2, "ifc_type": "IfcBeam"}}
```

- Ids given in a diagram match `[A-Za-z0-9_$.-]{1,64}`, which admits IFC GlobalIds, and are unique across the whole diagram, whatever the type.
- Ids the engine creates contain `~`, which a diagram's ids cannot, so the two never collide (16.8).
- An id is never used twice in a run, even after its item is destroyed.
- An item's type changes only in a one-to-one converter (16.8).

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
- `held` gives, for each pool and item type, the ids it holds **in pool order**. Pools that hold no items, and types of which a pool holds none, are left out.
- `amounts` still holds the count, so `amounts[p][t]` always equals the length of `held[p][t]`. Names in expressions, capacity and charts therefore work as in 0.1.
- A delay queue entry for an item type is `[due_step, amount, [ids]]`, the ids in arrival order.

**Pool order.** The initial order is ascending id, compared as strings (section 2). Items that arrive are appended at commit, in the order they were claimed during resolution. `[DECISION D9]`

### 16.4 Initial contents

A pool's `initial` for an item type is a list of items, or a count:

```json
"initial": {"beam": [{"id": "b1", "attrs": {"grade": "a", "storey": 1}}, {"id": "b2", "attrs": {"storey": 2}}]}
"initial": {"beam": 3}
```

Attributes left out take their defaults. A count `n` makes `n` items with default attributes and ids `<pool id>~<type>~<k>`, `k` from 0. `[DECISION D15]` The order of the list in the file has no effect: the pool starts in ascending id order either way, so `yard~beam~10` comes before `yard~beam~2`.

### 16.5 Choosing which items move: `filter` and `order`

A resource connection **whose origin is a pool**, and a trader leg, may say which items it takes and in what order. `[DECISION D16]`

```json
{"id": "sell", "kind": "resource", "from": "graded", "to": "sold", "type": "beam", "rate": "1",
 "filter": "@grade <= 'b' and @storey >= 1 and @storey <= $top",
 "order":  [{"by": "storey", "dir": "desc"}]}
```

**`filter`** is an expression (section 5), evaluated for one item at a time. The item matches when the result is not 0. `[DECISION D11]` Inside a filter, and nowhere else, the language has two more forms:

- `@name`: the value of attribute `name` of the item being considered. The connection's type must declare it.
- A text literal in single quotes: `'IfcBeam'`. Any characters except `'`, at most 200 of them; there are no escapes.

A filter therefore handles two kinds of value: integers and text. An `int` attribute is an integer. An `enum` or `string` attribute is text. Every form has its kind fixed when the diagram is loaded:

| Form | Allowed when | Result |
| --- | --- | --- |
| `x == y`, `x != y` | both are integers, or both are text | 1 or 0; two texts are equal when they are the same characters |
| `x < y`, `x <= y`, `x > y`, `x >= y` | both are integers; or one side is an enum attribute and the other a text literal | 1 or 0; an enum compares by the position of the value in its declared `values`, so with `["a", "b", "c", "d"]`, `@grade <= 'b'` holds for `a` and `b` |
| arithmetic, unary `-`, `not`, `and`, `or`, `min`, `max`, `abs` | every operand is an integer | as in section 5 |

- A text literal compared with an enum attribute must be one of that attribute's declared values.
- The filter as a whole must be an integer.
- Anything else done with text is rejected when the diagram is loaded: ordering two attributes, ordering a string attribute, comparing text with an integer, arithmetic on text.
- A filter may also read pool amounts, registers and parameters, as any condition does. Rate-only forms are not allowed.

Filters are evaluated in phase 3, after the rates: for each connection with a filter in ascending id order, once for each item of its type that its origin holds at the start of the step, and then likewise for trader legs. They read the item's start-of-step attributes and the start-of-step state. A fault gives 0 for that operation (Q4). However many items fault, the connection emits one `violation` for its filter in the step; a trader leg's names the trader.

**`order`** is a list of `{"by": <attribute>, "dir": "asc" | "desc"}`; `dir` defaults to `asc`. Integers order by value, enums by their position in `values`, strings by code point.

**Candidates.** At any moment in resolution, a connection's candidates are the items of its type that its origin held at the start of the step, that match its filter, and that no claim has taken yet in this step. They are taken in pool order, or, with `order`, sorted by its keys with ties left in pool order. `[DECISION D10]`

For an item type, **`available` is the number of candidates**, and a connection that moves `n` items moves its first `n` candidates. With that reading, 8.3 applies as written: `any` moves `min(requested, available, room)`, and the rate `all` requests every candidate.

### 16.6 `all` with items

For a node with `how: all`, and for a converter or a trader, each connection's `requested` is fixed first, as in 8.3. The connections that take items from pools are then gone through in ascending id order (a trader's legs in the order 0, 1). Each takes its first `requested` candidates among the items not already taken by an earlier connection of the same node. If any connection cannot take its full number, or a target lacks room for the combined total (8.3), nothing moves. `[DECISION D12]`

This is a greedy check. When two filters overlap, it can refuse a move that a cleverer assignment would allow. For fungible types, and for item types without filters, it equals the combined-total check of 8.3.

### 16.7 Changing attributes: `set`

A resource connection or trader leg of an item type may set attributes of the items that move along it:

```json
{"id": "to_a", "kind": "resource", "from": "grader", "to": "graded", "type": "beam", "rate": "1",
 "set": {"grade": "a"}}
```

- An enum or string attribute is set to a literal, written as a plain JSON string: `"a"`, not `"'a'"`. An int attribute is set to an integer expression (no rate-only forms, no `@name`), evaluated once per connection per step in phase 3, after the filters, on the start-of-step state. `[DECISION D14]` A fault gives 0 and a `violation` naming the connection (Q4).
- The values are applied at commit to every item that moved along the connection in the step. An item that passes through gates in one step has the sets applied in the order of its path.
- `set`, and a one-to-one converter's change of type (16.8), are the only ways an item's attributes change.

### 16.8 Creating, destroying and converting items

- **Sources** create items. A connection that creates `n` items in step `t` gives them the ids `<connection id>~<t>~<k>`, `k` from 0 in the order created. `[DECISION D15]` Their attributes are the type's defaults, overridden by the connection's `set`.
- **Drains** destroy the items they receive.
- **A gate that cannot deliver an item** destroys it (D6).
- **Converters** depend on their shape.

**One-to-one converters.** An item keeps its identity across pools, gates and delays, and through a one-to-one converter. `[DECISION D13]` A converter is one-to-one when, among its connections of item types, there is exactly one incoming and exactly one outgoing, and the rate of each is the literal `1`. Connections of fungible types do not count, so a one-to-one converter may also take a fee or give off waste.

When a one-to-one converter converts, the item it takes is not destroyed. It leaves along the outgoing item connection with the same id, and at commit:

1. the incoming connection's `set`, if any, is applied;
2. the item takes the type of the outgoing connection, which may be the type it already had;
3. each attribute of the new type keeps the item's value when the old type declared an attribute of the same name and the same attribute type and, for an enum, the value is one the new type declares; otherwise it takes the new type's default; attributes the new type does not declare are dropped;
4. the outgoing connection's `set` is applied.

**Other converters** destroy the items they consume and create new ones along their outgoing item connections, named and filled in as a source's are.

A converter's incoming connections start at pools, so they may carry `filter` and `order`.

### 16.9 Gates and delays

- A gate routes items one at a time, in the order they entered it, exactly as it routes units (6.5). The deterministic position and the random draw index count items as they counted units.
- A delay releases items in arrival order: queue entries in order, and the ids within an entry in order.

### 16.10 Expressions

A pool id, or `pool.type`, counts items as it counted units. Outside a filter, expressions do not read attributes: sums over a pool's items and counts by attribute are part of iteration 4.2.

### 16.11 Trace

- The header's `schema_version` is the diagram's. For a 0.2 diagram the header also carries `"items": "tracked"` or `"counted"` (16.12).
- A `flow` event of an item type gains `items`: the ids moved, in order.
- Where the connection has a `set`, its `flow` event gains `set` with the values applied. Where the connection creates the items, or carries an item out of a one-to-one converter, `set` holds every attribute of the items in their type, defaults and kept values included, so the trace describes them fully.
- A `loss` event of an item type gains `items`.
- Every `state` event gains `held`, as in 16.3, and `queued`: for each delay that holds items, their ids in queue order. `[DECISION D18]`
- The initial `state` event (step -1) also carries `items`, as in 16.3: the full record of every item.

`held` and `queued` are present in every `state` event of a tracked run of a diagram that declares at least one item type, empty or not. In any other run, `state` events are as in section 10.

After step 0 of the first worked example (16.15), the `state` event is:

```json
{"kind":"state","step":0,"amounts":{"graded":{"beam":2},"released":{"beam":2},"sold":{}},"registers":{},
 "held":{"graded":{"beam":["b2","b3"]},"released":{"beam":["b1","b4"]}},"queued":{}}
```

So every `state` event says where every item is. An item's attributes at any step follow from the initial `state` event and the `set` values of the `flow` events that name it up to that step. Within a step, an item's sets apply in the order of its path, from the connection that leaves the node holding it, through any gates, to where it comes to rest. That is not always the order of the events, because a `flow` event stands where its connection first moved (Q2).

### 16.12 Counted mode

A diagram field `"items"` is `"tracked"` (the default) or `"counted"`; a run may override it. In counted mode every item type behaves as a fungible type: an initial list counts as its length, `order` and `set` are ignored, events carry no `items`, `set`, `held` or `queued`, and a one-to-one converter converts counts like any other.

A diagram with a `filter` anywhere is rejected in counted mode. `[DECISION D17]` In return there is a guarantee: for the same seed and inputs, a diagram gives the same amounts and registers at every step in both modes. Counted mode is for large sweeps where identities are not needed.

### 16.13 Validation

Rejected when the diagram is loaded:

- `types`, `filter`, `order`, `set`, an initial item list, or the `items` field in a diagram whose `schema_version` is `0.1`;
- a type declaration that does not fit 16.1: attributes on a fungible type, an attribute type other than `int`, `enum` or `string`, an enum without values or with a repeated value, a default of the wrong kind or not among the enum's values;
- `filter` or `order` on a connection whose origin is not a pool, or on a fungible type;
- `set` on a fungible type;
- in `order` or `set`: an attribute the type does not declare;
- in `set`: an enum value that is not declared, a string of more than 200 characters, an integer expression with a rate-only form;
- in a `filter`: `@name` for an attribute the type does not declare, a rate-only form, a use of text that 16.5 does not allow, a literal compared with an enum attribute that is not one of its values, a result that is text;
- `@name` or a text literal anywhere outside a `filter`;
- an initial item list for a fungible type; a duplicate item id; an id that does not match 16.2; an attribute the type does not declare; an attribute value of the wrong kind;
- a `filter` in a diagram run in counted mode.

### 16.14 Conservation

8.6 holds for item types as counts; a one-to-one converter counts as destroying one of the incoming type and creating one of the outgoing type. In addition, identity is conserved:

- at the end of every step, each live item is in exactly one pool list or one delay queue entry;
- an id that appears for the first time after the initial state appears in a `flow` out of a source or a converter;
- an id named by the `flow` into a one-to-one converter and by the `flow` out of it in the same step is one item, and stays live;
- an id that stops being live appears in exactly one `flow` into a drain, one `flow` into a converter that does not carry it out again, or one `loss`.

### 16.15 Worked examples

**Grading.** Four beams are released from a building, graded two at a time from the top storey down, and the grade A beams are sold one per step. Resolution is `sorted`.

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
     "filter": "@grade == 'a'"}
  ]
}
```

The initial order of `released` is b1, b2, b3, b4 (16.3). Each step, `sold` pulls first (pull-any), then `released` pushes (push-any).

| Step | `sell` takes | `inspect` takes, in order | Gate deals | `released` after | `graded` after, in pool order | `sold` after |
| --- | --- | --- | --- | --- | --- | --- |
| start | | | | b1, b2, b3, b4 | | |
| 0 | nothing: `graded` is empty | b2, b3 (storey 2 first) | b2 by `to_a`, b3 by `to_b` | b1, b4 | b2 (a), b3 (b) | |
| 1 | b2, the only grade a | b1, b4 (tie on storey, so pool order) | b1 by `to_a`, b4 by `to_b` | | b3 (b), b1 (a), b4 (b) | b2 |
| 2 | b1 | nothing left | | | b3 (b), b4 (b) | b2, b1 |
| 3 | nothing: no grade a | nothing left | | | b3 (b), b4 (b) | b2, b1 |

Points the example fixes:

- In step 0, `sell` finds nothing although b2 is graded in the same step: filters read start-of-step attributes, and arrivals are locked until commit (8.4).
- The gate's weights of 1 and 1 deal alternately in ascending connection id, and its position carries across steps (6.5), so b1 goes by `to_a` in step 1.
- In step 1, `graded` keeps b3 and then gains b1 and b4 in the order they were dealt.
- The step 0 events include `{"kind": "flow", "conn": "inspect", "items": ["b2", "b3"], "amount": 2, ...}` and `{"kind": "flow", "conn": "to_a", "items": ["b2"], "set": {"grade": "a"}, "amount": 1, ...}`, and the `state` event shown in 16.11.

**Tokenising.** One beam per step is turned into a token for a fee of 2. The beam keeps its id.

```json
{
  "schema_version": "0.2", "id": "tokenise", "resolution": "sorted",
  "types": {
    "beam": {"kind": "item", "attributes": {
      "grade": {"type": "enum", "values": ["a", "b", "c"], "default": "c"},
      "storey": {"type": "int"},
      "ifc_type": {"type": "string"}}},
    "token": {"kind": "item", "attributes": {
      "grade": {"type": "enum", "values": ["a", "b"], "default": "b"},
      "mass_kg": {"type": "int"},
      "status": {"type": "enum", "values": ["listed", "sold"]}}}
  },
  "nodes": [
    {"id": "yard", "kind": "pool",
     "initial": {"beam": [{"id": "b1", "attrs": {"grade": "a", "storey": 1, "ifc_type": "IfcBeam"}},
                          {"id": "b2", "attrs": {"grade": "c", "storey": 2, "ifc_type": "IfcBeam"}}]}},
    {"id": "cash", "kind": "pool", "initial": {"_": 5}},
    {"id": "mint", "kind": "converter", "activation": "automatic"},
    {"id": "registry", "kind": "pool"}
  ],
  "connections": [
    {"id": "take", "kind": "resource", "from": "yard", "to": "mint", "type": "beam", "rate": "1"},
    {"id": "fee", "kind": "resource", "from": "cash", "to": "mint", "rate": "2"},
    {"id": "issue", "kind": "resource", "from": "mint", "to": "registry", "type": "token", "rate": "1",
     "set": {"mass_kg": "120"}}
  ]
}
```

`mint` is one-to-one: of its item connections, one comes in (`take`) and one goes out (`issue`), each at the literal rate 1. `fee` is fungible and does not count.

| Step | `mint` | `yard` after | `cash` after | `registry` after, in pool order |
| --- | --- | --- | --- | --- |
| start | | b1, b2 | 5 | |
| 0 | takes b1 and 2 of cash; b1 leaves as a token | b2 | 3 | b1: grade a, mass_kg 120, status listed |
| 1 | takes b2 and 2 of cash; b2 leaves as a token | | 1 | b1, then b2: grade b, mass_kg 120, status listed |
| 2 | nothing: `yard` is empty and `cash` holds 1 | | 1 | b1, b2 |

Points the example fixes:

- b1 keeps `grade` a, because `token` declares an enum `grade` that has the value a. b2's grade c is not a value of `token`'s `grade`, so it takes the default, b.
- `storey` and `ifc_type` are dropped: `token` does not declare them. `mass_kg` starts at its default of 0 and `issue` sets it to 120. `status` takes its default, the first value.
- The step 0 events include `{"kind": "flow", "conn": "take", "type": "beam", "items": ["b1"], "amount": 1, ...}` and `{"kind": "flow", "conn": "issue", "type": "token", "items": ["b1"], "amount": 1, "set": {"grade": "a", "mass_kg": 120, "status": "listed"}, ...}`, and a `state` event with `"held": {"registry": {"token": ["b1"]}, "yard": {"beam": ["b2"]}}`.
- Counted as amounts, step 0 destroys one `beam` and creates one `token` (16.14).

### 16.16 Conformance cases

Written from this text, in `conformance/cases/`, by an author who does not read or run the engine.

| Id | What it pins down |
| --- | --- |
| `item-01` | A passive pool keeps its items and their order; every `state` event lists them |
| `item-02` | A connection moves the first items in pool order; `amount` equals the number of ids |
| `item-03` | Arrivals are appended in claim order; the initial order is by id whatever the file order |
| `item-04` | `order` by an int attribute, descending, with ties in pool order |
| `item-05` | `order` by an enum uses the declared position |
| `item-06` | A filter on an enum takes only matching items; others stay |
| `item-07` | A filter reads a parameter and the start-of-step state beside the item's attributes |
| `item-08` | Two pulling pools compete for the same items: each item moves once |
| `item-09` | `all` with overlapping filters is greedy in connection id order |
| `item-10` | The rate `all` moves every candidate and no other item |
| `item-11` | `set` changes an attribute at commit; a filter in the same step sees the old value |
| `item-12` | The grading example of 16.15, step by step |
| `item-13` | A source creates items with ids `<connection>~<step>~<k>` and attributes from defaults and `set` |
| `item-14` | A drain destroys items; they leave `held`; the flow names them |
| `item-15` | A converter that is not one-to-one destroys its inputs and creates outputs with new ids |
| `item-16` | A gate without room loses the item, and the `loss` names it |
| `item-17` | A random gate routes items with the same draws as units |
| `item-18` | A delay releases items in arrival order; `queued` lists them while they wait |
| `item-19` | A trader swaps named items for a fungible amount, both legs or neither |
| `item-20` | Pool `max` counts items |
| `item-21` | Counted mode gives the same amounts as tracked mode, step by step |
| `item-22` | A 0.1 diagram gives the same events under the 0.2 engine |
| `item-23` | The tokenising example of 16.15: a one-to-one converter keeps the id and changes the type; attributes are kept, defaulted and dropped |
| `item-24` | A one-to-one converter between connections of the same type keeps every attribute, then applies `set` |
| `item-25` | A converter with a rate of 2 on its item connections, or with two item inputs, is not one-to-one |
| `item-26` | A filter orders an enum by declared position: `@grade <= 'b'` |
| `item-27` | A filter compares a string attribute with a text literal, combined with `and`, `or` and `not` |
| `item-28` | A fault in a filter gives 0 and one `violation` for the connection, however many items fault |
| `item-29` | Sets along a path through a gate apply in path order |
| `item-cons-01` | Property test: identity is conserved on generated diagrams |
| `item-invalid-01` onwards | Each rule of 16.13 |

### 16.17 Left for later iterations

- Reading attributes outside filters: sums over a pool's items, counts by attribute, units and mass balance (iteration 4.2).
- Per-item `set` expressions, and provenance from the inputs to the outputs of a converter that is not one-to-one (4.2).
- References from items and nodes to Topologic cells, faces and vertices, and components (4.3).
- Random choice of items; filters on gate outputs; inputs that name an item, such as a participant choosing which beam to release.
- Filling a pool's initial items from an outside system through a `Source` hook (phase 5).
- A way to list positions less often than every step (16.11). `studies/d18` measured the options (`docs/studies/d18-item-positions.md`). The owner chose on 13 December 2026 to keep D18 in the trace and let recordings carry it in a lossless compact form; that is recording format 2 (`docs/BUILD_PLAN.md` section 9), not a change to these semantics.
