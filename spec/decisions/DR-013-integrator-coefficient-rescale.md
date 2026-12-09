# DR-013: integrator coefficient rescale, C1 = C2 = 0.3 (issue #148)

- **Status**: proposed. The rescale reduces integrator swing. Both integrators
  still fail the existing §5.4 differential grade at all seven DR-002 anchors.
  The OTA compression result triggered step 3 of the operator's ruling on
  #148. Release requires independent EE and market reviews and the operator's
  decision.
- **Date**: 2026-11-16, revised 2026-12-05.
- **Evidence**: simulated. B denotes the behavioural model and T the
  transistor-level transient. The calculations below identify their inputs.

## Context

At `C1 = C2 = 0.5`, the #125 T bench recorded integrator 1 swinging
2.950–3.500 Vpp differential. At `tt` its positive output came within 67 mV
of VDDA and 43 mV of ground. The ideal B model also demands over 3 Vpp at
this input. Lowering the sampling-to-integrating capacitance ratio reduces
the output step per clock.

## Coefficient comparison and margin over row 2

The table uses the exact row-11 input ceiling, 0.5·VREF peak differential
(0.600 V, −6.0206 dBFS). Both state columns are peak-to-peak spans of the
ideal, unlimited **sampled** B states. Each row uses 65 536 output samples,
4 194 304 analysed modulator clocks, 1 639 coherent tone cycles, a sinc³
decimator by 64, a four-term Blackman–Harris window, a 1.220703125 Hz bin
and a 0–20 kHz band. Cross-check status is ideal B only.
[Coefficient and amplitude sweeps](../../sim/bmodel/records/20261203-dr007-coherent.json)

| `C1` | `C2` | Integrator 1 (Vpp) | Integrator 2 (Vpp) | SNDR (dB) |
|---|---|---:|---:|---:|
| 0.50 | 0.50 | 3.295 | 2.542 | 86.35 |
| 0.35 | 0.35 | 2.333 | 1.215 | 84.99 |
| **0.30** | **0.30** | **2.114** | **1.030** | **83.40** |
| 0.30 | 0.40 | 2.114 | 1.373 | 83.40 |
| 0.28 | 0.30 | 2.036 | 1.027 | 82.40 |
| 0.25 | 0.50 | 1.943 | 1.719 | 80.16 |

1. With ideal parameters and a zero initial state, positive `C2` scales
   integrator 2's state and preserves its sign. At fixed `C1` the bitstream
   and SNDR are therefore invariant. Comparator offset and hysteresis in
   full-scale units can break this property.
2. `C1 ≈ 0.25` is a practical lower bound in this sweep. Its 0.16 dB ideal
   margin is sensitive to tone and record length. Even there, integrator 1
   swings 1.943 Vpp. None of the tested coefficient pairs meets both the
   80 dB target and a 1.39 Vpp differential limit on both sampled states.
   Input feedforward changes the loop topology and is tracked in #407.
3. The 1.030 Vpp for integrator 2 at 0.30/0.30 is a sampled model result.
   The T bench grades **both** integrators on their continuous-time
   differential extrema. They span 2.357–2.526 and 1.520–1.594 Vpp
   respectively on the committed netlist. Both fail at seven of seven anchors.

