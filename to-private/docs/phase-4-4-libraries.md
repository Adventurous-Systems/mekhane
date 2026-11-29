# Iteration 4.4: component libraries

Moved out of the public mekhane repository on 29 November 2026. Not licensed: all rights reserved, Adventurous Systems Ltd.

From `docs/BUILD_PLAN.md` section 10 and `docs/PLAN.md` ("Core engine", AEC extensions) of the public repository. The libraries are built on the public engine: items (4.1), units (4.2) and components (4.3).

## The plan, as written on 28 November 2026

| Iteration | What it adds | Acceptance | Effort |
| --- | --- | --- | --- |
| **4.4 Libraries** | Component sets, each with an example and cases: **AEC life cycle** (in use, released, recovered, graded, listed, then reinstalled, downcycled or landfilled); **TRACE platform** (passport statuses, the off-chain order machine with its 72 h response and 48 h dispute windows, quality grading, inspector score; from `docs/research/20261128_trace_public_survey.md`); **token** (a fungible CircularBuildToken with mint, rewards, staking, slashing, vesting, treasury and fee splitting; items as non-fungible tokens); **commons and governance** (Ostrom's principles as switchable components; proposal, voting period, quorum, and the parameter change it makes). | Each component's rules have cases; each library has a failure-mode run with one principle or rule switched off | 1 to 1.5 |

## The libraries, as first described in `docs/PLAN.md`

- **Commons library.** Each of Ostrom's principles is a component that can be switched off: boundaries, monitoring, graduated sanctions, conflict resolution, nested enterprises. A run with one removed is a failure-mode test.
- **Token library.** Fungible pool, instance pool, composable parent and child tokens, mint and burn, staking and slashing, bonding-curve trader, fee splitter, vesting delay, treasury.

## Question to settle when its semantics are written

- integer pricing for a bonding curve.
