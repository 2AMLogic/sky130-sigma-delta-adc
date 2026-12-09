# DR-015: The VDDA to VDDD crossing carries no level shifter and no new clock buffer; the bitstream crosses once, on a vssa-tied shield

- **Status**: proposed; ratified when the pull request carrying it (issue #122)
  is Judge-approved and merged
- **Date**: 2026-12-09
- **Decided by**: Builder agent, issue #122
- **Extends**: [DR-004](DR-004-mixed-signal-floorplan.md) items 1, 3 and 4.
  DR-004's Decision is unchanged; this record says how its clock buffer and
  its "one shielded route" are realised, and that its level shifter is not
  needed.

## Context

Two signals leave the modulator, which is on `VDDA`/`VSSA`, and enter the
decimator, which is on `VDDD`/`VSSD`: the bitstream `bs` and the clock.
DR-004 item 4 says "the digital block's clock is derived from the modulator
clock through a buffer on `VDDD`", and item 3 that the bitstream crosses
"through one shielded route". `design/modulator/README.md` says of the
bitstream: "`bs` swings `vssa`..`vdda`; level shifting to `VDDD` for the
decimator is not in this block". Before this record no schematic held a
level shifter or a clock buffer between the two blocks.

Facts read at `f907a83`, 2026-12-09:

- **The two rails are one supply.** Spec row 12 of
  [`modulator-adc.md`](../modulator-adc.md): "`VDD` = 1.8 V ± 10 % (1.62 –
  1.98 V), 1.8 V core devices only", with one supply condition in §2 (1.62 /
  1.80 / 1.98 V). [DR-005](DR-005-reference-bias-boundary.md) binds both
  rails to it: "`VDDA`, `VDDD` as in row 12". DR-004 item 1 has them "meet
  only at the boundary, at a single star point off the block", so the two
  rails track one source and differ at the blocks by their IR drops from
  that point, not by an independent setting.
- **The bitstream is a rail-to-rail CMOS output on `vdda`/`vssa`.** Its last
  stage in `design/modulator/modulator.spice` is one inverter,
  `XIbsb_n`/`XIbsb_p` (nfet W = 4 um, pfet W = 8 um, L = 0.15 um), between
  `vdda` and `vssa`: its high level is `vdda` and its low level `vssa`.
- **The bitstream's receivers are 1.8 V core gates.** In the decimator's
  as-built netlist `layout/digital/decimator_pnr.v`, the port `din` drives
  four `sky130_fd_sc_hd` gates directly (`and3_1`, `a21oi_1` twice,
  `o21a_1`) and no input buffer. `sky130_fd_sc_hd` is placed and routed at
  its `tt_025C_1v80` liberty corner (`layout/digital/pnr_request.json`).
- **The decimator already has the buffer DR-004 names.** In the same
  netlist the port `clk` has exactly one logic load, `clkbuf_0_clk`
  (`sky130_fd_sc_hd__buf_4`, input `A`, output `clknet_0_clk`), plus one
  antenna diode (`ANTENNA_3`, `diode_2`). `clknet_0_clk` is the root of the clock tree: sixteen
  `buf_4` cells at the next level, then the leaf nets that drive the `CLK`
  pins of the 925 `dfxtp_1` instances. The cell is placed at
  (174.80, 174.08) in the decimator's frame (`decimator.def`), and the
  `clk` net is routed under the tree's non-default rule `CTS_NDR_0`.
- **Every decimator cell is on the digital rails.** The partition's LVS
  report (`layout/digital/lvs-decimator.report.json`) compares with
  `power_connectivity.status: match` under the request's
  `expected_nets: {VPWR: VDDD, VGND: VSSD}`, so `clkbuf_0_clk`'s supply
  pins are the `VDDD` and `VSSD` nets.

## Decision

1. **`bs` crosses to `din` with no level shifter.** The driver swings
   `vssa`..`vdda` and the receivers are gates of the same 1.8 V core family
   supplied at the same voltage: at every supply of the spec's range the
   bitstream's high level is the receivers' own `VDDD` and its low level
   their own `VSSD`, to within the IR-drop difference of the two rails. No
   cell is drawn and none is added to any netlist.
2. **The clock crosses with no new buffer: the buffer on `VDDD` of DR-004
   item 4 is `clkbuf_0_clk`.** It lives inside the decimator's core, where
   place-and-route put the root of its clock tree; it is not moved, redrawn
   or re-sized here. The top-level `clk` net drives two pins only: the
   modulator's `clk` port (its non-overlapping clock generator, on `VDDA`,
   unchanged) and the decimator's `clk` port, whose one logic load is this
   buffer.
