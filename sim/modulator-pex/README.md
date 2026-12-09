# sim/modulator-pex — post-layout verification of the modulator (T1 item 7, analog)

**Post-layout simulated, transistor-level, on an anchor subset.** `klt pex`
over `layout/analog/modulator.gds`: the short full-modulator transient
([`sim/modulator-tran/`](../modulator-tran/README.md), issues #125 and #263)
re-run against the netlist extracted from the layout, beside the same bench on
the schematic and on a parasitic-free extraction, with one
schematic-vs-extracted delta per corner and measurement. It is the analog
partition's evidence for
[T1 item 7](https://github.com/2AMLogic/klayout-tools/blob/main/docs/design-evidence-tiers.md)
(issue #35), the only evidence kind that item accepts for an analog block.

    python3 -I sim/modulator-pex/make_request.py             # regenerate deck, DUT, request
    python3 -I sim/modulator-pex/make_request.py --check     # byte-compare; exit 3 on drift
    python3 -I sim/modulator-pex/run_pex.py --probe          # 1 anchor, 32 clocks, local engine; keeps nothing
    python3 -I sim/modulator-pex/run_pex.py                  # the 7 anchors, batch fleet, three legs
    python3 -I sim/modulator-pex/run_pex.py --resume         # only the legs a lost shard left unrun
    python3 -I sim/modulator-pex/run_pex.py --collect        # admit the envelope a finished run left under .pex/
    python3 -I sim/modulator-pex/run_pex.py --check          # the committed report still binds
    python3 -I -m unittest discover -s sim/modulator-pex -p 'test_*.py'

The runner refuses a PDK whose `SOURCES` stamp differs from `sim/pdk.json`
(exit 2) and a klt that is not the `.github/klt-version` pin (it falls back to
`uvx --from` the pin). The multi-corner run goes to the batch fleet with
`--wait-for-capacity 600` and never falls back to a local grid; it blocks
until every leg has returned. `report.json` is append-only evidence: the
runner never overwrites an existing report, whatever `--record-name` names,
and refuses before it launches anything.

## What ran

| | |
|---|---|
| Layout | `layout/analog/modulator.gds`, top `modulator`, sha256 `050a0599…2ad6` — the stream items 2 and 4 (analog) were graded on, regenerated against the comparator pin `67105a8dd507` (#511) |
| Tool | klt `0.10.0` (the pin), klayout `0.30.14`, `sky130` curated deck `sha256:325e3e39…`, PDK `sky130A` @ open_pdks `f6eeac7` |
| Extraction | 396 devices on 105 nets; 1539 star resistors and the substrate tie; 808 capacitors (79 to the substrate net, 729 net-to-net) |
| Testbench | `modulator_pex.cir` + `request.json`: the transient bench's own stimulus, window and scalar cards |
| Legs | schematic (`pex_reference.spice`), extracted (`modulator.pex.spice`), device-only (`modulator.pex.device-only.spice`) |
| Corners | the DR-002 anchor set, 7 points — a declared subset of the 45-point grid |
| Record | 1024 modulator clocks after 64 discarded, 1 ns maximum step, as in the transient bench |

The extracted netlist's lumped-RC model is the deck's first-order one
(`extraction.model` in the report, verbatim): one series R per net terminal as
a star, one ground C per net, vertical-overlap coupling between nets on
adjacent metal levels, quasi-static, the substrate a single synthesized net
with a 1 TΩ DC tie. It models no lateral coupling except for declared
critical nets (none were declared), no substrate coupling and no distributed
line.

## The DUT: why the schematic reference has fifteen pins

`klt pex` swaps exactly one include directive for the extracted netlist and
reuses the testbench's one positional instantiation line on both legs, so the
schematic DUT and the extraction must declare the same pins in the same
order. Three things follow, and `make_request.py` derives all of them from
the transient bench so none is hand-kept:

- **One DUT file.** `pex_reference.spice` is the analog partition's LVS
  reference (`layout/analog/lvs_reference.spice`: the T1 item-1 netlists one
  after another, byte for byte) with its comment header replaced and **one
  line changed** — the `.subckt modulator` header. Every subcircuit body is
  the item-1 netlist's own. `test_make_request.py` pins that to the single
  line.
- **The header declares the extracted pin list.** Flat extraction names a net
  from the labels the placed cells bring, joined with `|` when several cells
  label it, and it promotes every net that carries a declared pin's label.
  Two of those labels are also port names — the second integrator's `vinp`
  and `vinn` input pins sit on the first integrator's output — so `--pins`
  cannot keep the first integrator's outputs internal. The clock trunk and
  the second integrator's outputs are in the same position (only cell-internal
  labels). All five are therefore declared on purpose and the header exposes
  them, in the order extraction writes:

  | position | extracted pin | schematic net | |
  |---|---|---|---|
  | 1 | `bs` | `bs` | port |
  | 2 | `CLK\|phi1` | `phi1` | observed |
  | 3–6 | `clk`, `ibias`, `vcm`, `VDD\|vdda` | `clk`, `ibias`, `vcm`, `vdda` | ports |
  | 7 | `VINN\|outn\|voutn` | `o2n` | observed |
  | 8 | `outn\|vinn\|voutn` | `o1n` | observed |
  | 9 | `vinn` | `vinn` | port |
  | 10 | `VINP\|outp\|voutp` | `o2p` | observed |
  | 11 | `outp\|vinp\|voutp` | `o1p` | observed |
  | 12–14 | `vinp`, `vrefn`, `vrefp` | same | ports |
  | 15 | `GND\|vssa` | `vssa` | port, tied to ground in the deck |

  Declaring a net that is already internal to the top subcircuit as a port
  adds no element and changes no connection. The mapping rests on the labels
  only: `voutp` is an integrator's output pin and `vinp` an integrator's input
  pin, so `outp|vinp|voutp` can only be integrator 1's output reaching
  integrator 2, and `VINP|outp|voutp` — the comparator's `VINP` — integrator
  2's.
- **Observations are taken at the ports.** An internal node of a
  hierarchical schematic has no name the extracted leg shares (the extracted
  netlist calls it by its labels), so the transient bench's `v(xmod.o1p)`-style
  probes become `v(o1p)` at the testbench. The measurement cards are otherwise
  the transient bench's, minus the per-clock sample cards: the post-layout
  comparison reads the scalar rows, and the bitstream record stays
  `sim/modulator-tran`'s.

`run_pex.py` refuses a report whose extracted header is not that list, in
that order, so a changed layout or extractor cannot silently rewire the
positional line. The testbench reaches the five nets through ports on both
legs; `klt pex`'s own `pin_count_mismatch`, `pin_order_mismatch` and
`flat_dut_mismatch` are all `null` in the committed report.

## What it measures, and against what

Every row is the transient bench's, with its limit and `spec_row` tag, so the
report says which spec row it grades.

| Rows | Limit | Source |
|---|---|---|
| `p_ana` | ≤ 1 mW | spec row 13 |
| `o1_swing_pp`, `o2_swing_pp` | ≤ 1.39 Vpp | spec §5.4 (row 11's swing check) |
| `phi1_edges`, `bs_edges` | 1024 exactly / 1…1024 | row 5 (the record length itself) |
| `o1p/o1n/o2p/o2n` extremes, `p_vdda`, `p_ref`, `p_vcm`, `e_*`, `bs_mean`, `vdda_v` | none | reported, not graded |

Three legs, one delta:

- **schematic** — the item-1 netlists, hierarchical, the same circuit the
  transient bench simulated. This is the #33 baseline the deltas are taken
  against.
- **extracted** — the layout's devices and wiring with the deck's R and C.
- **device-only** — the same extraction with parasitics off: the drawn devices
  with their measured junction areas and no R/C. `delta_pct` (extracted against
  schematic) then splits into `representation_delta_pct` (device-only against
  schematic: fingering, measured AS/AD/PS/PD, and the instance parameters the
  extractor does not carry) and `parasitic_delta_pct` (extracted against
  device-only: the wiring alone).

Each leg is one `klt sim` request of 7 corners, one corner per batch job,
`timeout_s` 3300 so the job bound 3420 s sits inside the fleet's 3600 s
ceiling, at most three jobs in flight.

## What it found

The envelope's status is `fail`: 140 of its 154 delta rows pass and the 14
failures are `o1_swing_pp` and `o2_swing_pp` at all seven anchors. So T1 item 7
(analog) grades `unmet` with `check_failed` in the verdict of record. It
leaves `no_evidence` — the post-layout comparison exists and is committed —
and it is not `met`, because the layout's modulator fails spec §5.4 exactly as
its schematic does. That is the result; no limit was moved to change it.

- **`body_bias.status` is `biased`**: 0 device bodies without a DC bias path,
  so the post-layout numbers were measured on a properly biased netlist.
- **Row 13 (`P_ana`) passes post-layout at every anchor.** The extracted leg
  draws 0.4308–0.6179 mW against the 1 mW limit, worst 0.6179 mW at
  ff/1.980 V/125 °C. It is 4.7–5.8 % above the schematic leg at every anchor:
  the device-only leg puts +2.2…+5.3 % of that on the drawn devices and
  junction areas as the extractor writes them, and +0.4…+2.4 % on the wiring.
- **Row 11 (integrator swing) fails post-layout at every anchor, as it does on
  the schematic (#148).** Integrator 1 swings 2.888–3.214 Vpp and integrator 2
  1.863–2.054 Vpp on the extracted leg, against §5.4's 1.39 Vpp; worst
  integrator-1 swing 3.214 Vpp at ff/1.980 V/−40 °C. The extracted leg's
  swing is lower than the schematic leg's at every anchor for integrator 1
  (by 1.8–10.1 %) and at six of seven for integrator 2 (by 1.1–16.0 %;
  +1.4 % at one anchor), and the parasitic share is negative at all seven
  anchors for both (−2.5…−10.2 % and −3.1…−18.0 %). The
  representation share has either sign (−3.7…+5.5 % and −8.5…+11.0 %). The
  sign of the parasitic share is consistent, its size is not evidence of a
  mechanism: the waveform is
  clipped (integrator 1's single-ended output comes within 12 mV of ground on
  the schematic leg and 89 mV on the extracted leg), so its extent is where
  the amplifier stops, and the row misses its bound at every anchor on every
  leg — integrator 1 by more than 2×. Which parasitic produces the lowering is
  not attributed here; that needs a leg with one parasitic class removed
  (`--parasitic-variant`), which this record does not carry.
- **Row 5 passes post-layout.** `phi1` rose exactly 1024 times in every record
  window on all three legs. The bitstream toggled 606–620 times on the
  extracted leg against 588–638 on the schematic leg, inside 1…1024 at every
  anchor.
- **The schematic leg is the #33 baseline in its statistics on the graded
  rows — on those five rows only.** Its `p_ana` is +0.2…+1.2 % from
  `sim/modulator-tran/report.json` at every anchor, the swings −1.9…+6.6 %
  and the toggle counts by up to 3.0 %: the two decks differ by five
  unconnected ports, and that is enough to send a single-bit loop down a
  different path. That is not a whole-leg claim. The seventeen rows that
  carry no limit are not all baseline-like — 12 of the 22 rows sit outside
  those ranges — so what the same call returns (`run_pex.baseline_differences()`;
  each figure is the largest difference over the seven anchors) is set out
  row by row:

  | rows | limit | largest difference from the baseline |
  |---|---|---|
  | `p_ana`, `o1_swing_pp`, `o2_swing_pp`, `bs_edges`, `phi1_edges` | rows 5, 11, 13 | 6.6 % (`o2_swing_pp`) |
  | `p_vdda`, `e_vdda`, `bs_mean`, `vdda_v`, `o1p_max` | none | 4.8 % (`o1p_max`) |
  | `o2p_min`, `o2_max`, `o2_min`, `o2p_max`, `o1_max`, `o1_min` | none | 37 % (`o2p_min`) |
  | `p_ref`, `e_vrefp`, `e_vrefn` | none | 22 % (`p_ref`) |
  | `p_vcm`, `e_vvcm` | none | 84 % — zero to numerical noise ("Reading the deltas") |
  | `o1p_min` | none | 872 % — 81.5 mV against 8.4 mV |

  `print_summary` prints the largest of all 22 rows as its one baseline
  line — for the committed record, `largest relative difference 872.472%`
  — and the ungraded rows are in that maximum. The figure is `o1p_min` at
  ff/1.980 V/125 °C, how close to ground the clipped output came: a ratio
  of two small residuals, and not a statement about the graded rows.

| row | schematic leg | device-only leg | extracted leg | extracted vs schematic |
|---|---|---|---|---|
| `p_ana` (mW, 7 anchors) | 0.4077–0.5873 | 0.4293–0.6067 | 0.4308–0.6179 | +4.7…+5.8 % |
| `o1_swing_pp` (V) | 2.982–3.574 | 3.144–3.450 | 2.888–3.214 | −10.1…−1.8 % |
| `o2_swing_pp` (V) | 1.841–2.384 | 2.022–2.273 | 1.863–2.054 | −16.0…+1.4 % |
| `phi1_edges` | 1024 | 1024 | 1024 | 0 |
| `bs_edges` | 588–638 | 580–646 | 606–620 | −4.1…+4.4 % |


## Reading the deltas

- **The loop is chaotic, so the legs agree in their statistics, not clock for
  clock.** A single-bit delta-sigma loop fed the same tone diverges from
  another run of itself within a few clocks once anything differs
  ([`sim/modulator-tran/README.md`](../modulator-tran/README.md)). The rows
  here are 1024-clock statistics — a mean power, an extreme-to-extreme swing,
  an edge count — and a few percent on swing or power is within that spread.
  The device-only leg is what separates a real shift from it: a row whose
  parasitic share is inside the schematic leg's own spread against the
  baseline carries no parasitic signal.
- **Part of every delta is not parasitic.** `instance_params_not_carried` in
  the report names it: the extracted MOS cards carry `L W AS AD PS PD` only,
  so `nf`, `nrd`, `nrs`, `sa`, `sb`, `sd`, `m` and `mult` sit at the PDK
  subcircuit's defaults where the xschem schematic writes them per device.
  The four 1.8 V subcircuits here all default to `nrd = nrs = 0.14/W`; the
  schematic writes the symbol's geometry-derived value, 0.29/W on every
  single-finger device in these netlists.
  The extracted leg therefore simulates about half the source/drain series
  resistance of the schematic leg, and measured junction areas differ from the
  schematic's hand-computed ones. That is a property of the curated deck, not
  of this layout, and it is why the device-only leg is measured.
- **`model_mismatch` is non-null and is two naming artefacts.** The reference
  is hierarchical (five subcircuits) where the extraction is flat, and the
  schematic instantiates the PDK's width-specific resistor wrappers
  (`sky130_fd_pr__res_high_po_0p35`, `…_xhigh_po_0p35`) where the extraction
  writes the base models (`…_res_high_po`, `…_res_xhigh_po`) with `w=0.35`
  and the same `l`. The LVS `match` with `flatten_reference` and `compare_parameters`
  on `L`/`W` (`layout/analog/lvs-modulator.report.json`, T1 item 4) is the
  reconciliation device by device; flattening here would move the schematic
  leg off the baseline and still leave the resistor names.
- **`device_cards_match` reads `false`; the two netlists agree.** A net that
  carries the same label as another (the two integrators' input buses) is
  written `inp` and `inp$1`, and the second net's star leaves are named
  `inp__t02`, `inp__t12`, …; `klt pex`'s parity check strips `__t<digits>`
  and so folds them onto the first net. Mapping each star leaf back through
  its own resistor gives the device-only cards exactly, which
  `device_cards_agree` checks and the admission gates require.
- **Rows on a quantity that is zero to within numerical noise** (`p_vcm`,
  `e_vvcm`: the vcm source's power, which the row-13 sum excludes) carry
  meaningless percentages. They are reported because the transient bench
  reports them. `o1p_min` is the other way a percentage stops meaning
  anything: it is how close to ground integrator 1's clipped single-ended
  output comes, 8–123 mV on the two schematic legs, so its 872 % against
  the baseline is 73 mV on an 8.4 mV denominator.

## Declared gaps

This is the modulator's post-layout verification. It is not the mixed-signal
one spec row 14 and DR-004 item 5 describe, and nothing here says otherwise.

- **The decimation filter is not in the extracted layout.** `klt pex` extracts
  `modulator.gds`, which places the analog block alone; the assembled stream
  with the decimator in place is #122 (open when this record was made). No
  digital activity vector drives anything, and the deck's model has no
  substrate or supply coupling path for one to act through. Row 14's
  "re-verified with the digital block in place" stays open on #35.
- **Rows 1, 2, 3, 4 and 12 are not re-run post-layout.** Row 2 (SNDR) needs the
  long-record cross-check on the extracted netlist, which no bench runs;
  rows 1 and 4 are the model-B configuration rows; row 3 is the architecture;
  row 12 is the anchors' supply span, untagged in the transient bench too.
- **A subset result.** Seven anchors of the 45-point grid, as DR-002 allows for
  the expensive runs, stated as a subset everywhere it is reported.
- **No Monte Carlo.**

## Validity gates

`run_pex.py` writes no report unless every gate in `report_problems` passes
(fixture tests in `test_run_pex.py` break each one against the committed
report):

1. the envelope compared something: `status` is `pass` or `fail`, no row
   errored, no leg lost a shard, no backend failure, no pin diagnostic, and
   the measurement mode is `testbench` with the schematic leg unflattened;
2. it is this layout: `provenance.input.content_hash` is the committed
   stream's sha256, the deck is `sky130`, and the producer is the pinned klt;
3. it ran these inputs: the request, deck, schematic DUT and both extracted
   netlists hash to the digests the envelope carries;
4. the positional contract holds: both extracted headers are the fifteen pins
   the deck binds, in order;
5. every DR-002 anchor (by identity: process, Vdda, temperature) carries every
   scalar row, 154 rows, each with a device-only value;
6. the extraction is the one items 2 and 4 were graded on: device and net
   counts equal `layout/analog/extract-device-count.json`;
7. every device body has a DC bias path (`body_bias.status`), and the
   device-only netlist is the parasitic one without its R/C.

A corner that fails a limit is not a gate: it was simulated, so it is recorded,
and recorded as failing. No limit is loosened to make a corner pass.

`--check` re-runs gates 2–7 against the committed files with no simulation,
and `scripts/check-ci.sh` runs the two test suites.

## Cost

Measured, not estimated. A single corner of 97 clocks takes about a minute per
leg on the dispatch host (the local `--probe`: three legs in 3 min 10 s wall,
18 min of CPU — the engine is multi-threaded, so run the probe where those
cores are spare). On the fleet (2026-12-09, `sim` profile, c7i.4xlarge and
m7i.4xlarge instances): 284–307 s per corner on the schematic leg, 628–667 s
on the extracted leg and 272–314 s on the device-only leg, about 0.5 GB peak
RSS each. One corner per job and three jobs in flight, the whole comparison
took 71 min of wall time in 21 jobs, with capacity granted at every launch.

## klayout-tools gaps hit along the way

Filed at `2AMLogic/klayout-tools` under the friction protocol, none of them
design-specific:

- [klayout-tools#9556](https://github.com/2AMLogic/klayout-tools/issues/9556):
  `klt pex` cannot reach `klt extract`'s pin-promotion controls
  (`--pin-source-cells`, `--top-cell-pins`, `--def-pins`), so a composed block
  whose port labels sit in a sub-cell extracts two pins too many. The
  fifteen-port DUT above is the workaround.
- [klayout-tools#9560](https://github.com/2AMLogic/klayout-tools/issues/9560):
  a DUT-internal net can be compared on both legs only by promoting it to a
  pin; there is no schematic-to-extracted net mapping (#6990's third
  proposal). The five observation ports exist for this reason.
- [klayout-tools#9557](https://github.com/2AMLogic/klayout-tools/issues/9557):
  `device_cards_match` reads `false` whenever a split net label gets
  parasitics, although the two netlists' device cards agree.
- [klayout-tools#9558](https://github.com/2AMLogic/klayout-tools/issues/9558):
  `--submit-only` refuses `--device-only-leg`, so this three-leg run has no
  collect-later form and blocks for its whole fleet wait.
- [klayout-tools#9559](https://github.com/2AMLogic/klayout-tools/issues/9559):
  no `klt` route grades an analog block with a digital block switching beside
  it — no aggressor stimulus, no cross-block coupling — which is why the
  mixed-signal half of row 14 is a declared gap rather than a result.

## Reproducing

`make_request.py --check` regenerates the three inputs and byte-compares.
`run_pex.py --check` re-verifies the committed report. Re-running the
comparison is the fleet run above, under the pinned klt; a re-run reproduces
the extraction byte for byte (same stream, deck and engine) but, the loop
being chaotic and the fleet's engine build free to move, not necessarily every
digit of a leg — which is why the record is append-only: a re-run takes a
`--record-name` that does not exist yet, and an existing target is refused
whatever its name.
