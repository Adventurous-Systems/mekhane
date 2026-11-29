# Engine semantics, v0.2

Status: normative. Sections 1 to 15 define schema 0.1 and were signed off by the owner on 28 November 2026, together with decisions D1 to D8 (section 14) and the behaviour chosen for open questions Q1 to Q20 (section 15). Section 16 adds items for schema 0.2; the owner signed off its decisions D9 to D20 on the same day, choosing the alternative for D11, D13 and D18. The detail written for those three alternatives is recorded as open questions Q21 to Q27, and Q28 records the order in which a node goes through its connections; the owner signed off all eight as written on 29 November 2026. Phase 0's reader test, two people predicting five cases from the text alone, is still to be run [CONFIRM].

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
- Policy nodes (callables and agents that produce inputs).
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

Q1 to Q20 were signed off by the owner on 28 November 2026, and Q21 to Q28 on 29 November 2026: the behaviour in their last column is normative. A new entry is provisional until the owner signs it off.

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
- A way to list positions less often than every step (16.11), should recordings of large models need it. `studies/d18` measures the options; the findings are in `docs/studies/d18-item-positions.md`.
