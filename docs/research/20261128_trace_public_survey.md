# TRACE-public: what a simulation must match

Survey of `Adventurous-Systems/trace-public` (default branch, shallow clone, 28 November 2026), read for
the TRACE simulation planned in phase 5. Paths are relative to that repository. Licence: Apache-2.0
(`LICENSE`); the Solidity files declare MIT. The SDK package is an empty stub.

## Finding that shapes the model

Only **MaterialRegistry** is called on chain, and only to anchor a passport's fingerprint
(`registerPassport` or `updatePassportHash`). Status changes are never sent on chain, so on-chain status
stays `Active`. CircularMarketplace and QualityAssurance are deployed by `scripts/deploy.ts` but never
called. The marketplace and quality state machines that matter run **off chain** in the API
(`packages/api/src/modules/marketplace/marketplace.service.ts`, `MS` below).

## Contracts (packages/contracts/contracts/)

| Contract | Enums | Events |
| --- | --- | --- |
| MaterialRegistry | `PassportStatus {Active, Listed, Reserved, Sold, Installed, Decommissioned}`; `updateStatus` allows any transition | `PassportRegistered`, `PassportHashUpdated`, `PassportStatusChanged(passportId, oldStatus, newStatus, timestamp)`, `PassportTransferred` |
| CircularMarketplace | `ListingStatus {Active, Reserved, Sold, Expired, Cancelled}`; `TxStatus {Pending, Confirmed, Disputed, Resolved, Completed, Cancelled}` | `Listed`, `ListingCancelled`, `ListingExpired`, `OfferAccepted`, `DeliveryConfirmed`, `DisputeFlagged`, `DisputeResolved`, `TransactionCompleted`, `TransactionCancelled` |
| QualityAssurance | `ConditionGrade {A, B, C, D}`; disputes are one-way | `ReportAnchored`, `ReportDisputed`, `InspectorRegistered`, `InspectorDeactivated` |

Inspector score (QualityAssurance.sol:199-205): 100 with no reports; 0 if disputed >= reports; else
floor((reports - disputed) * 100 / reports).

## Off-chain order life cycle (the one to simulate)

`MS:856-864`, timings in `packages/core/src/constants/config.ts` (`CFG`):

- placed: transaction `pending`, listing quantity reserved; `responseDeadline` = creation + 72 h (CFG:170).
- accept (seller): pending -> confirmed; `disputeDeadline` = now + 48 h (CFG:175).
- reject (seller): pending -> cancelled. Lapse: pending past 72 h -> cancelled.
- cancel (either party): pending or confirmed -> cancelled; quantity returns to the lot.
- confirm_delivery (buyer): confirmed -> completed.
- flag_dispute (buyer): confirmed -> disputed. Auto-complete: confirmed past 48 h -> completed.
- resolve_dispute (platform admin): disputed -> resolved (sale stands) or cancelled.
- A worker sweeps timed steps every 60 s, up to 500 orders a pass.

Listing status follows stock: available > 0 is active; 0 with open orders is reserved; 0 with none is
sold. Passport status: draft -> active on creation; listed when listed; then follows the lot; back to
active when a listing is cancelled or expires. Nothing in the API writes `installed` or `decommissioned`.

## Proposed token and governance values (exported, unused)

CFG:138-151. CBT rewards in whole tokens: register passport 10, quality report 5, complete transaction
2, refer hub 50. Governance: 100 CBT to propose, 7-day voting, 10 % quorum, 48 h dispute window.
CircularBuildToken is specified only as an interface (`SPEC.md:507-522`: mint, stakeForQuality,
slashStake); IoTOracle, TraceGovernance and HubRegistry have no interface in the repository. SPEC 7.1
and SPEC 15 map Ostrom's principles to contracts differently [CONFIRM which is current].

## Data for calibration

None beyond demos: the seed has 1 hub, 3 passports and a 7-lot catalogue (prices 100 to 15,000 pence per
unit, lot sizes 2 to 5,000, grades A and B). No dispute rates, order volumes or timings exist in the
repository. Pilot targets in SPEC: 1 hub, 10 to 20 users, 100 to 500 materials.

## Implications for the mekhane model

- Model the off-chain machine, not the contract's: statuses are pools, transitions are flows, the 72 h
  and 48 h windows are delays, accept/reject/dispute choices are random gates with parameters.
- Every rate in it is a parameter to calibrate; there is no data to calibrate from yet.
- A sink can emit `PassportStatusChanged`-shaped events, but the live platform never emits them.
