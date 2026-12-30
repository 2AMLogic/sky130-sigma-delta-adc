# DR-005 corrigendum 03 — second-stage load for the settling grade

Proposed for ratification on merge of the issue #586 change. It replaces the
`int2` load basis used by [corrigendum 02](DR-005-corrigendum-02.md). The
10 µA shared bias, the 1e-4 level, the 97.66 ns aperture, the netlists and the
modulator pinout are unchanged.

## Decision

Grade `int2` settling against the load it drives in the assembled modulator,
not against the 1.1 pF per-side bound. **No second-stage change is made.**

## The load

In `design/modulator/modulator.spice`, `o2p`/`o2n` connect to the comparator
inputs and to no other block. No next-stage sampling capacitor hangs on them,
and the feedback DAC is driven by the comparator's logic outputs. In the
integrate phase (`phi2`) the comparator clock (`phi1`) is low, so the latch is
in reset and the preamplifier is static.

| Part, per side | Value | Source |
|---|---|---|
| Wiring on `o2p`/`o2n` | 119.0 / 119.5 fF | layout extraction `sim/modulator-pex/modulator.pex.spice` (ground plus coupling, `o2p`–`o2n` counted twice) |
| Comparator input, charge over the 0.45 V step | 32 to 65 fF | simulated, 45 corners |
| Comparator input, peak instantaneous current / ramp rate | 92 to 268 fF | same run |

The old bound was 100 fF of parasitics plus a 1 pF placeholder for a next-stage
capacitor or comparator input. The comparator's part is over 3.7 times smaller
than the placeholder, even on the peak figure.

## Settling

Full DR-002 grid, 5 µA per OTA, integrator `6857c4ca`, OTA `7f4724e9`,
simulated. The load is the comparator netlist itself plus a wiring capacitor,
with its clock falling together with the `phi2` rise.

| `int2` load per side | Pass | Worst `err_phase` | Worst `t_1e4` |
|---|---|---|---|
| comparator + 0.12 pF (extracted, rounded up) | **45/45** | 6.38e-5 at `ss`/1.620 V/−40 °C | 93.6 ns |
| comparator + 0.25 pF (about 2x extracted) | **45/45** | 9.70e-5 at `ss`/1.620 V/−40 °C | 97.3 ns |
| 1.1 pF bound, no comparator (corrigendum 02) | 13/45 | 1.43e-3 at `fs`/1.620 V/125 °C | 128.1 ns |

Both reference-validity gates hold at all 90 new points.
[Load and settling record](../../sim/int2-load/record-i586-int2-load.json)

## What this does not show

- **The margin is small at the worst corner.** `t_1e4` is 4.0 ns inside the
  phase with the extracted wiring, and 0.4 ns inside it with 0.25 pF. A change
  to the comparator, the second-stage layout or the OTA needs this grid again.
- The circuit is the schematic. The wiring is one capacitor to ground per side
  from a first-order extraction that models no lateral coupling; the 0.25 pF
  case is an allowance for that, not an extraction of it.
- The stimulus is corrigendum 02's: a 0.9 V differential step from reset.
  Larger steps and non-zero starting outputs are not simulated.
- The other items open in corrigendum 02 (noise, swing, the model-B
  cross-check) are unaffected.
