# Influence study: where governance flows through a token

13 December 2026. Engine 0.2.0. Diagrams, hand-worked tables, code and raw results:
[`studies/influence`](../../studies/influence/README.md).

**Answer.** Reading governance as activators, pools and registers is expressive enough to start
from. A vote that raises a fee, a guarded mint, a capability handed to a DAO, a withheld fee and a
fee that can be gone round were all drawn in schema 0.1 with no new feature, and ran as predicted by
hand. But the influence graph as drafted in Q38 is wrong in two ways: it misses influence that
passes through competition for a balance, and it says that every party can act on everything. A
revised graph missed none of the 112 influences the engine showed and predicted fewer false ones.
Policies beside `step()` (Q46) worked with the public interface as it is. These are recommendations
for the owner; no signed-off question has been changed.

## The question

Iterations 4.6 and 4.7 are meant to answer where value and governance flow through a token and a set
of contracts. Before fixing their semantics, the plan asked for a study to find out whether the
approach holds: one mechanism drawn for EVM, Solana and Sui, the graph of Q38 worked by hand and by
script, and one case driven by actors.

## Method

The mechanism is a token with a transfer fee, a mint that needs a permission, and a vote that raises
the fee. It is drawn three ways, as each chain would have it. Schema 0.2 has no parties, boxes or
authorities, so each diagram has a side file that says who owns each node, which nodes make up a
contract, who holds authority over a contract and who may call a node.

Everything that could be predicted was worked out by hand first, from `docs/semantics.md` and the
text of Q38 and Q39: four steps of each drawing, every edge of one graph, the answers to 24 queries,
three flow matrices and the agent case. The engine and the script were then run against those
tables. All of them matched.

The graph was then tested against the engine itself. One thing is changed at a time, a pool's
initial amount, a parameter, or whether an interactive node is clicked, under three scripts of 14
steps, and the connections whose flows change are noted. A graph is sound on a diagram when each of
those changes lies along one of its paths.

Three readings of the graph are compared:

| Reading | What it is |
| --- | --- |
| `A` | Q38 as drafted, read literally |
| `B_direct` | The revision, without the edges that stand for competition over a balance |
| `B_all` | The revision with them |

## What the three drawings showed

| | EVM | Solana | Sui |
| --- | --- | --- | --- |
| Where the fee goes | Straight to the treasury | Withheld beside the recipient's balance, collected later | Charged by a payment module |
| Permission to mint | A role held in a pool | An authority held in a pool | A capability held in a pool, which its holder can hand over |
| Who can affect the fee taken | The payer and the voters; the proxy admin through its authority | The payer and the voters | The payer and the voters; the holder of the upgrade capability |
| Who can affect its collection | The same | Also the withdraw authority | The same |
| Can a holder avoid the fee? | No | No | Yes, by a direct transfer, which no vote reaches |

The same node kinds drew all three, and the differences between chains showed up as differences in
the diagrams and in the answers. This supports Q42: a profile can be data and conventions, with no
chain-specific behaviour in `step()`.

The chain facts behind the drawings come from the author's understanding, not from a reading of the
chains' documentation for this study. To check before any profile is written [CONFIRM]:

- that a Solana transfer fee is withheld in the recipient's token account and collected by a
  withdraw authority;
- that the issuer of an ordinary Sui coin cannot charge a fee on a transfer between two holders;
- that mint and upgrade rights on Sui are capability objects their holder can transfer;
- that an upgradeable EVM token is governed by a proxy admin outside the token's own logic.

## Findings

### 1. Q38 as drafted misses competition for a balance

Two flows that draw on the same pool affect each other: what one takes, the other cannot. Q38 has an
edge from a pool to each connection that leaves it, but none back. In `starve`, a second drain
empties a pool and the first drain's flow stops; reading `A` has no path between them. In `fee_sui`,
paying through the module and transferring directly both spend the holder's balance, and `A` misses
three of those influences.