3. **No crossing cell is drawn, so none needs a home.** The two cells the
   crossing does involve are where they already were: the bitstream's driver
   in the modulator's latch, the clock's buffer in the decimator. The
   netlists a top-level LVS will be compared with (#32) are therefore the two
   partitions' own, statement for statement.
4. **Each signal crosses once, on the top level's own metal, outside both
   partitions' layouts.** `layout/top/gen_adc_top.py` continues the
   modulator's met4 trunk of each signal straight south to the decimator's
   pin stub, in one 0.49 um width, and lands on the stub with one via3 and a
   met3 strip: the bitstream from the `bs` pad at (524.64, 18.88) to the
   `din` stub at (522.505, −187.105), 208.12 um in all; the clock from the
   `clk` pad at (526.44, 18.88) to the `clk` stub at (522.505, −173.505),
   196.32 um. Neither route enters the decimator's die beyond its pin stubs,
   which keeps DR-004 item 4's "the modulator clock is not routed through
   the digital block".
5. **The bitstream's route is the one shielded route, and its shield ties to
   `vssa` and to nothing else.** The shield is a met3 ground plane under the
   bitstream with a met4 wall on each side, joined by via3 arrays, from the
   modulator's pad to the decimator's pin. It is tied at one point: an mcon
   on the guard ring's li1 south bar, at (521.985, 14.38), where the ring
   already carries a licon1. The guard ring is `vssa` (DR-004 item 2), so
   the shield continues the analog block's own guard along the crossing. It
   is deliberately **not** tied to `VSSD` at the digital end: a shield on
   both grounds would be a metal connection between them, which DR-004 item
   1 reserves for the star point off the block.
6. **The two grounds and the two supplies stay separate nets in the
   assembled stream.** This is checked, not assumed: `klt components` over
   the assembled `layout/top/adc_top.gds` on the li1/met1..met5 stack puts
   `vdda`, `vssa`, `VDDD` and `VSSD` on four different components, and the
   same run shows each crossing as one conductor from pad to pin and the
   shield on the `vssa` component (`layout/top/components.report.json`).

## What this record does not claim

- **Nothing about the rail difference.** Decision 1 rests on the rails
  tracking one source. How far `VDDD` sits from `VDDA` at the blocks is the
  IR-drop question of #39; until it is graded, the input noise margin the
  bitstream's receivers keep is not a number this record holds.
- **Nothing about the edges.** The crossing adds its own capacitance and the
  shield's to the bitstream and the clock, and the decimator's input
  capacitance to the bitstream's driver. Neither edge is simulated here;
  the extracted re-runs of #35 are where they appear.
- **Nothing about coupling.** Whether the 20 um separation and this shield
  are enough is DR-004 item 5's grading question (#35), not a property this
  record can assert from geometry.
- **No block-boundary timing budget.** [DR-008](DR-008-digital-timing-corners.md)
  item 3 assigns the decimator's input/output delay budget to the assembled
  top. The top now exists; declaring that budget and re-running the STA is
  follow-on work and is not done by the assembly.

## Lapse

This record stops applying when any of these happens; each one fails
`python3 layout/top/gen_adc_top.py --check` or the pins it asserts until
the top is regenerated:

- the modulator stream is regenerated (#148, #257 or a later change): its
  sha256 pin moves, and the crossing is re-derived from the new pin
  positions, so the bitstream's and the clock's geometry here are stale;
- the decimator is re-placed-and-routed: the pin stubs, the die and the
  netlist move, and `clkbuf_0_clk` may no longer be the `clk` port's load,
  in which case decision 2 needs a new record;
- the two rails are ever specified independently of each other: decision 1
  no longer holds at the corners where they diverge, and a level shifter
  becomes a cell to design, lay out and attest through its own issue.

## Alternatives considered

- **Draw a level shifter at the crossing.** Rejected: there is no voltage
  difference to shift. The cell would also be in no schematic, so a
  top-level LVS against the two partitions' netlists could not match it.
- **Draw a `VDDD` clock buffer between the blocks.** Rejected on the same
  grounds, and unnecessary: the decimator's root clock buffer already is a
  buffer on `VDDD`, one cell after its `clk` pin.
- **Tie the shield to `VSSD`, or to both grounds.** Rejected: a `VSSD` tie
  would carry the digital return up to the analog ring, and a second tie
  would join the two grounds inside the block, against DR-004 item 1.
- **Run the crossings inside the decimator's die margin, for a shorter
  path.** Rejected: the clock would then be routed through the digital
  block, which DR-004 item 4 forbids.
- **Place the decimator east of the modulator's pin column, un-mirrored.**
  Rejected: the crossing would be no shorter in any way that matters and the
  die would grow from 529.36 to about 885 um wide.

## Spec lines affected

None. No value of [`modulator-adc.md`](../modulator-adc.md) changes.

## Consequences

- `layout/top/adc_top.gds` is the assembled stream #31 (DRC), #32 (LVS)
  and #35 (extraction and post-layout grading) consume. Its generator gates
  only the crossing's own geometry: `klt drc` over the assembled stream
  reports no deck marker within 2 um of any shape the top draws. The
  partitions' own markers are left to their own item-3 evidence, and the
  assembled top's is #31's remaining item.
- The decimator is mirrored about x and sits 20 um south of the modulator's
  guard ring, so #29's coordinates hold unchanged in the top's frame.
- A later change to either partition's layout moves this crossing with it:
  the driver re-derives every coordinate from the two pinned streams.
- The block-boundary I/O budget of DR-008 item 3 can now be declared; that
  is a timing task on the decimator, not part of this record.
