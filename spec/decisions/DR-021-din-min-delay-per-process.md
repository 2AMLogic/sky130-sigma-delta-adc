# DR-021: The decimator's `din` minimum input delay is stated per corner group

- **Status**: proposed; ratified when the pull request carrying it (issue #562)
  is Judge-approved and merged
- **Date**: 2026-12-25
- **Decided by**: Builder agent, issue #562
- **Amends**: [DR-019](DR-019-decimator-boundary-io-budget.md) (proposed), the
  `din` input **min** delay only. Its other rows are unchanged.

## Context

DR-019 applies one `din` minimum, 1.0 ns, at all ten DR-008 corners. It is the
earliest clock-to-bitstream edge at `ff`, 1.98 V, −40 °C. On the layout
re-routed in #569, that budget misses `din` hold by 0.021 ns at
`ss_100C_1v60` and 0.309 ns at `ss_n40C_1v60`.

[DR-008](DR-008-digital-timing-corners.md) declares those two libraries as
stand-ins for `ss` at 1.62 V, 125 and −40 °C
([layout/README.md](../../layout/README.md)). The committed transient records
simulated the bitstream at exactly those two points.

## Decision

The ten corners are timed in two requests, which differ from
`sta_io_request.json` only in their corner list and the `din` minimum.

| Group | Earliest `bs` edge after `clk` (ns) | Source (`sim/modulator-tran/`) | `din` min (ns) |
|---|---|---|---|
| `ss1v60` | 2.298 | `record-long.json` `ss/vclk=1.620_vdda=1.620V/-40C` | 2.2 (provisional) |
| `rest` | 1.007 | `record-long.json` `ff/vclk=1.980_vdda=1.980V/-40C` | 1.0 |

- **`ss1v60`** is `ss_100C_1v60` and `ss_n40C_1v60`. Its minimum is the earliest
  edge over `record.json` and `record-long.json` at `ss`, 1.62 V, 125 and
  −40 °C. The 2.2 ns minimum is a **provisional** input-arrival assumption.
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

**Overdrive, from a sibling node.** The comparator loop bench
([`sim/comparator-decision/record.json`](../../sim/comparator-decision/record.json),
`variants.loop`; pre-layout, simulated) records the comparator overdrive with
each `clk`-to-`dp`/`dn` delay. Over the decisions that change the output:

| Point | Overdrive seen (mV) | `clk` to `dp`/`dn` (ns) |
|---|---|---|
| `ss/1.620V/125C` | 61 to 601 | 2.621 to 2.713 |
| `ss/1.620V/-40C` | 342 to 470 | 2.597 to 2.636 |

The earliest at `ss` 1.62 V over all three temperatures is 2.578 ns (27 °C).
`dp`/`dn` is **not** `bs`: each is its own inverter pair off the SR latch, and
`bs` is recorded earlier. So this shows a weak overdrive dependence on the path
up to the latch, over the range seen; it does not bound `bs` itself, and the
2.2 ns minimum still comes from the `bs` edges.

`python3 layout/digital/run_sta_din.py` derives the two requests from the
records and writes `sta-io-din-decimator.{ss1v60,rest}.report.json`.

## Results

Slack in ns on the re-routed DEF and nominal-interconnect SPEF from #569.
The first slack column comes from DR-019 on that same layout. The output
columns are the worst of the 17 ports.

| Corner | `din` hold, DR-019 | `din` hold | `din` setup | `rst` setup | `rst` hold | outputs setup | outputs hold |
|---|---|---|---|---|---|---|---|
| `tt_025C_1v80` | 0.449 | 0.449 | 183.523 | 95.191 | 1.830 | 96.330 | 1.131 |
| `tt_100C_1v80` | 0.470 | 0.470 | 183.501 | 95.268 | 1.847 | 96.367 | 1.140 |
| `ss_100C_1v60` | -0.021 | 1.179 (provisional) | 181.568 | 92.982 | 1.692 | 95.187 | 2.160 |
| `ss_n40C_1v60` | -0.309 | 0.891 (provisional) | 181.595 | 91.943 | 1.471 | 94.668 | 2.376 |
| `ss_n40C_1v76` | 0.060 | 0.060 | 182.553 | 93.492 | 1.645 | 95.472 | 1.767 |
| `ff_100C_1v65` | 0.561 | 0.561 | 183.791 | 95.698 | 1.840 | 96.580 | 0.948 |
| `ff_n40C_1v65` | 0.493 | 0.493 | 183.763 | 95.440 | 1.791 | 96.442 | 0.988 |
| `ff_n40C_1v76` | 0.565 | 0.565 | 183.952 | 95.744 | 1.833 | 96.596 | 0.871 |
| `ff_100C_1v95` | 0.659 | 0.659 | 184.120 | 96.114 | 1.895 | 96.802 | 0.762 |
| `ff_n40C_1v95` | 0.649 | 0.649 | 184.173 | 96.080 | 1.882 | 96.778 | 0.732 |

Both runs report zero setup and hold violations across the ten corners under
the assumptions below. The two `ss1v60` hold results remain **provisional**
even after ratification. Before either counts as a final pass, confirm the
2.2 ns minimum at both corners on the extracted layout, including the DR-015
crossing and the decimator's load on `bs`.

As a historical negative control, the DR-019 request on the original DEF
and SPEF from PR #563 gives −0.358 ns at `ss_n40C_1v60`. With the same request
on the re-routed layout, the two hold violations in the first column persist.

## Assumptions of the hold budget

- **No clock uncertainty and no timing derate (OCV).** Both reports read
  `clock_uncertainty.applied: false` and `timing_derate.applied: false`, as
  `sta_io_request.json` does. Each hold slack above is therefore the whole
  allowance for jitter, on-chip variation on the decimator's propagated clock
  tree, and clock arrival difference between the two blocks.
- **The tightest hold corner is `ss_n40C_1v76`, at 0.060 ns.** An adverse
  timing shift larger than that would fail hold under this budget.
- **The DR-015 crossing** is in no run. Its delay on `bs` adds to `din` hold
  slack at all ten corners; a later `clk` at the decimator than at the
  modulator subtracts from it at all ten. Neither is simulated, so no
  crossing allowance is counted at any corner.
- **The 1.0 ns floor at `ss_n40C_1v76` is from `ff`.** No `bs` edge is
  recorded at `ss` near 1.76 V. The loop bench's earliest `dp`/`dn` at
  `ss`, 1.80 V, −40 °C (a faster supply) is 2.031 ns. That is a sibling node
  and contributes zero slack to this budget. The physical hold margin at
  this corner remains unestablished.

## Evidence scope

The minima are samples from the overdrives observed during the closed-loop
simulations. They support this boundary-budget analysis only. T1 items 5 and
6 retain their existing evidence and verdicts.

## Alternatives considered

- **A targeted crossing simulation at the ten library points.** Not done: the
  batch fleet refused the grid for capacity (`batch_no_capacity`), and the
  records already hold the two points the failing corners stand in for.
- **One 2.2 ns minimum for all corners.** Rejected: `ff` records an edge at
  1.007 ns.
- **Delay the `din` path and re-route.** The provisional budget gives positive
  hold slack at both corners. A re-route would lapse DR-015.

## Spec lines affected

None. No value of [`modulator-adc.md`](../modulator-adc.md) changes.

## Consequences

- A re-routed decimator (#559) or a regenerated modulator record invalidates
  these reports; `layout/digital/test_run_sta_din.py` fails on a changed DEF,
  SPEF, request or record.
