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

`P_ana` (VDDA plus both reference sources), 4096-clock transistor-level
transient, seven DR-002 anchors with VCLK swept with VDDA. Row 13 limit: 1 mW.

| Anchor | 5 µA shared (corrigendum 01) | 10 µA shared (this) |
|---|---|---|
| tt / 1.800 V / 27 °C | 0.478 mW | 0.787 mW |
| ss / 1.620 V / −40 °C | 0.408 mW | 0.680 mW |
| ss / 1.620 V / 125 °C | 0.418 mW | 0.702 mW |
| ff / 1.980 V / −40 °C | 0.542 mW | 0.876 mW |
| ff / 1.980 V / 125 °C | 0.587 mW | **0.936 mW** (worst) |
| sf / 1.800 V / 27 °C | 0.477 mW | 0.786 mW |
| fs / 1.800 V / 27 °C | 0.483 mW | 0.795 mW |

All seven anchors are within row 13 at 10 µA (range 0.680–0.936 mW). This is
seven-anchor coverage, not the 45-corner grid. The noise bench, which does
cover the grid, reads a VDDA-only draw of **1.008 mW at
`fs`/1.980 V/125 °C, above 1 mW**; that corner is not an anchor, so the
transient does not check it, and row 13 is not shown to hold over the full grid.
The nominal anchor reproduces the earlier provisional 0.787 mW local run.
[10 µA transient](../../sim/modulator-tran/record-long-ib10u.json) ·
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

The full 45-corner DR-002 grid at 10 µA (simulated), with the method and DR-009
lines of `sim/modulator-noise`.

| Amplifier line, converter input | Pass / fail / unresolved | Range over 45 corners | Margin | Line |
|---|---|---|---|---|
| 1/f, both OTAs, 1.2207 Hz–20 kHz | 0 / **45** / 0 | 8.10e-9 to 1.56e-8 V² | −17.5 to −20.4 dB | 1.43e-10 V² |
| thermal + shot, φ2 switches once | 0 / 0 / **45** | 2.45e-10 to 8.64e-10 V² | +2.6 to −2.8 dB | 4.5e-10 V² |

The thermal + shot point estimate is over the line at 29 of 45 corners, but
the fold bracket (1.3e-11 to 1.70e-9 V² across the grid) leaves every corner
unresolved. Stage 2 contributes under 0.1 % of stage 1. Per-corner grades,
stage contributions, margins and fold bounds are in the record.
[10 µA grid](../../sim/modulator-noise/record-i539-ib10u.json) ·
[5 µA grid](../../sim/modulator-noise/record-i143.json)

The bench's clocked transient also reads the VDDA draw alone (no reference
sources): 0.660 mW (`fs`/1.620 V/−40 °C) to **1.008 mW at
`fs`/1.980 V/125 °C, above the 1 mW of row 13** at that corner. Row 13's
`P_ana` adds the reference sources, so it is at least this large there.

## Assembled transient

Seven anchors, 4096 clocks (0.8 ms window), −6 dBFS at 15 kHz. In-band SNDR
uses a 4-term Blackman-Harris window, 1250 Hz bins, signal bins 8–16 and noise
bins 5–7. T is the transistor-level transient (no device noise); B is model B
at seed 1 on the same input. The verdict is DR-001's 3 dB gate over B seeds
1–20.

| Anchor | T (dB) | B seed 1 (dB) | SNDR verdict | Span difference int1 / int2 (limit 10 %) | Swing int1 / int2 (Vpp diff.) |
|---|---|---|---|---|---|
| tt / 1.800 V / 27 °C | 79.35 | 75.69 | indeterminate | 7.4 / **15.6** % | 3.37 / 2.28 |
| ss / 1.620 V / −40 °C | 60.09 | 75.85 | **robust fail** | **21.3 / 19.8** % | 3.15 / 2.17 |
| ss / 1.620 V / 125 °C | 58.59 | 75.26 | **robust fail** | **24.7 / 23.8** % | 3.04 / 2.00 |
| ff / 1.980 V / −40 °C | 107.12 | 76.73 | **robust fail** | 2.0 / 7.4 % | 3.57 / 2.39 |
| ff / 1.980 V / 125 °C | 82.90 | 75.34 | indeterminate | 6.7 / **12.8** % | 3.48 / 2.30 |
| sf / 1.800 V / 27 °C | 79.42 | 77.00 | indeterminate | 5.2 / 7.9 % | 3.46 / 2.37 |
| fs / 1.800 V / 27 °C | 78.05 | 75.12 | indeterminate | 1.6 / 0.5 % | 3.34 / 2.25 |

- **No anchor is cross-checked**: three robust fails, four indeterminate.
- Both `ss` anchors read about 59–60 dB at transistor level, below the 80 dB
  target and the 70 dB fallback. The 5 µA record also read low there
  (60.9 and 65.8 dB). The cause is not identified by this run.
- Three noise bins make these coarse estimates. The 107 dB at
  `ff`/−40 °C is not a resolution claim.
- **Row 11 fails at all seven anchors** on integrator differential swing
  (limit 1.39 Vpp), so every anchor grades `fail`.
- **B parameter applicability.** The committed corner parameters predate this
  characterization: OTA gain, integrator settling (`record-i92.json`, an
  earlier cell and bias), charge injection, noise and comparator values were
  not re-extracted at 10 µA, and second-stage settling residual is not
  modelled. A disagreement here therefore does not isolate the model from its
  parameters, and no B number is validated at 10 µA.

[T record](../../sim/modulator-tran/record-long-ib10u.json) ·
[cross-check](../../sim/bmodel/xcheck-record-long-ib10u.json)

## Open

- **`int2` misses 1e-4** under its 1.1 pF load bound. The level is not
  relaxed. The follow-on decision is filed as issue #586.
- The model-B cross-check does not pass at any anchor, and the `ss` SNDR
  shortfall is unexplained.
- `sim/modulator-load-check` and `sim/modulator-pex` still drive 5 µA, and the
  OTA DC-gain and comparator benches were not re-examined here.
