# spec

The ratified specification and its decision history for the sky130
delta-sigma ADC.

- [`modulator-adc.md`](modulator-adc.md) — the target specification: every
  parameter as target / fallback / stretch, with rationale, the evidence type
  that backs it, and the arithmetic behind each derived figure.
- [`decisions/`](decisions/) — decision records. A record is required
  whenever a spec value or approach is set, changed or scoped. Never edit a
  ratified record; supersede it with a new one. A number belongs to one
  record: take the next free one on `main` and across open PRs, because
  [`check_decision_numbers.py`](check_decision_numbers.py) fails CI on a
  duplicate (#408).
  - [DR-001](decisions/DR-001-evidence-split.md) — evidence split:
    behavioural model, transistor-level runs, cross-check, SNDR convention
  - [DR-002](decisions/DR-002-pvt-corners.md) — PVT corners
  - [DR-003](decisions/DR-003-sibling-reuse.md) — reuse of `sky130-opamp`,
    `sky130-comparator`, `sky130-bandgap`
  - [DR-004](decisions/DR-004-mixed-signal-floorplan.md) — supply,
    substrate and clock separation; post-layout grading plan
  - [DR-005](decisions/DR-005-reference-bias-boundary.md) — reference and
    bias boundary
  - [DR-005 corrigendum 01](decisions/DR-005-corrigendum-01.md) — 5 µA shared at
    the block boundary, with 2.5 µA nominally into each OTA
  - [DR-005 corrigendum 02](decisions/DR-005-corrigendum-02.md) — the current
    boundary: 10 µA shared, about 5 µA into each OTA
  - [DR-005 corrigendum 03](decisions/DR-005-corrigendum-03.md) — the second
    integrator is graded at its assembled load; no second-stage change
  - [DR-006](decisions/DR-006-decimation-stopband-reading.md) — decimation
    stopband (row 9) graded in the alias bands, with a gap floor
  - [DR-006 corrigendum 01](decisions/DR-006-corrigendum-01.md) — corrects
    DR-006's stale Consequences bullet about `record.json` predating the gap
    line; DR-006's Decision is unchanged
  - [DR-007](decisions/DR-007-single-bit-ideal-ceiling.md) — §5.1 ideal
    quantization-noise ceiling corrected for the single-bit full-scale
    convention, with the simulated gap decomposition and half-scale headroom
  - [DR-008](decisions/DR-008-digital-timing-corners.md) — digital-partition
    timing corners are the ten shipped `sky130_fd_sc_hd` liberty corners; the
    other 35 DR-002 points are a declared gap and the block-boundary I/O
    budget is the assembled top's
  - [DR-008 corrigendum 01](decisions/DR-008-corrigendum-01.md) — records
    that DR-008's first `klt characterize` ground holds at the 0.8.0 pin
    but its combinational-arcs clause does not on the
    `0.9.3.dev181+g2f281f0d605c` host dev build (released `0.9.2` still
    prints the 0.8.0 Scope line), and adds the missing klt-pin reopen
    trigger on `.github/klt-version`; DR-008's Decision is unchanged
  - [DR-008 corrigendum 02](decisions/DR-008-corrigendum-02.md) — the
    klt-pin reopen trigger's first discharge, at the `0.9.2` pin: the
    first `klt characterize` ground still stands verbatim there; DR-008's
    Decision is unchanged
  - [DR-008 corrigendum 03](decisions/DR-008-corrigendum-03.md) — the
    decimator power row named in DR-008's Consequences bullet is owned by
    #35, not the closed item-5 tracker #33, matching rows 13, 14 and the
    45-corner power row in `measurements/characterization.md`; DR-008's
    Decision is unchanged
  - [DR-008 corrigendum 04](decisions/DR-008-corrigendum-04.md) — the
    klt-pin reopen trigger's second discharge, at the `0.10.0` pin: the
    first `klt characterize` ground's combinational-arcs clause no longer
    holds on a released klt (sequential arcs are in its Scope), while
    one-corner-per-invocation still does, so the rejection stands on its
    second and third grounds; DR-008's Decision is unchanged
  - [DR-009](decisions/DR-009-flicker-allocation.md) — amplifier 1/f line
    added to the §5.3 budget, carved from the non-thermal half; the 80 dB
    total, thermal and kT/C lines unchanged; graded over [1.22 Hz, 20 kHz]
  - [DR-010](decisions/DR-010-input-sampling-completeness.md) —
    input-sampling completeness line (error ≤ 1e-4 at both amplitudes over
    the DR-002 grid, on the bottom-plate-only reading) and the low-Vth
    `Sin` remedy; the line is a starting level pending model B
  - [DR-011](decisions/DR-011-model-b-analysis-window.md) — model B's
    runner carries the input through the `sinc^3` filter tail, so a B record
    analyses exactly the output samples it requests, with the tone coherent
    in that window; DR-007's short-window `sinc^3` figures are superseded
    (+0.0925 dB at −6 dBFS, N = 2^16) and no ratified row value changes
  - [DR-012](decisions/DR-012-comparator-trip-bracketing.md) — comparator trip bracketing at
    `sf`/1.620 V/−40 °C. The historical grid missed the trip. The revised
    modulator brackets it in a single-corner simulation.
  - [DR-014](decisions/DR-014-vendored-comparator-drc-waiver.md) — the vendored
    comparator's own DRC markers are waived, exactly and gated, in the analog
    partition's item-3 evidence; the deck is not relaxed and the waiver ends with
    the pin move (#511)
  - [DR-015](decisions/DR-015-domain-crossing.md) — how `bs` and the clock cross
    from `VDDA` to `VDDD` at the assembled top: no level shifter where both rails
    are one supply, the decimator's own root clock buffer is DR-004's buffer on
    `VDDD`, and the bitstream crosses once on a shield tied to `vssa` only
  - [DR-016](decisions/DR-016-decimator-power-corner-set.md) — the decimator's
    power row is reported on the DR-008 corner set with its activity basis
    named; the other 35 DR-002 points are a declared gap for it too
  - [DR-017](decisions/DR-017-item7-digital-in-place-declared-gap.md) — the
    post-layout grade with the decimator in place (DR-004 item 5, row 14) is a
    declared gap for T1 item 7: no `klt` route runs it, and the manifest
    declaration waits for a pin that grades it
  - [DR-018](decisions/DR-018-comparator-pin-bump.md) — the comparator pin moves to
    `67105a8dd507`; the DR-014 waiver is discharged and the item-3 reports are clean
  - [Proposed DR-022](decisions/DR-022-first-integrator-chopper.md) evaluates a
    half-rate first-stage chopper against the DR-009 allocations.

Pinned sibling references live in [`../reuse.lock.json`](../reuse.lock.json).

Ratified means the pull request carrying the spec is Judge-approved and
merged. Later changes go through a new decision record, never an in-place
relaxation.
