# `clkgen` — generated analog layout

Generated GDS of the non-overlapping two-phase clock generator
(`design/clkgen/clkgen.sch`, netlist `design/clkgen/clkgen.spice`, sizing trace
`design/clkgen/SIZING.md`). Third of the three cell layouts the analog
partition (#29) assembles, after `ota_fd` (#118) and `integrator` (#119); it
drives every switch in the integrators and, per DR-004 item 4, sits on
`VDDA` beside them.

| File | Role |
|---|---|
| `gen_clkgen.py` | the only source of the stream: `python3 layout/analog/clkgen/gen_clkgen.py` regenerates, `--check` compares |
| `clkgen_netlist.py` | reads `design/clkgen/clkgen.spice` and recognises its CMOS gates structurally; nothing about the schematic is transcribed into the generator |
| `clkgen.gds` | the generated stream, top cell `clkgen` |
| `extract-device-count.json` | `klt extract` device count vs the netlist on both bases, plus the extracted pin list and net count |
| `drc.report.json` | `klt drc` (sky130 deck) over the committed stream |
| `route-summary.json` | where every net was routed: per-block origins and orientations, the floorplan and channel extents, every net's anchors / trunk columns / spine track, and the seven pin positions |
| `test_clkgen_netlist.py`, `test_gen_clkgen.py` | 48 unit tests over the netlist reader and the generator's own logic (no klt, no PDK) |

Nothing here is hand-drawn or GUI-edited. Every polygon comes either from a
`klt gen` call (one per netlist device line, plus two body-tie rings) or from
this script's own floorplan and the shared router (`layout/analog/layout_common.py`,
the module `gen_ota_fd.py` and `gen_integrator.py` import), written through
`klt draw` and merged by `klt gen-compose` used as a **placer only**
(`placement.strategy: "explicit"`, no `routing` block). Nothing is routed by
`gen-compose`: the first attempt at this cell parked on its router's fixed
0.42 um via landing pads colliding across planes (2AMLogic/klayout-tools#5803,
fixed in klt 0.10.0); this cell does not use that router at all.

Cell outline **146.28 x 48.39 um** (7,078 um^2), 45 instances (42 device
blocks, 2 rings, 1 routing cell), 1610 flattened polygons, 14 layers, none
above met2. Cell frame: x from -0.13 to 146.15, y from -2.545 to 45.84 um.

## Reproducing it

```sh
python3 layout/analog/clkgen/gen_clkgen.py            # regenerate + verify + emit
python3 layout/analog/clkgen/gen_clkgen.py --check    # regenerate into a temp dir,
                                                      # byte-compare, write nothing
python3 -I -m unittest discover -s layout/analog/clkgen -p 'test_*.py'   # 48 tests
```

**`--check` is a byte-level comparison** of the regenerated GDS against the
committed `clkgen.gds`, evaluated at the klt build and klayout version
recorded in `drc.report.json`. It passes: the stream has been regenerated
twice and `--check` has passed four times on this host — three through the
pinned binary, one resolved from the recorded `reinstall_spec` by `uvx` on a
host whose own klt is a newer dev build — each reproducing the 111,962-byte
stream exactly (sha256 `006545bb…23086`). The script has no randomness and
no dict-ordering dependence: every iteration order is sorted or table-driven,
and the generator aborts if `GATE_ORDER` or `NET_ORDER` no longer match what
the netlist reader derived.

**Both checks are local-only; CI does not run them.** `.github/workflows/signoff.yml`
installs the pinned klt (`.github/klt-version`, `0.10.0`) but installs **no
PDK**, and every `klt gen` / `klt drc` / `klt extract` call needs a resolved
`sky130A`. CI checks the committed envelopes instead, as it does for the
digital partition.

**Which build produced the stream** (`extract-device-count.json` → `tool`):

| | |
|---|---|
| klt | `0.10.0` (`klayout-tools==0.10.0`; `git_tag` `v0.10.0`, commit `9152898a2cde84ba0ec2d95b1053ba3274053108`) — the `.github/klt-version` pin since #330 |
| klayout | `0.30.13` |
| PDK | `sky130A`, open_pdks `f6eeac7` (the `sim/pdk.json` pin) |

Byte-reproducibility is an assertion about that klt build and klayout, so the
stream and its evidence are regenerated in the same PR when either moves.