| Diagram | Influences the engine showed | `A` missed | `B_direct` missed | `B_all` missed | `A` predicted | `B_all` predicted |
| --- | --- | --- | --- | --- | --- | --- |
| `fee_evm` | 26 | 0 | 0 | 0 | 34 | 29 |
| `fee_solana` | 36 | 0 | 0 | 0 | 44 | 36 |
| `fee_sui` | 46 | 3 | 5 | 0 | 62 | 51 |
| `starve` | 4 | 1 | 1 | 0 | 3 | 4 |

`B_all` adds three edge kinds: `drains` (a connection to the pool it takes from), `together` (between
connections that one node moves all-or-nothing, from any that can fall short), and `room` (a pool
with a limit to the connections that fill it). It missed nothing.

### 2. Q38 as drafted overstates who can act

Q38 gives every party an edge to every interactive node. Under `A`, all six parties can influence
the fee and all six can influence the mint, which says nothing. The revision gives an edge only from
the parties that may call a node. The fee is then influenced by the payer and the two voters, and
the mint by the admin alone.

Q38 also lets a passive pool "fire" its connections. Under `A` the treasury is among the things that
can influence the fee it receives. The revision draws `fires` only from nodes that can be active.

### 3. Two kinds of influence should be reported apart

With competition edges, anything that shares a balance influences everything else that does. In
`fee_sui`, the holder of the upgrade capability can influence a direct transfer, because an upgraded
payment module could take more of the payer's balance first. That is true but it is not control.
`B_direct` answers "who can change the rule or the permission", and `B_all` adds "who can compete
for the same balance". Both are worth showing; only `B_all` is sound.

### 4. Who owns a node is not who may call it

In `fee_sui` the payment function belongs to the DAO's module, and the payer calls it. Q29 gives a
node one party, its owner. Without a second fact the graph names the DAO as the actor behind every
payment. Policy nodes will supply this through `acts_on` (Q47), but 4.6 comes first and needs it
too. Raised as Q58.

### 5. An authority can govern a contract without touching it

The proxy admin in `fee_evm` has no connection to anything. Only the side file's authority makes
the graph show that its holder can affect the fee. This supports Q43.

### 6. A rule kept in a pool already changes during a run, and one step sooner than Q37 proposes

The fee is a pool, and the rate reads its amount. The vote is cast in step 1, the ballot holds it
from step 2, the converter enacts it in step 2, and the higher fee is charged from step 3. No new
feature was needed.

This does not make Q36 unnecessary: a pool can be raised by a fixed amount, but setting a rule to a
voted value, lowering it, and taking a snapshot of a balance all need the held register. That is
reasoning, not something the study ran.

It does bear on Q37. As drafted, a trigger from the enacting node would set a held register in the
post phase of the following step, so the fee would be charged from step 4. A rule kept in a register
would then lag one step behind the same rule kept in a pool. The study recommends Q37's alternative:
apply the value in the post phase of the step in which the trigger's origin fires.

### 7. An activator guards a node, not a connection

In `bypass`, a source's activator is false, and a pool that pulls on the source's connection takes
ten units anyway, as sections 6.1 and 8.3 say it should. A permission drawn on the minting node is
therefore no protection if anything else can operate the same connection. The revised graph shows it:
the pulling pool is among the things that can influence the mint, with no permit above it. A profile
should check that every node able to move a guarded connection is itself guarded.

### 8. A pool has one action

A pool that fires operates all of its connections in its direction. A holder who can either pay
through a module or transfer directly cannot be one push pool; each action needs its own node. In
`fee_sui` the payment is a converter and the direct transfer a gate. The convention for profiles
follows: one node for each contract function.

### 9. A transfer drawn as a converter is counted as burnt and minted

Under Q39 a converter's inputs are burnt and its outputs minted. The same four payments appear in
the EVM matrix as 391 moved from the payer to the recipient, and in the Sui matrix as 300 burnt and
310 minted by the DAO, with only the direct transfer of 100 shown as moved. Q39 is signed off and is
not changed here. Either profiles avoid converters for transfers, or the matrix follows amounts
through a converter that neither creates nor destroys value. For the owner to decide with Q39 in
view.

Resolved later on 13 December 2026: Q39 was amended so that a converter with one incoming connection,
all of whose connections carry one fungible type, passes amounts through. The Sui matrix now shows the
payments as 294 moved from the payer to the recipient and 6 to the DAO, with the direct transfer of
100 on top. `run.py` follows the amended rule, and its hand-worked table was redone first.

