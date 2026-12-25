# DR-019: The decimator's block-boundary I/O timing budget

- **Status**: proposed; this record is not ratified by the pull request that
  carries it (issue #560 leaves ratification out of scope)
- **Date**: 2026-12-25
- **Decided by**: Builder agent, issue #560
- **Extends**: [DR-008](DR-008-digital-timing-corners.md) item 3 and
  [DR-015](DR-015-domain-crossing.md) Consequences.

## Context

DR-008 item 3 left the decimator's input and output delay budget to the
assembled top, and DR-015 records that the top now exists. Without a budget the
17 outputs are unconstrained at every corner. `din` and `rst` are not reported
as unconstrained even without one, because register-to-register paths reach
the flops they feed, so they are declared and reported explicitly here.

All delays are relative to the rising edge of `clk` at the block boundary. The
decimator's clock insertion delay is timed from its own routed tree
(propagated clock), so it is not part of any number below.

## Decision

| Port | Constraint | Value (ns) | Source |
|---|---|---|---|
| `din` | input max delay | 10.0 | derived, plus a proposed allowance |
| `din` | input min delay | 1.0 | derived |
| `rst` | input max delay | 97.65625 | proposed interface choice |
| `rst` | input min delay | 2.0 | proposed interface choice |
| `dout[15:0]`, `dout_valid` | output max delay | 97.65625 | proposed interface choice |
| `dout[15:0]`, `dout_valid` | output min delay | 0.0 | proposed interface choice |
| `dout[15:0]`, `dout_valid` | output load | 0.05 pF | proposed interface choice |

### `din`

- **Max, 10.0 ns.** In the comparator loop bench
  ([`sim/comparator-decision/record.json`](../../sim/comparator-decision/record.json),
  `variants.loop`, 45 corners, pre-layout) each clock `k` records the `phi1`
  rise (`tphi1_k`) and the delay from it to `dp`/`dn` (`tdec_k`). The bench
  clock's rising 50 % crossing is at `10.1 ns + k × 195.3125 ns`. Over every
  decision that changes the output (`flip_k`), the latest `clk`-to-`dp`/`dn`
  time is **6.599 ns**, at `sf`, 1.62 V, −40 °C. `bs` is buffered from the
  same latch by inverters but is not the measured node. The latest `bs` edge
  in the two transient records below is 4.464 ns, on the seven anchor corners
  only, which do not include that slowest corner.
  The remaining **3.4 ns is a proposed allowance**, not a measurement. It
  covers the step from `dp`/`dn` to `bs`, wiring not in the pre-layout deck and
  the DR-015 crossing, whose edges are not simulated.
- **Min, 1.0 ns.** The earliest `bs` edge after the `clk` rising edge in
  [`sim/modulator-tran/record.json`](../../sim/modulator-tran/record.json) and
  [`record-long.json`](../../sim/modulator-tran/record-long.json)
  (`corners.*.bs_edge_times_s` modulo the period, less 10.1 ns) is
  **1.007 ns**, at `ff`, 1.98 V, −40 °C, rounded down. These are pre-layout
  records on seven anchor corners. No allowance is added: wiring and the
  crossing are expected to delay `bs`, which only helps hold, but neither that
  nor the clock arrival difference between the two blocks is simulated.

### `rst`: timed, not excepted

`rst` is a synchronous reset sampled on the rising edge of `clk`
(`rtl/decimator.v`). Its release decides which cycle the frame counter starts
on, so a false path would hide a real requirement. **Proposed contract**: the
user changes `rst` no earlier than 2.0 ns and no later than half a period
(97.65625 ns) after the rising edge of `clk`. Driving it from the falling edge
is outside this window, because it lands at half a period plus the driver's
own delay.

### `dout` and `dout_valid`: what the user may assume

**Proposed contract**: with at most 0.05 pF on each pin, the outputs are
settled within half a period (97.65625 ns) of the rising edge of `clk`, and do
not change before that edge. A receiver on the same `clk` may capture on the
following rising edge and has half a period for its own wiring and logic.

### How it is run

The budget is in `layout/digital/sta_io_request.json`, which is
`sta_spef_request.json` plus these constraints. **This departs from DR-008
item 3**, which says `sta_request.json` gains the delays: a separate request
keeps the two register-to-register reports, one of which the T1 item-5 citation
names, unchanged until this record is ratified.

`python3 layout/digital/run_sta_io.py` writes
`layout/digital/sta-io-decimator.report.json` and the negative control
`sta-io-decimator.negative-control.report.json`, whose request
(`sta_io_control_request.json`) differs only in an output max delay of 200 ns.
The control reports 17 setup violations at every one of the ten corners.

## Results

The figures are those of the DEF re-routed for #559; the record as first proposed
quoted the DEF at `716f629`, whose `din` hold slack was −0.059 and −0.358 ns at the
two missing corners.

`constraint_completeness.status` is `"complete"` at all ten DR-008 corners.
Slack in ns, with parasitics. The output columns are the worst of the 17 ports.

| Corner | `din` setup | `din` hold | `rst` setup | `rst` hold | outputs setup | outputs hold |
|---|---|---|---|---|---|---|
| `tt_025C_1v80` | 183.523 | 0.449 | 95.191 | 1.830 | 96.330 | 1.131 |
| `tt_100C_1v80` | 183.501 | 0.470 | 95.268 | 1.847 | 96.367 | 1.140 |
| `ss_100C_1v60` | 181.568 | -0.021 | 92.982 | 1.692 | 95.187 | 2.160 |
| `ss_n40C_1v60` | 181.595 | -0.309 | 91.943 | 1.471 | 94.668 | 2.376 |
| `ss_n40C_1v76` | 182.553 | 0.060 | 93.492 | 1.645 | 95.472 | 1.767 |
| `ff_100C_1v65` | 183.791 | 0.561 | 95.698 | 1.840 | 96.580 | 0.948 |
| `ff_n40C_1v65` | 183.763 | 0.493 | 95.440 | 1.791 | 96.442 | 0.988 |
| `ff_n40C_1v76` | 183.952 | 0.565 | 95.744 | 1.833 | 96.596 | 0.871 |
| `ff_100C_1v95` | 184.120 | 0.659 | 96.114 | 1.895 | 96.802 | 0.762 |
| `ff_n40C_1v95` | 184.173 | 0.649 | 96.080 | 1.882 | 96.778 | 0.732 |

**Hold at `din` is not met** at `ss_100C_1v60` (−0.021 ns) and `ss_n40C_1v60`
(−0.309 ns). The 1.0 ns minimum comes from the fastest corner of the modulator
and is applied to the slowest corners of the decimator. `ss_n40C_1v60` would
meet hold if `din` changed no earlier than 1.309 ns after `clk`; the earliest
edge in the `ss` 1.62 V anchor records is 2.30 ns. That comparison is
arithmetic on pre-layout data, not a timed result, and this record does not use
it to clear the violation. It is tracked in #562.

## What this record does not claim

- **Not signoff of the boundary.** Two corners miss hold, and no verdict or
  citation changes. T1 item 5 still cites the register-to-register report.
- **Nothing about the crossing's edges, clock jitter or clock uncertainty.**
  None is modelled. `din` and `rst` carry no input transition, so their slew is
  the engine's ideal default. The DR-015 wires are outside the timed DEF.
- **Not a metastability bound.** The comparator's decision time grows without
  limit as its input approaches the trip point. 6.599 ns is the latest among
  the decisions the bench observed.
- **Not 45-corner coverage** of the decimator: DR-008's ten corners and its
  declared gap stand.

## Alternatives considered

- **Add the delays to `sta_request.json`**, as DR-008 item 3 words it.
  Deferred until ratification, for the reason under "How it is run".
- **Lower hold pressure by raising the `din` minimum to the `ss` value.**
  Rejected: one request applies one minimum to every corner, and choosing it to
  clear the slow corners would claim 2.30 ns at corners where 1.007 ns was
  recorded.
- **Except `rst` with `false_path_from`.** Rejected, see above.

## Spec lines affected

None. No value of [`modulator-adc.md`](../modulator-adc.md) changes.

## Consequences

- A re-routed decimator (#559) or a regenerated modulator invalidates the
  report or the `din` numbers; `layout/digital/test_run_sta_io.py` fails on a
  changed DEF, SPEF, request or source figure.
- Ratification would let the item-5 citation move to the boundary report,
  once #562 is settled.
