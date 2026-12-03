# DR-007: Comparator trip bracketing at `sf`/1.620 V/−40 °C

- **Status**: proposed. The operator's approval of the PR that lands this record ratifies it (issue #150).
- **Date**: 2026-11-15, updated 2026-12-03 with a probe on the revised modulator.
- **Evidence class**: simulated, transistor-level ngspice with the PDK pinned in `sim/pdk.json`.

## Decision

Keep the failed corner on the 2026-11-13 grid. Its comparator stayed low
through the delivered staircase, so that run supplies neither a separate
offset nor a hysteresis bound at the corner. On the revised modulator the
same deck brackets both transitions at this corner. Keep the original step
size and clock count for this corner. A new grid on that modulator is needed
to establish its PVT coverage.

## The same staircase on two netlists

The trip deck opens the feedback loop by nulling the reference differential,
commands a 500 µV step, and samples the held integrator-2 output (`o2d`)
50–80 ns after each clock edge. The probes use the same deck (SHA-256
`b6d0c533…`), comparator, OTA, PDK and ngspice-47. Both probe logs report a
singular-matrix diagnostic. Each probe retains the per-clock comparator
output (`cmpd`), latched decision (`dd`) and both integrator outputs.

| At `sf`/1.620 V/−40 °C | Historical modulator `3a7b0cec…` | Revised modulator `d07a9014…` |
|---|---:|---:|
| Held `o2d`, graded rising sweep (clocks 4 → 12) | −6.909 → −1.410 mV | −1.729 → +2.209 mV |
| Held `o2d` at turnaround (clock 13) | −0.842 mV | +2.692 mV |
| Delivered falling span (clocks 14 → 23) | −1.505 mV | −4.480 mV |
| First rising / falling decision | none / already low | clock 8 / clock 19 |
| Failed grid checks at this corner | `flip_up`, `k_dn`, `step_dn` | none |

[Historical probe](../../sim/comparator-decision/trip-probe-i150.json) ·
[Revised-netlist probe](../../sim/comparator-decision/trip-probe-i150-d07a9014.json) ·
[Grid record](../../sim/comparator-decision/record.json)

*Note:* in both committed probe files the `designed_o1d_V` column and the
`o1d_held_minus_designed_V` list are aligned one clock early (a runner defect
fixed afterwards; the files are append-only). Their per-clock `o1d` error at
transition clocks is an alignment artefact, not a delivered-stimulus error;
this record uses only the plateau readings, which do not depend on it.

**Historical result.** At all 24 sampled clocks both outputs were low.
The largest held differential **in the graded rising sweep** was
−1.409573 mV at clock 12. The historical probe's `max_o2d_presented_V`
uses that window, which excludes startup and turnaround. When the falling
detector opened it immediately found an already-low decision. Its timestamp
fell 0.1 ns before clock 13, giving `k_dn = 12` outside the 15…23 gate.
That made `step_dn` equal the rising step (+576.4 µV). The two identical
sentinel trip readings produce an apparent offset of +1.41 mV. The gate
excludes it. The probe reproduces all 14 grid readings, including the six
flip, time and clock readings exactly.

In Model B, staying low at input `x` implies `x + offset ≤ h/2`. The
observation constrains the combination `h/2 − offset`. With unknown
hysteresis it supplies no independent offset or hysteresis bound.

**Revised result.** Both outputs went high at clock 8 and low at clock 19.
The rising trip lies between the previous and tripping held inputs
(−236 and +257 µV), and the falling trip between +171 and −327 µV
(values rounded). The local steps at the flips were +492.8 and −497.8 µV.
Using the grid's midpoint convention gives a single-corner offset estimate
of +34.7 µV with ±249 µV staircase resolution. The trip separation gives a
hysteresis upper bound of 584 µV, rounded outward. This probe covers one
corner. Combining its result with 44 corners from a different circuit
would not establish 45/45.

## Which settling evidence applies

The historical probe shows that the delivered stimulus missed its targets.
Integrator 1 held about +1.367 mV during the rising ramp and −0.415 mV
during the falling ramp, against +1 and −1 mV respectively. The falling
steps were −165 to −170 µV. Those held voltages establish what reached the
comparator. They do not isolate a settling mechanism.

At commit `c7eab8d`, the modulator hashes to `3a7b0cec…` and its embedded
`.subckt integrator` matches the standalone #92 cell (`18fc5147…`). The
often-cited as-built settling record used the **earlier** cell
`6db03e9b…`. Its failures cannot diagnose the later trip grid. The
matching #92 settling run passed both load cases at this corner, as did
the separate #129 and #147 variants. The criterion was `err_phase ≤ 1e-4`.

| Standalone integrator run | Cell SHA-256 | `int1` error | `int2` error |
|---|---|---:|---:|
| [As-built](../../sim/integrator-settling/record.json) | `6db03e9b…` | 0.4854 | 0.4973 |
| [#92, historical grid cell](../../sim/integrator-settling/record-i92.json) | `18fc5147…` | 1.103e-6 | 6.603e-5 |
| [#129, input switch change](../../sim/integrator-settling/record-i129.json) | `00df9de0…` | 1.072e-6 | 6.657e-5 |
| [#147, Sci/Scr switch change](../../sim/integrator-settling/record-i147.json) | `dee9bbd2…` | 5.143e-7 | 6.849e-5 |

The revised modulator includes both switch changes. Its standalone cell
hashes to `6857c4ca…`, distinct from each of those settling records. The
revised trip result above comes directly from the embedded circuit. These
two probes do not separate the effects of the individual switch changes.

## Consequences

- The historical grid brackets 44/45. It keeps `pass = false` and names
  `sf/1.620V/-40C` in `corners_without_a_bracketed_trip`. Decision time
  passed at 45/45 on that grid. The two claims are graded independently.
- Across the 44 historical brackets, the largest systematic offset
  estimate is 1.013e-04 FS (121.6 µV) with resolution ±2.09e-04 FS
  (±251 µV). The hysteresis upper bound is 5.81e-04 FS, rounded outward.
  Model B's inputs come from those historical brackets. The narrow sweep
  at `ss`/1.620 V/−40 °C, for example, yields a +0.994 µV offset estimate
  with ±3.30 µV resolution and solver diagnostics. These figures describe
  deterministic PVT simulations.
- Extra clocks, larger steps and a coarse/fine sweep were alternatives if
  the revised circuit still missed a transition. Both transitions now fall
  inside the existing windows. Any future claim about the full operating
  range requires all corners on one netlist. DR-002's grid and the
  DR-003 comparator cell continue to apply.
