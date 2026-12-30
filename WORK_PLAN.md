# Work Plan

Backlog snapshot generated from GitHub labels by the Guide role. See the [roadmap](ROADMAP.md) for project direction. Only the region between the markers is machine-generated.

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T05:28:35Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#148**: Integrator output swing exceeds spec 5.4 at every DR-002 anchor: the loop's 0.5/0.5 scaling rails integrator 1

## Important

`loom:important`; taken before unlabelled work.

- **#533**: First integrator: chop the first OTA (input pair and NMOS sinks) to reach DR-009's 1/f line — resizing stops 17 dB short
- **#586**: Decide the second-stage settling remedy at the 10 µA shared bias
- **#588**: Repair the overloaded decimator net and re-check the digital layout
- **#589**: Measure random offset of the comparator and amplifier with device mismatch *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#586**: Decide the second-stage settling remedy at the 10 µA shared bias
- **#588**: Repair the overloaded decimator net and re-check the digital layout

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#591**: layout: repair the overloaded decimator net with a 0.5 ns max-transition target (#588)

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

## Proposed

Issues carrying `loom:curated`.

- **#3**: Track the gap to T1 (klayout-tools design-evidence-tiers.md) *(curated)*
- **#35**: T1 item 7 (post-layout verification): klt pex of the modulator with the decimator in place, and an SDF-annotated decimator re-run *(curated)* *(held)*
- **#290**: DR-001 decision-record change: ratify the long-record cross-check leg that row 2's remaining evidence waits on *(curated)* *(held)*
- **#548**: Retire the issue #92 one-off diagnostic runners (run_diag.py, run_variants.py), keeping their results *(curated)* *(held)*
- **#586**: Decide the second-stage settling remedy at the 10 µA shared bias *(curated)*
- **#588**: Repair the overloaded decimator net and re-check the digital layout *(curated)*
- **#589**: Measure random offset of the comparator and amplifier with device mismatch *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#592**: Reuse run_spef helpers in the decimator power runner and drop the unused build_power argument *(hermit)*
- **#593**: Derive assembled-noise measurement keys from the request cards *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 4 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 10 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 0 |
| Curated | 7 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
