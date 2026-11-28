# Engine semantics, v0.1 (draft)

Status: normative. Signed off by the owner on 28 November 2026, together with decisions D1 to D8 (section 14) and the behaviour chosen for open questions Q1 to Q20 (section 15). Phase 0's reader test, two people predicting five cases from the text alone, is still to be run [CONFIRM].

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

Named here so the schema leaves room; not implemented in v0.1:

- Component types and instances (sub-diagrams with in and out references).
- Instance resources with attributes, and flow filters.
- Units of measure and unit conversion.
- Topology references.
- Policy nodes (callables and agents that produce inputs).
- Gates with trigger outputs, and queues.
- Converters that accumulate partial inputs.
- Fractional rates.

## 14. Decisions

Signed off by the owner on 28 November 2026. The tags `[DECISION Dn]` in the text point here. Changing one now needs the owner's agreement and a matching change to the conformance cases.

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

## 15. Open questions

Sessions add entries here as `Q1`, `Q2`, with the section they concern and the conservative behaviour implemented. Code that depends on an entry is marked `# SEMANTICS-OPEN: Q<n>`.

Q1 to Q20 were signed off by the owner on 28 November 2026: the behaviour in their last column is normative. A new entry is provisional until the owner signs it off.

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
