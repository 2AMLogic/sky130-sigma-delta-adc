# DR-005 corrigendum 02 — 10 µA shared OTA bias

Proposed for ratification on merge of the issue #539 change. It replaces the
bias level of [corrigendum 01](DR-005-corrigendum-01.md); the pinout, the
single shared input and the two matched `XMB1` diodes are unchanged.
Operator ruling on issue #539 (2026-12-12, round `20261212-r41`, `r41-f09`,
option a).

## Decision

Drive the modulator's one `ibias` input with **10 µA nominal**, 5 µA to each
OTA. DR-005's ±10 % source accuracy applies to the total. The per-device split
under mismatch is uncharacterized. The 97.66 ns aperture and the 1e-4 settling
level are unchanged.

No netlist changes: `ibias` is a boundary input, so the change is the source
value in the benches.

## Power against spec row 13

All figures are simulated, not measured.

| Quantity, tt / 1.800 V / 27 °C | 5 µA (corrigendum 01) | 10 µA (this) | Row 13 limit |
|---|---|---|---|
| `P_ana`, 4096-clock transient, VDDA + references | 0.478 mW | 0.787 mW (provisional) | 1 mW |
| VDDA draw, noise bench clocked transient | 0.458 mW | 0.768 mW | — |

The 10 µA `P_ana` is a provisional estimate from one local nominal run. The
executed request and original simulator report are unavailable, so the
request, netlists and PDK used for that result could not be verified. Row 13
at 10 µA still needs a bound nominal rerun and the remaining anchors.
At 5 µA the seven-anchor range was 0.408–0.587 mW.
[10 µA transient](../../sim/modulator-tran/record-long-ib10u-tt.json) ·
[5 µA transient](../../sim/modulator-tran/record-long.json)

## Settling

| Stage (load per side) | 45-corner grid at 5 µA per OTA | Worst `err_phase` | Nominal tt/1.800 V/27 °C |
|---|---|---|---|
| `int1` (0.1 pF) | **45/45** | 5.17e-5 at `ss`/1.620 V/−40 °C | 2.88e-6 (passes) |
| `int2` (1.1 pF bound) | **13/45**, 32 miss | 1.43e-3 at `fs`/1.620 V/125 °C | 0.000105 (misses) |

`int1` meets the level at every corner, with both reference gates satisfied at
all 45. `int2` passes 9/15 corners at −40 °C, 4/15 at 27 °C and 0/15 at
125 °C. The two grids are separate single-stage records on the same cell
(`6857c4ca`); each names the other stage as missing and so reads `pass: false`.
[`int1` grid](../../sim/integrator-settling/record-i539-5uA-int1-6857c4ca.json) ·
[`int2` grid](../../sim/integrator-settling/record-i539-5uA-int2-6857c4ca.json) ·
[nominal probe, both stages](../../sim/integrator-settling/probe-i539-5uA-tt-6857c4ca.json)

## Noise

Nominal corner only (tt/1.800 V/27 °C), with the method and DR-009 lines of
`sim/modulator-noise`. The 45-corner regrade is **not run**: the fleet did not
deliver all three grids.

| Amplifier line, converter input | 5 µA | 10 µA | Line |
|---|---|---|---|
| 1/f, both OTAs, 1.2207 Hz–20 kHz | 1.136e-8 V² (−19.0 dB, fail) | 1.133e-8 V² (−19.0 dB, fail) | 1.43e-10 V² |
| thermal + shot, φ2 switches once | 5.00e-10 V² (−0.46 dB, unresolved) | 5.54e-10 V² (−0.90 dB, unresolved) | 4.5e-10 V² |

The thermal point estimate is 0.44 dB worse at the higher bias; its fold
bracket (2.4e-11 to 1.09e-9 V²) still spans the line.
[10 µA record](../../sim/modulator-noise/record-i539-ib10u-tt.json) ·
[5 µA grid](../../sim/modulator-noise/record-i143.json)

## Assembled transient

At tt, 4096 clocks, −6 dBFS at 15 kHz, 4-term Blackman-Harris, 1250 Hz bins
(signal bins 8–16, noise bins 5–7), the transistor-level in-band SNDR is
79.35 dB at 10 µA against 82.77 dB at 5 µA. Model B's seed-1 value is
75.69 dB in both. Over seeds 1–20 the 3 dB cross-check stays
**indeterminate** (12/20 within the gate; 11/20 before), and the integrator-2
span leg still fails (15.6 % against 10 %). Three noise bins make this a
coarse estimate, so the 3.4 dB difference between the two biases is not
established as a bias effect. Model B's side uses the committed tt corner
parameters, extracted at 5 µA per OTA on an earlier cell; its second-stage
settling residual is not modelled. Integrator-1 differential swing is
3.37 V peak-to-peak (3.45 V before): row 11 still fails.
[Cross-check](../../sim/bmodel/xcheck-record-long-ib10u-tt.json)

## Open

- **`int2` misses 1e-4** under its 1.1 pF load bound. The level is not
  relaxed. The follow-on decision is filed as issue #586.
- Not yet run at 10 µA, and owed by issue #539: the `int1` 45-corner settling
  grid, the 45-corner noise regrade and the seven-anchor long transient.
- `sim/modulator-load-check` and `sim/modulator-pex` still drive 5 µA, and the
  OTA DC-gain and comparator benches were not re-examined here.