The 12-point amplitude sweep at 0.30/0.30 peaks at **83.40 dB** at the
input ceiling, **3.40 dB above** row 2's 80 dB target in the ideal model.
Corner-specific gain, settling, kT/C, charge injection, offset and jitter
still need to fit within this margin. Row 2 requires T-extracted
nonidealities and a DR-001 cross-check across corners. Separately, the
ceiling comparison is no longer open: issue #108 closed with
[DR-007](DR-007-single-bit-ideal-ceiling.md), and `IdealVsFormula` in
`test_bmodel.py` pins the N = 2^16, −6 dBFS ceiling-gap decomposition in
the [Consequences](#consequences) record. The 83.40 dB above is the coherent
sweep's exact row-11 input, 0.5·VREF = −6.0206 dBFS
(`20261203-dr007-coherent.json`). The 83.39 dB under Consequences comes from
`run.py` / `ceiling_gap.py` at −6.0000 dBFS
(`20261205T044651Z-f8b2fa44.json`). The 0.01 dB difference is the input level,
not a discrepancy. The sweep script and record keep their pre-renumber
names (`dr007_sweep.py`, `20261203-dr007-coherent.json`) so the committed
`code_sha256` provenance entries stay checkable; both belong to this record.

To reproduce the coherent sweep results, run
`python3 -I sim/bmodel/dr007_sweep.py NEW_RECORD.json` with the pinned NumPy.
The November record reported 83.34 dB at −6.00 dBFS. Its bin width of
1.220740379 Hz corresponds to 65 534 analysed samples. The last two samples
were lost to the decimator tail (#114). The December run supplies that tail
and uses the exact input ceiling. The two records differ in both conventions.
[November record](../../sim/bmodel/records/20261116T231841Z-f8b2fa44.json)

## Proposed coefficient change

Raise `Ci` from 2.000 to **3.334 pF** and hold both input and DAC sampling
capacitors at 1.000 pF. One integrator cell is instantiated twice, so both
coefficients move together in the integrating and modulator schematics,
netlists and model B. At the drawn MIM dimensions (22.17 and 40.64 µm
square), the nominal capacitances are 999.867 and 3334.106 fF. Their ratio
is 0.29989. The 0.30/0.30 pair reduces both state swings and permits reuse
of one cell. Raising `C2` to 0.40 increases the second state at the same
ideal SNDR.

| Design cost | Grow `Ci` (proposed) | Reduce both `Cs` (alternative) |
|---|---|---|
| Capacitors | `Ci` 2.000 → 3.334 pF | `Cs` 1.000 → 0.600 pF with `Ci` at 2.000 pF |
| Consequence | Each integrating plate grows from 987.8 to 1651.6 µm². Four plates add 2655 µm² (+67%) in the analog partition, before layout. | The §5.3 sampling-noise margin falls by 10·log10(1/0.6) = 2.22 dB, from about 4 to 1.8 dB. |

In the integrate phase, both sampling capacitors load the summing node.
With `Cp = 0.035 pF`, `β = Ci/(Ci + 2 Cs + Cp)` **rises from 0.496 to
0.621**. The effective output load rises too. For the 1.1 pF external
load, `CL,eff/(β·gm)` falls from 6.74 to 6.03 ns at the same 631.1 µS.
These are linear hand estimates. The switched-cell settling transient at
the new load is still owed. [Integrator sizing](../../design/integrator/SIZING.md)

## Transistor-level swing and power

The #125 bench runs 1024 clocks after 64 startup clocks at each DR-002
anchor. Its 15 kHz, −6.00 dBFS tone has 0.6014 V peak differential. The
table reports continuous-time differential extrema, in Vpp, for both stages.
The first 0.30 run used netlist `f59eb1e1`. The final run includes the #129
switch cell and binds the shipped `modulator.spice` at SHA-256 `430e0a79…`.
The older results are retained for comparison.
[0.50 baseline](../../sim/modulator-tran/record.json) ·
[First 0.30 run](../../sim/modulator-tran/record-c0p3.json) ·
[Shipped netlist](../../sim/modulator-tran/record-c0p3-netlist430e.json)

| Anchor (corner/V/°C) | Int 1, 0.50 | Int 1, first 0.30 | Int 1, shipped | Int 2, 0.50 | Int 2, first 0.30 | Int 2, shipped |
|---|---:|---:|---:|---:|---:|---:|
| tt/1.800/27 | 3.362 | 2.475 | 2.462 | 2.154 | 1.567 | 1.558 |
| ss/1.620/125 | 2.950 | 2.297 | 2.357 | 1.756 | 1.545 | 1.562 |
| ss/1.620/−40 | 3.056 | 2.275 | 2.397 | 2.001 | 1.384 | 1.553 |
| ff/1.980/−40 | 3.500 | 2.530 | 2.526 | 2.256 | 1.605 | 1.593 |
| ff/1.980/125 | 3.442 | 2.522 | 2.515 | 2.233 | 1.609 | 1.593 |
| sf/1.800/27 | 3.382 | 2.476 | 2.458 | 2.218 | 1.559 | 1.520 |
| fs/1.800/27 | 3.278 | 2.401 | 2.409 | 2.087 | 1.589 | 1.594 |

Worst integrator-1 swing falls 28%, from 3.500 to 2.526 Vpp. The smallest
`o1p` clearance to VDDA is 126 mV at ss/1.620/−40, compared with 273 mV
at tt. The smallest clearance to ground is 218 mV at ss/1.620/−40.
Peak analog power is 0.601 mW at ff/1.980/125, below row 13's 1 mW limit.
The expected 1024 `phi1` edges appear at each anchor.

The end-of-integration samples give a different comparison. At tt, the T
sample spans are 2.019 and 0.969 Vpp. Driving the ideal B model from zero
with the same 1024 `u_diff_v/1.2` samples gives 1.999 and 0.961 Vpp
(`ptp(x1)` and `ptp(x2)` times 1.2 V). The larger T excursions between
samples still count toward the bench grade. This span comparison does not
exercise the corner-parameter or spectral gates of DR-001.
[Shipped tt samples](../../sim/modulator-tran/samples-record-c0p3-netlist430e/tt-1.800V-27C.json)

## What the OTA compression evidence establishes

The separate OTA bench extracts effective open-loop gain from the settled
closed-loop response using `A_eff = |vod|/[β·(|target| − |vod|)]`.
Both capacitor loads use the same OTA. At ss/1.620/125 the 1 dB compression
points occur at commanded swings of 1.020 Vpp for 2.000 pF and 1.018 Vpp
for 3.334 pF. The rescale reduces integrator 1's swing demand at every
anchor. At all seven anchors, both original extrema lie beyond the settled
outputs reached by the 2.000 pF fixture at its largest command (2.8 Vpp).
[OTA swing fixture and extraction](../../sim/ota-swing/README.md)

At the two slow corners, each shipped differential extremum (`o1_max` or
`o1_min`) is bracketed by two settled fixture outputs of the same polarity.
The table linearly interpolates `gain_db` against `abs(vod_settled_v)` in
the 3.334 pF fixture's `corners[*].b.segments`, using `u` for the positive
extremum and `d` for the negative. The 1 dB point uses the fixture's
commanded `amp_vpp`. Its
archived `gain_at_o1_swing_db` summaries use the earlier `f59eb1e1` spans
as commands. [Shipped extrema](../../sim/modulator-tran/record-c0p3-netlist430e.json) ·
[OTA segments](../../sim/ota-swing/record.json)

| Corner | Shipped int 1 max / min (V) | 1 dB command (Vpp) | Small-signal gain (dB) | Fixture gain at max / min (dB) |
|---|---:|---:|---:|---:|
| ss/1.620/125 | +1.187851 / −1.169010 | 1.018 | 54.63 | 28.86 / 30.33 |
| ss/1.620/−40 | +1.200291 / −1.196430 | 1.524 | 58.63 | 36.77 / 37.15 |

Relative to the fixture's small-signal reference, gain falls by 25.77 and
24.30 dB at the positive and negative extrema at 125 °C, and by 21.86 and
21.48 dB at −40 °C. At the positive 125 °C extremum, 28.86 dB corresponds
to a secant gain of 27.73 V/V. With β = 0.621 the static settled fraction
`βA/(1 + βA)` is 94.5%, versus 99.7% at small signal. This describes
compression in the settled fixture at outputs observed in the transient.
The previously cited 79.47 dB was a reviewer's finite-gain scenario.
Demonstrating corner SNDR requires a model of the amplitude dependence
over the actual trajectory, the remaining nonidealities and the DR-001
cross-check. Increasing `C1` also increases the demanded swing.

## Operator disposition of §5.4

[DR-003](DR-003-sibling-reuse.md) identifies the sibling amplifier's output
as **single-ended** and cites its ≈1.39 Vpp as a sizing reference. This
establishes the physical meaning of the borrowed figure. Applying it as a
per-node grade to this fully differential OTA requires the operator's
conditional clarification. For the shipped netlist the largest positive-node
spans are 1.276 Vpp (`o1p`) and 0.808 Vpp (`o2p`). These ungraded spans
cover one side of each stage and do not establish linearity.

The operator required simulated linearity at the recorded swings before
changing the grade. The slow corners compress, so step 3 applies. The
result has been reported on #148. The bench continues to grade both
differential spans against 1.39 Vpp, and **0/7 anchors pass**. The operator
retains the decision on the residual swing and SNDR risk. Issue #407 tracks
the input-feedforward alternative and further coefficient evaluation.
[Operator ruling](https://github.com/2AMLogic/sky130-sigma-delta-adc/issues/148#issuecomment-6942682368) ·
[Step-3 report](https://github.com/2AMLogic/sky130-sigma-delta-adc/issues/148#issuecomment-7050368048)

## Design gap: swing budget not closed

The rescale does **not** close the §5.4 swing budget. With `C1 = C2 = 0.3`
both integrators still exceed the 1.39 Vpp differential grade at all seven
DR-002 anchors (0/7 pass), and the slow corners compress the OTA. This is a
design gap in the proposed circuit, not only a residual risk for the operator
to accept; corner SNDR for the rescaled loop is open (the 83.40 dB figure is
the ideal behavioural model). Levers that could close it, none yet evaluated
at transistor level:

1. A lower `C1`/`C2` pair or an asymmetric pair. Lowering `C1` cuts the
   demanded swing but reduces the signal coefficient; the sweeps above show
   no tested pair meets both the swing grade and the SNDR line.
2. The input-feedforward structure tracked by #407, which removes the input
   term from the integrator states.
3. A wider-swing OTA output stage (more headroom per node) from the sibling
   amplifier or a local redesign, per DR-003.
4. A supply or common-mode change at the block boundary (DR-005), which
   needs the operator.
5. Re-grading §5.4 per node (single-ended span) instead of differentially,
   which needs the operator's clarification and a decision record.

The choice among these stays with the operator; this record does not select
one.

## Consequences

- Ideal model B at `C1 = C2 = 0.3`, re-measured after merging main (N = 2^16,
  −6 dBFS, 1,639 cycles, 1.2207 Hz/bin, 20 kHz band, source B, simulated):
  [ideal run](../../sim/bmodel/records/20261205T044651Z-f8b2fa44.json) 83.39 dB
  and [corrected decomposition](../../sim/bmodel/records/20261207T235655Z-ceiling-gap-f8b2fa44.json)
  (brick wall 82.02 dB, single-bit loop 6.21 dB, `sinc^3` −1.37 dB).
  The effective quantizer gain is 4.594. No scalar gain gives this loop the
  unscaled noise transfer function `(1−z⁻¹)²`. Cancelling the first delay in
  its denominator requires `C2·g = 2`, leaving `2·C1 − 1 = −0.4` on the
  second delay. At 0.50/0.50, gain 4 cancels both. This corrects the exact
  gain of 11.11 reported in the [December 5 decomposition](../../sim/bmodel/records/20261205T044657Z-ceiling-gap-f8b2fa44.json). The
  0.50/0.50 figures in DR-007 and DR-011 (85.02/86.26 dB, 3.20/−1.24 dB) and
  their records stay as the superseded loop's evidence and are not edited.
- The old `sim/modulator-tran/record.json`, `record-long.json` and their
  samples, the B-model `corners/`, short and long `xcheck-record*.json` and
  `xcheck-sides*/`, and `item5-model-run.json` describe the 0.50/0.50
  loop or use its T inputs. That includes the long DC-excluded cross-check
  and seed-spread analysis. The rescaled loop needs fresh, matched evidence
  under #264. The attestation envelopes bind the shipped file bytes. Their
  existing row-2 citations still point to the earlier circuit.
- The 2 pF integrator settling, charge-injection and noise results and their
  derived B parameters also require reevaluation under #264. The OTA step
  bench uses its original load. The two-load OTA swing fixture above covers
  settled gain only.
- Schematic/netlist freshness is checked by the native
  `klt netlist --check` (the repo-local `check_analog_netlists.py` was retired
  in #474). It passes for both changed cells at this head. Physical capacitor area and
  post-layout parasitics remain to be verified at layout.
