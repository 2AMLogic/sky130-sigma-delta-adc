# Work Plan

Backlog snapshot generated from GitHub labels by the Guide role. See the [roadmap](ROADMAP.md) for project direction. Only the region between the markers is machine-generated.

<!-- guide:plan-body:start -->
_Generated: 2026-12-09T20:57:49Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#199**: comparator-decision: settle the sf/1.620V/-40C trip corner by measurement (DR-012, grounds reporting) *(held: champion ratification/operator ruling hold)*
- **#257**: feat(design): rescale integrators to C1=C2=0.3 and record DR-013 *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#148**: Integrator output swing exceeds spec 5.4 at every DR-002 anchor: the loop's 0.5/0.5 scaling rails integrator 1

## Important

`loom:important`; taken before unlabelled work.

- **#138**: First integrator misses the spec 5.3 total-thermal noise budget by 16-18 dB at all 45 corners: OTA flicker noise dominates, and 5.3 has no 1/f allocation *(held)*
- **#142**: Decision record: add an amplifier 1/f line to the spec 5.3 noise budget without changing the 80 dB total
- **#143**: First integrator: cut OTA flicker noise to the spec 5.3 line (resize the 1/f-dominant devices, or a flicker-cancelling stage) and re-run the OTA-dependent benches *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#35**: T1 item 7 (post-layout verification): klt pex of the modulator with the decimator in place, and an SDF-annotated decimator re-run
- **#142**: Decision record: add an amplifier 1/f line to the spec 5.3 noise budget without changing the 80 dB total
- **#150**: comparator-decision: the trip staircase does not bracket the comparator's trip point at sf/1.620V/-40C
- **#511**: Bump the sky130-comparator pin: the successor layout stream is DRC-clean under the klt 0.10.0 deck, the pinned one carries 158 markers

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#525**: docs(spec): DR-017 declares digital-in-place post-layout grade a T1 item 7 gap

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#175**: docs(spec): add DR-009 amplifier 1/f line to the 5.3 noise budget, total unchanged — closes #142
- **#199**: comparator-decision: settle the sf/1.620V/-40C trip corner by measurement (DR-012, grounds reporting) — closes #150 *(held: champion ratification/operator ruling hold)*
- **#257**: feat(design): rescale integrators to C1=C2=0.3 and record DR-013 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#3**: Track the gap to T1 (klayout-tools design-evidence-tiers.md) *(curated)*
- **#35**: T1 item 7 (post-layout verification): klt pex of the modulator with the decimator in place, and an SDF-annotated decimator re-run *(curated)*
- **#142**: Decision record: add an amplifier 1/f line to the spec 5.3 noise budget without changing the 80 dB total *(curated)*
- **#150**: comparator-decision: the trip staircase does not bracket the comparator's trip point at sf/1.620V/-40C *(curated)*
- **#290**: DR-001 decision-record change: ratify the long-record cross-check leg that row 2's remaining evidence waits on *(curated)* *(held)*
- **#511**: Bump the sky130-comparator pin: the successor layout stream is DRC-clean under the klt 0.10.0 deck, the pinned one carries 158 markers *(curated)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 13 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 3 |
| Curated | 6 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
