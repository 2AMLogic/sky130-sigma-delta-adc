# DR-020: One decimator net stays over the library's slew and load limits at ss, −40 °C, 1.60 V

- **Status**: proposed; this record is not ratified by the pull request that
  carries it
- **Date**: 2026-12-25
- **Decided by**: Builder agent, issue #559
- **Extends**: [DR-008](DR-008-digital-timing-corners.md)'s corner set.

## Context

The layout at `716f629` broke the `sky130_fd_sc_hd` max-capacitance and
max-transition limits at the three slow corners. Its P&R request named only
`tt_025C_1v80`, so the repair passes never saw those limits being missed.

## Trials

Each request was placed and routed with klt 0.10.0, extracted, and timed with
`sta_spef_request.json` at the ten corners. A is the old request with
`pdk.corner: ss_n40C_1v60`. B is the old request with
`constraints.max_transition_ns: 0.75` (the corner stays `tt_025C_1v80`).
The baseline row was re-run from the files committed at `716f629`.

| Request | Max-capacitance nets (`ss_n40C_1v60` / `ss_100C_1v60` / `ss_n40C_1v76`) | Max-transition | Other seven corners | Utilization | Instances | Worst setup (ns) | Worst hold (ns) |
|---|---|---|---|---|---|---|---|
| baseline | 45 / 16 / 11 | unsupported; engine log rows 2108 / 959 / 674 | 0 and 0 | 42.38 % | 19 688 | 155.117 | 0.28126 |
| A | 1 / 0 / 0 | 11 / 0 / 0 rows | 0 and 0 | 43.00 % | 19 697 | 157.465 | 0.28878 |
| B (committed) | 1 / 0 / 0 | 11 / 0 / 0 rows | 0 and 0 | 43.02 % | 19 848 | 157.415 | 0.28701 |

Setup and hold violation counts are zero at all ten corners in every row. Die
(129 758 um²) and core (121 877 um²) areas do not change. The baseline log
counts are those `layout/README.md` recorded at `716f629`; they are engine log
rows, not a count klt reported.

## Decision

1. **Commit B.** A and B leave one net each, of about the same size. B keeps the
   request's liberty corner, so the SDF (T1 item 7) and the in-flow power block
   (cited by item 11) are still produced at `tt_025C_1v80`.
2. **Accept the remainder**, on the net `_1153_`, at `ss_n40C_1v60` only, as read
   by the extracted-SPEF STA (`layout/digital/sta-spef-decimator.report.json`):

| Item | Value | Limit |
|---|---|---|
| Driver `_4583_/X` (`clkbuf_1`), load | 0.004 pF over | library max-capacitance |
| Driver `_4583_/X`, slew | 1.603 ns | 1.508 ns |
| Ten input pins (`_4584_/B`, `_8277_/A`, `_8282_/A`, `_8287_/A`, `_8292_/A`, `_8297_/A`, `_8302_/A`, `_8307_/A`, `_8321_/A`, `_8433_/A`), slew | 1.603 ns | 1.500 ns |

The 11 max-transition rows are the driver and its ten loads.

**A second report reads more, and this accept does not cover it.** The P&R run's
in-flow corner sweep (`layout/digital/pnr-decimator.response.json`) times the
same layout with `estimate_parasitics -global_routing`, not with extracted
parasitics. Against the library limits it counts:

| Corner | In-flow estimate: max-transition / max-capacitance | Extracted SPEF: max-transition / max-capacitance |
|---|---|---|
| `ss_n40C_1v60` | 20 / 2 | 11 / 1 |
| `ss_n40C_1v28` | 13 / 1 | not timed; below the spec's supply range, so not a usable corner (DR-008) |

The electrical rules are judged on the extracted-SPEF report, which is taken
from the routed geometry; the in-flow figures are a pre-extraction estimate. The
response records counts only, and its per-corner limit report is not committed,
so the rows behind 20 / 2 are not identified. They are not shown to be on
`_1153_`, and the difference from 11 / 1 is not explained net by net.

**Effect.** Past its limits a cell's delay and slew are extrapolated from the
library tables, so the delays through this net are less certain than the rest at
that one corner. It is a data net, not a clock. The corner's worst setup slack
is 157.415 ns and its worst hold slack 0.942 ns, both far larger than the
excess of 0.1 ns in slew. No silicon or transistor-level simulation of this net
exists, so the effect is stated from the STA alone.

**Extraction corner, a declared gap.** The extracted-SPEF STA uses **nominal
interconnect** R and C only (`layout/digital/spef-decimator.report.json.gz`:
`parasitic_corner: "nominal"`, by default rather than by request); the in-flow
sweep is nominal too (`interconnect_corner: "nom"`). The ten corners vary the
liberty, not the wires, and **no high-R or high-C interconnect leg has been
run**. The margin of this accept is small against that: `_1153_` has 39.6 fF of
total capacitance in the SPEF, so an illustrative 10 % rise is about 4 fF, the
size of the present max-capacitance excess, and would roughly double it. Other
nets near a limit might also cross it. The counts 1 and 11, and the setup and
hold figures above, are therefore nominal-interconnect results, not bounds. The
`sky130` deck in klt accepts only `nominal` (read from 0.10.12.dev16;
[klayout-tools#11273](https://github.com/2AMLogic/klayout-tools/issues/11273)).

## DR-015 decision 2, re-checked

In the re-routed `decimator_pnr.v` the port `clk` still has one logic load,
`clkbuf_0_clk` (`buf_4`, output `clknet_0_clk`), plus the antenna diode
`ANTENNA_1`. The clock sinks are still 925 `dfxtp_1`. The buffer moved from
(174.80, 174.08) to (174.34, 174.08). DR-015 decision 2 stands.

## Not tried

0.75 ns is the one value tried. It is half the roughly 1.50 ns input limit at
`ss_n40C_1v60`, but it is not derived from a measured `tt`-to-`ss` slew ratio,
and it is not shown to be the loosest or the best value: decision 1 accepts the
result it gave, not the number as optimal. Also not tried: A and B together, a different `max_transition_ns`, and
`constraints.max_capacitance_pf`. Each trial takes over an hour.
