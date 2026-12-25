# Work Plan

Backlog snapshot generated from GitHub labels by the Guide role. See the [roadmap](ROADMAP.md) for project direction. Only the region between the markers is machine-generated.

<!-- guide:plan-body:start -->
_Generated: 2026-12-25T18:21:30Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#148**: Integrator output swing exceeds spec 5.4 at every DR-002 anchor: the loop's 0.5/0.5 scaling rails integrator 1

## Important

`loom:important`; taken before unlabelled work.

- **#532**: Assembled modulator biases each OTA at 2.5 uA, where the committed step leaves 2.2 % — settling records are at 5 uA *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#559**: Repair the decimator's max-capacitance and max-transition violations at the slow corners
- **#562**: Decimator din hold is negative at the two slow 1.60 V corners under the DR-019 boundary budget
- **#565**: Remove layout/digital/run_drc.sh: superseded by layout/run_drc.py, and its default mode overwrites a historical report

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#569**: Repair the decimator's slow-corner electrical-rule violations (all but one net)

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#568**: Remove layout/digital/run_drc.sh, superseded by layout/run_drc.py — closes #565

## Proposed

Issues carrying `loom:curated`.

- **#3**: Track the gap to T1 (klayout-tools design-evidence-tiers.md) *(curated)*
- **#35**: T1 item 7 (post-layout verification): klt pex of the modulator with the decimator in place, and an SDF-annotated decimator re-run *(curated)* *(held)*
- **#290**: DR-001 decision-record change: ratify the long-record cross-check leg that row 2's remaining evidence waits on *(curated)* *(held)*
- **#532**: Assembled modulator biases each OTA at 2.5 uA, where the committed step leaves 2.2 % — settling records are at 5 uA *(curated)* *(held)*
- **#539**: Assembled bias: both integrator stages miss the 1e-4 settling level at all 45 DR-002 corners; the remedy is undecided *(curated)* *(held)*
- **#559**: Repair the decimator's max-capacitance and max-transition violations at the slow corners *(curated)*
- **#562**: Decimator din hold is negative at the two slow 1.60 V corners under the DR-019 boundary budget *(curated)*

## Proposed (Architect / Hermit)

- **#548**: Retire the issue #92 one-off diagnostic runners (run_diag.py, run_variants.py), keeping their results *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 1 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 11 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 7 |
| Architect / Hermit proposals | 1 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