### 10. Policies beside `step()` work with the interface as it is

Three actors were written as functions that see part of the start-of-step state and return clicks:
a payer who stops when the fee she sees exceeds her tolerance, a voter who votes at a set step, and
a voter who votes at a moment drawn from the seed. The loop used only `initial_state` and `step`.
The run matched the hand-worked case, and a second run fed only the recorded clicks gave identical
events and state. This supports Q46, Q48 and Q50.

Two gaps showed. The trace has no record of inputs, so the replay needed the harness's own record
(Q35). And a `flow` event does not say which node moved it or why, so the trace alone cannot
attribute a payment to an actor (Q34).

### 11. Behaviour decides which design is best

The sweep varied one design choice, the quorum, and two behaviours: the payer's tolerance of the
fee, and how often she acts against her own rule. Twenty seeds, twenty steps; each cell is lowest,
median, highest.

| Quorum | Tolerance | Noise | Treasury | Recipient |
| --- | --- | --- | --- | --- |
| 50 | 2 | none | 6, 6, 6 | 294, 294, 294 |
| 80 | 2 | none | 6, 6, 20 | 294, 294, 980 |
| 100 | 2 | none | 20, 20, 20 | 980, 980, 980 |
| 50 | 3 | none | 27, 27, 27 | 973, 973, 973 |
| 80 | 3 | none | 20, 27, 27 | 973, 973, 980 |
| 100 | 3 | none | 20, 20, 20 | 980, 980, 980 |
| 50 | 2 | 1 in 5 | 4, 16, 27 | 195, 585, 973 |

If the payer will not tolerate the higher fee, a quorum the voters cannot reach is best on both
counts: raising the fee stops the payments. If she will, a low quorum earns the treasury more and
costs the recipient a little, and neither design beats the other: that is a compromise to choose.
A payer who is erratic one time in five nearly triples the treasury's median under the low quorum.

So the unbeaten designs differ with the behaviour assumed, and a median hides a wide spread (6 to 20
at quorum 80). Q57 should compare designs within one behaviour, show how the answer moves across
behaviours, and keep design parameters apart from behaviour parameters. These numbers illustrate the
method on an invented model; they say nothing about any real token.

## Recommendations

All of these were adopted on 13 December 2026: the owner signed off Q37, Q38 and Q42 to Q58 as
recommended here, and Q39 was amended as finding 9 describes. The State column is as it was when the
study was written.

| Question | State | Recommendation |
| --- | --- | --- |
| Q36 | Signed off | Stands |
| Q37 | Provisional | Take the alternative timing; keep the proposed rule for conflicts (finding 6) |
| Q38 | Provisional | Replace with the revised graph: `fires` only from nodes that can be active; add `drains`, `together` and `room`; `acts` only from the parties that may call a node; `holds` labels ownership and is not followed; report direct influence and influence through competition apart; `governs` from Q43 (findings 1 to 3, 5) |
| Q39 | Signed off | Stands; the owner to decide how a transfer through a converter is counted (finding 9) |
| Q42, Q43 | Provisional | Supported as drafted, once the chain facts above are checked |
| Q46, Q48, Q50 | Provisional | Supported as drafted (finding 10) |
| Q57 | Provisional | Compare designs within a behaviour; separate design parameters from behaviour parameters (finding 11) |
| Q58 | New | Who may call a node (finding 4) |
| Profiles | | Two checks and one convention: every node that can move a guarded connection is guarded; one node per contract function (findings 7, 8) |

## Limits

- Soundness is shown on four small diagrams, under three scripts and 14 steps, for changes to
  initial amounts, parameters and clicks. It is evidence, not proof.
- Not exercised: triggers and the satisfaction rule, delays, traders, random gates, pools with a
  limit (so `room` is untested), items and filters, end conditions, and the shuffled resolution
  orders. Every diagram uses `sorted`.
- Held registers and components do not exist yet, so Q36, Q32 and populations were not run.
- The side files stand in for schema that is not designed in detail. The study shows what the graph
  needs to be told, not how the schema should say it.
- One mechanism. A lending pool or a market maker may need edges this one did not.