## The schematic is read, not transcribed

`clkgen_netlist.py` folds the netlist's `+` continuation lines, reads every
`X` line into a device (`D`/`S` kept unordered, `G`, `B`, model, `L`, `W`,
`m`), and then recognises the static CMOS gates **structurally**: a gate's
output is a non-rail net that is a channel terminal of both an nFET and a
pFET, and its pull-down / pull-up are the devices on the conducting path from
that net to `vssa` / `vdda`. No instance name is matched. The result on
today's netlist is 18 gates — 15 inverters and 3 NOR2 (`core1 = NOR(clkb,
p2d)`, `core2 = NOR(clk, p1d)`, `n1 = NOR(core1, d1_3)`, which is
`SIZING.md`'s structure section re-derived — and the reader refuses any shape
the floorplan cannot draw (a series nFET stack, mixed `m` within a gate,
`nf != 1`, a fourth NOR).

What the generator does carry as tables is the **order**: `GATE_ORDER` (the
left-to-right floorplan) and `NET_ORDER` (the routing order). Both are checked
against the derived gates and nets before anything is drawn.

## Device groups

One `klt gen mos_array` per netlist device line — 42 blocks, `dummy: 0`,
`gate_contact: true`, the integrator's convention of naming the block after
the instance (`XIckb_n` → `ickb_n`, cell `ICKB_N`). Nine distinct sizes:

| model | L (um) | W (um) | X lines | drawn units |
|---|---|---|---|---|
| `nfet_01v8` | 0.15 | 1 | 5 | 5 |
| `nfet_01v8` | 0.15 | 2 | 4 | 4 |
| `nfet_01v8` | 0.15 | 6 | 4 | 11 |
| `nfet_01v8` | 0.5 | 1 | 8 | 8 |
| `pfet_01v8` | 0.15 | 2 | 1 | 1 |
| `pfet_01v8` | 0.15 | 4 | 6 | 6 |
| `pfet_01v8` | 0.15 | 8 | 2 | 2 |
| `pfet_01v8` | 0.15 | 12 | 4 | 11 |
| `pfet_01v8` | 0.5 | 2 | 8 | 8 |

### `m=N` is drawn as `fingers=N`

Eight of the 42 lines — the four phase-output inverters `phi1e`/`phi1`/`phi1b`/`phi2`
— carry `m=2`, `2`, `3`, `4` (`SIZING.md`'s `x 2 / x 3 / x 4` column), which
SPICE reads as that many devices in parallel. Each is drawn as one
`mos_array` with `fingers=m`, the way `gen_integrator.py` draws its own
`mult=4` clock inverters: N transistors of the netlist's own `W` between one
source rail and one drain rail, on one gate comb. `klt extract` reports each
as N transistors between the same two S/D nets, so **the drawn transistor
count is 56, not 42** (28 nFET + 28 pFET). The issue body's and the Curator
notes' "no `mult=`/`m=` token" premise was wrong, as the first attempt's
builder note recorded; the committed evidence is compared on both bases
below so that neither a layout that drew 42 units nor one graded against 42
can pass.

### Source and drain are bound by position, not by column order

A MOSFET's source and drain are interchangeable, and `xschem` writes the
pFETs of this netlist source-at-the-output. The generator binds each
device's `U0_S` to the terminal that keeps the rail on the array's west side
and the driven or series node on its east side: an nFET pull-down reads
`vssa | gate | out`, an inverter's pFET `vdda | gate | out`, and a NOR2's
stack `vdda | gate | mid | gate | out` from west to east. The extractor
reports some of them the other way round (`vdda` in its `D` column), which
is the same device.

## Body ties

Two `guard_ring` blocks, sized by `ring_params` from the rows they enclose:

- **`ptapring`** (`add_well: false`, p+ tap in the p-substrate) around the
  nFET row *and* the `vssa` channel below it, wired to `vssa` through its
  west `TAP_W` port. All four `TAP_*` ports sit on one closed li1 ring, so
  one stands for the conductor.
- **`ntapring`** (`add_well: true`, n+ tap in an n-well) around the pFET row
  *and* the `vdda` channel above it, wired to `vdda` through `TAP_W`. Its
  n-well is a solid box over its whole extent, which merges with each pFET
  block's own well (`mos_array` with `flavor: pfet` draws one), so every
  pFET body is tied to `vdda` by construction.

Confirmed by extraction: all 28 nFET bulks come back on `vssa` and all 28
pFET bulks on `vdda`.

## Floorplan and routing

```
 y (um)
 45.84  ── north edge: phi1e (x 31.5) · phi1 (79.0) · phi1b (88.0) · phi2 (128.5) pads
 43.22  ─┬─ vdda channel (spine at y 41.5)            ── ntapring (n-well) ──
 40.22   │  pFET row, bottom-aligned, every block mirror_y (gate pad faces down);
 25.46  ─┴─ starts 3.5 um east of the nFET row; tallest block iphi2_p, 14.76 um
 25.46  ─┬─ signal channel, 14 um, spines at y 17.0 .. 19.5 (ring pads and bars inside)
 11.46  ─┴─
 11.46  ─┬─ nFET row, top-aligned (gate pad faces up); tallest block iphi2_n, 8.46 um
  3.00  ─┤
  0.00  ─┼─ vssa channel (spine at y 1.5)             ── ptapring ──
