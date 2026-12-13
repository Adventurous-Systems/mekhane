# Influence study: where governance flows through a token

A study for iterations 4.6 and 4.7 (`docs/BUILD_PLAN.md` section 10). The question: can the engine,
as it stands, say which holdings, parameters and actors can affect a given flow, and is the graph
that question Q38 of `docs/semantics.md` defines the right one? The findings are in
[`docs/studies/influence-graph.md`](../../docs/studies/influence-graph.md).

Nothing here changes the engine or the schema. The diagrams are schema 0.1.

## The diagrams

One mechanism, a token with a transfer fee that a vote can raise and a privileged mint, drawn three
ways in `diagrams/`:

| File | Drawing |
| --- | --- |
| `fee_evm.json` | Balances and a minter role inside one token contract; the fee goes straight to the treasury; a proxy admin that no connection touches |
| `fee_solana.json` | The fee is withheld beside the recipient's balance and collected later by a withdraw authority |
| `fee_sui.json` | The fee is charged by a payment module that a holder can go round with a direct transfer; the mint capability can be handed to the DAO |
| `starve.json` | Two drains on one pool: the smallest case of competition for a balance |
| `bypass.json` | A pool that pulls from a source whose activator is false |

Each has a side file, `<name>.notes.json`, with what schema 0.2 cannot say yet: the party of each
node, the boxes that stand for contracts, authorities over a box, and who may call a node.

The drawings follow the author's understanding of each chain, not a reading of its documentation
for this study. What was assumed is listed, marked `[CONFIRM]`, in the findings.

## What was worked out by hand

`expected/` was written from `docs/semantics.md` and from Q38 and Q39 before `graph.py` and `run.py`
were first run, and extended the same way: each addition was written before the script could compute
it.

- `runs.json`: the flows of each step and the final amounts of a four-step script on each drawing,
  the flow matrix of each, the agent case, and the bypass.
- `graph_a_fee_evm.json`: every edge of the graph of `fee_evm`, reading Q38 literally.
- `queries.json`: what can influence chosen connections, under each reading of the graph.

## The code

- `graph.py` builds the graph in three readings: `A` (Q38 as drafted), `B_direct` and `B_all` (the
  revision, without and with the edges that stand for competition over a balance).
- `run.py` checks the hand-worked tables, runs the differential check, computes the flow matrices,
  and runs the agent case and its sweep.

The differential check changes one thing at a time, a pool's initial amount, a parameter or
whether an interactive node is clicked, runs the engine, and notes which connections' flows changed.
A graph is sound on a diagram when every such change is along one of its paths.

## Running it

```sh
uv run python studies/influence/run.py
```

It writes `results.json` and `results.md` here and takes about a second. `tests/test_influence_study.py`
keeps the study honest.
