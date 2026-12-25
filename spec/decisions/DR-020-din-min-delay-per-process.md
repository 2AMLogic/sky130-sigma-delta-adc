# DR-020: The decimator's `din` minimum input delay is stated per corner group

- **Status**: proposed; ratified when the pull request carrying it (issue #562)
  is Judge-approved and merged
- **Date**: 2026-12-25
- **Decided by**: Builder agent, issue #562
- **Amends**: [DR-019](DR-019-decimator-boundary-io-budget.md) (proposed), the
  `din` input **min** delay only. Its other rows are unchanged.

## Context

DR-019 applies one `din` minimum, 1.0 ns, at all ten DR-008 corners. It is the
earliest clock-to-bitstream edge at `ff`, 1.98 V, −40 °C. With it, hold at
`din` is missed by 0.059 ns at `ss_100C_1v60` and 0.358 ns at `ss_n40C_1v60`.

[DR-008](DR-008-digital-timing-corners.md) declares those two libraries as
stand-ins for `ss` at 1.62 V, 125 and −40 °C
([layout/README.md](../../layout/README.md)). The committed transient records
simulated the bitstream at exactly those two points.

## Decision

The ten corners are timed in two requests, which differ from
`sta_io_request.json` only in their corner list and the `din` minimum.

| Group | Earliest `bs` edge after `clk` (ns) | Source (`sim/modulator-tran/`) | `din` min (ns) |
|---|---|---|---|
| `ss1v60` | 2.298 | `record-long.json` `ss/vclk=1.620_vdda=1.620V/-40C` | 2.2 |
| `rest` | 1.007 | `record-long.json` `ff/vclk=1.980_vdda=1.980V/-40C` | 1.0 |

- **`ss1v60`** is `ss_100C_1v60` and `ss_n40C_1v60`. Its minimum is the earliest
  edge over `record.json` and `record-long.json` at `ss`, 1.62 V, 125 and
  −40 °C.
- **`rest`** is the other eight corners, which keep DR-019's value: the earliest
  edge over every corner of both records. `ss_n40C_1v76` is in this group,
  because no `ss` edge is recorded near 1.76 V.
- Both minima are rounded down to 0.1 ns.

**What the measurement is.** `bs_edge_times_s` modulo 195.3125 ns, less the
10.1 ns of the first rising `clk` edge: a **pre-layout** transistor-level
transient of the closed loop, **simulated**, not measured. It **does not include
the DR-015 crossing**, or the decimator's load on `bs`.

**The voltage pairing.** The edges are at 1.62 V and the two libraries are at
1.60 V. A lower supply slows the modulator's path, so the 1.62 V figure is
expected to be a lower bound at 1.60 V. The temperature pairing at the hot
corner (125 °C edge, 100 °C library) is DR-008's.

`python3 layout/digital/run_sta_din.py` derives the two requests from the
records and writes `sta-io-din-decimator.{ss1v60,rest}.report.json`.

## Results

Slack in ns, with parasitics, on the DEF and SPEF DR-019 timed. The first
column is DR-019's report; the rest are this record's. The output columns are
the worst of the 17 ports.

| Corner | `din` hold, DR-019 | `din` hold | `din` setup | `rst` setup | `rst` hold | outputs setup | outputs hold |
|---|---|---|---|---|---|---|---|
| `tt_025C_1v80` | 0.425 | 0.425 | 183.539 | 94.459 | 1.946 | 96.316 | 1.155 |
| `tt_100C_1v80` | 0.447 | 0.447 | 183.516 | 94.581 | 1.977 | 96.353 | 1.165 |
| `ss_100C_1v60` | -0.059 | 1.141 | 181.592 | 91.445 | 1.939 | 95.168 | 2.200 |
| `ss_n40C_1v60` | -0.358 | 0.842 | 181.625 | 89.743 | 1.596 | 94.644 | 2.408 |
| `ss_n40C_1v76` | 0.022 | 0.022 | 182.581 | 92.002 | 1.761 | 95.452 | 1.794 |
| `ff_100C_1v65` | 0.541 | 0.541 | 183.805 | 95.142 | 1.990 | 96.568 | 0.969 |
| `ff_n40C_1v65` | 0.470 | 0.470 | 183.778 | 94.766 | 1.923 | 96.430 | 1.007 |
| `ff_n40C_1v76` | 0.544 | 0.544 | 183.965 | 95.187 | 1.955 | 96.584 | 0.890 |
| `ff_100C_1v95` | 0.642 | 0.642 | 184.132 | 95.702 | 2.028 | 96.792 | 0.780 |
| `ff_n40C_1v95` | 0.631 | 0.631 | 184.185 | 95.648 | 1.994 | 96.767 | 0.750 |

No setup or hold violation at any corner. `sta_io_request.json` and its report
are unchanged, and still read −0.358 ns at `ss_n40C_1v60`: the negative control.

## What this record does not claim

- **Not a bound over all inputs.** The records show the comparator only the
  overdrives the closed loop presented during them.
- **Nothing about the crossing.** It delays `bs`, which helps hold. It also
  carries `clk`: the arrival difference between the two blocks is not
  simulated. The 0.842 ns of slack at the tighter corner is the margin left for
  it and for layout parasitics of the modulator.
- **Nothing new for `ss_n40C_1v76`.** Its 0.022 ns rests on the 1.0 ns floor
  taken from `ff`.
- **Not signoff of the boundary.** No T1 citation or verdict changes.

## Alternatives considered

- **A targeted crossing simulation at the ten library points.** Not done: the
  batch fleet refused the grid for capacity (`batch_no_capacity`), and the
  records already hold the two points the failing corners stand in for.
- **One 2.2 ns minimum for all corners.** Rejected: `ff` records an edge at
  1.007 ns.
- **Delay the `din` path and re-route.** Not needed for hold under the recorded
  edges, and it would lapse DR-015.

## Spec lines affected

None. No value of [`modulator-adc.md`](../modulator-adc.md) changes.

## Consequences

- A re-routed decimator (#559) or a regenerated modulator record invalidates
  these reports; `layout/digital/test_run_sta_din.py` fails on a changed DEF,
  SPEF, request or record.