-2.545  ── south edge: clk pad (x 3.5)
```

- **Rows.** The nFET row is aligned on its top and the pFET row on its
  bottom, so every gate pad sits against the signal channel from both sides.
  Gates run left to right in `GATE_ORDER` along the signal path
  (`clkb, core1, e1, phi1e, d1_0..d1_3, n1, phi1, phi1b, p1d_a, p1d, core2,
  c2a, phi2, p2d_a, p2d`); a NOR2's two nFETs, and its two series pFETs in
  rail-to-output order, sit side by side with a 1.0 um gap, so the series
  node joins the rail-side drain to the output-side source across that gap.
- **The column plan.** Every block is set down so its `U0_S` port lands on
  the 0.5 um column grid's quarter-points (`0.25 + 0.5k`). The three ports of
  a single-finger `mos_array` then sit 0.335 um and 0.67 um east of it —
  each nearer a different trunk column than its neighbour — and the pFET row
  starts 3.5 um east of the nFET row, past the widest nFET block's drain
  column. The two rows therefore own disjoint columns and every terminal
  gets the column under its own pad regardless of the net routing order.
  (Without the shift the two rows competed for the same columns and the
  supplies, routed last, found theirs taken.)
- **Routing discipline** (two layers, the shared `layout_common.Router`):
  `met1` carries every horizontal run, `met2` every vertical trunk, and
  every trunk owns one global x column outright. Each terminal is one 0.34 um
  met1 square over its own pad with one mcon; its trunk climbs from the pad
  into its net's channel — `vssa` down, `vdda` up, every signal into the
  channel between the rows — and one met1 spine per net runs along the
  channel on the free track nearest its centre. 128 met2 trunks, 24 spines,
  2,035 um of drawn wire. met3/met4 carry nothing.
- **The three long nets** are the topology's, not the floorplan's: `clk`
  (south pad and `clkb` at the west end to `core2` at x 109.5, 153 um of
  wire), `core1` (its three loads `e1`, `d1_0`, `n1`, 136 um) and the
  feedback `p2d` → `core1` (166 um). Each is one trunk-column-to-trunk-column
  spine; the `* _m` series nodes are the shortest (23–27 um). Nothing is
  matched or shielded: these are 5.12 MHz digital nets, and their load
  cap/jitter/skew contribution is owed to the T-tier work (`SIZING.md`).

### Pins

Seven met1.pin labels, each on a 1.0 um pad; `route-summary.json` → `pins`
is the authoritative table.

| Port | Edge | x (um) | y (um) | How it gets there |
|---|---|---|---|---|
| `phi1e` | north | 31.5 | 45.34 | its inverter's pFET-drain trunk, through the vdda channel and the n-well ring |
| `phi1` | north | 79.0 | 45.34 | likewise |
| `phi1b` | north | 88.0 | 45.34 | likewise |
| `phi2` | north | 128.5 | 45.34 | likewise |
| `clk` | south | 3.5 | -2.05 | the `clkb` nFET gate trunk, down through the vssa channel and the p-tap ring |
| `vssa` | west | 0.37 | 1.5 | a pad on the west edge bridged along the `vssa` spine's own track |
| `vdda` | west | 0.37 | 41.5 | likewise, along the `vdda` spine |

**The pin-edge contract for #29**: the four phase outputs leave the **north**
edge, `clk` enters the **opposite (south)** edge, and both supplies are on
the **west** edge — so the cell goes phase-edge-against-the-integrators with
the supplies reachable from one side. `klt render` confirms it (the manual
step of the test plan): the north pads' top edge is the cell's north edge
(45.84), the `clk` pad's bottom is the cell's south edge (-2.545), and the
supply pads' left is the cell's west edge (-0.13).

## Verification

All of it is the generator's own, run when it regenerates the stream; a
failure aborts the flow with the report already on disk and nothing emitted.

- **DRC**: `klt drc` (sky130 curated deck, content hash `sha256:325e3e39…`,
  `released: true`, the deck build both sibling cells quote) on `clkgen.gds`
  is `clean` — **0 violations**, so no rule names to
  quote; report `drc.report.json`. 65 rules checked over 13 layers; 88
  inapplicable for want of geometry (met3–met5, the MiM layers, via2–via4,
  the high-voltage implants — nothing here draws them); 43 deck layers.
  `layers_in_stream_without_rules`: `68/5` (`met1.pin` labels, as in both
  siblings). The deck's `unmodeled_rules` set (348 rules, the same count the
  siblings record) is not a property of this cell. **Not** a DRC-clean
  signoff claim — that stays with #31.
- **Device count** (`extract-device-count.json`): `klt extract` gives 56
  transistors — 28 `nfet_01v8`, 28 `pfet_01v8` — which is the netlist's 42
  `X` lines expanded by SPICE `m=`. Merging devices that share a model and
  all terminals (an LVS combine-parallel-devices pass) gives **21 + 21**,
  matching the netlist's 21 `nfet_01v8` and 21 `pfet_01v8` lines per model.
  The generator asserts **both** bases; a layout that drew one unit per line
  would fail the raw check, and one graded only on the merged basis would
  have passed it while missing 14 units of output drive.
- **Pins**: the seven `.subckt` ports come back out of `klt extract` as named
  pins, and **every port is a device-terminal net** — a pin pad nothing
  reaches still extracts as a pin, on a conductor no terminal sits on, which
  a pin-list or net-count check cannot see. That check earned its place on
  this cell's first green DRC run: the `vdda` pad had been put on the cell's
  west edge, which the p-tap ring defines, 3.5 um west of the shifted pFET
  row's spine — a floating label — and the pFET sources came back on an
  anonymous `$n` net.
- **Net count**: 24 distinct extracted device-terminal nets for the
  schematic's 24 — a dangling terminal would add one, a short would remove
  one. The extractor names only the labelled nets (the 17 internal nodes come
  back as `$n`), so this is a count, not a name-by-name comparison.
- **Orientation**: `check_orientation_agrees` composes one block under each
  orientation in use (`none`, `mirror_y`) and asserts `klt gen-compose`'s
  placed bbox is what this script's own transform computes.
- **Unit tests** (48, `python3 -I -m unittest discover -s layout/analog/clkgen
  -p 'test_*.py'`): the netlist reader (device count per model on both bases,
  the 18-gate decomposition, the stack order, what it refuses) and the
  generator's own logic against synthesised `mos_array` reports (the
  netlist-to-blocks mapping, `m` as fingers, the quarter-point column plan,
  gate pads facing the channel from both rows, the three channels in order,
  the two evidence checks failing when they should).

## What this cell does *not* claim

- **LVS (#32).** No `klt lvs` run and no topology comparison against the
  schematic by name: the extracted netlist's internal nodes are anonymous,
  and the device count, net count and pin checks above are what the sibling
  cells record, no more. The structural case is the generator's own — it
  draws every net from the netlist reader's derivation and asserts every net
  collected at least two anchors and every port a device terminal — but that
  is a construction argument, not an independent LVS.
- **DRC-clean signoff (#31)**, parasitic extraction and the non-overlap
  re-simulation with this layout's loads (#35), power delivery on this cell
  alone (#39 checks it inside the assembly).
- Any performance number. The probe in `SIZING.md` predates this layout and
  loads nothing from it; the gate-output wire lengths in
  `route-summary.json` are inputs to that T-tier work, not results.

No new klayout-tools gap was hit on this path. The first attempt's blocker
(`gen-compose`'s router landing pads, 2AMLogic/klayout-tools#1962 and
#5803) is not exercised: `gen-compose` is a placer here.
