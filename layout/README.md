# layout

## Digital partition: `layout/digital/`

Routed GDS of the decimation filter (`decimator`), produced by `klt place-and-route`
(OpenROAD floorplan, placement, CTS, global and detailed route) from the committed
gate-level netlist `rtl/netlist/decimator_synth.v`. Not hand-edited.

| File | Role |
|---|---|
| `pnr_request.json` | the P&R request: cell library, floorplan, PDN, clock |
| `run_pnr.py` | driver; `python3 layout/digital/run_pnr.py` regenerates, `--check` compares |
| `decimator.gds` | routed layout (T1 item 2, digital); hash-pinned by `design/attest/item2-digital-envelope.json` |
| `decimator.def`, `decimator_pnr.v` | routed DEF and as-built netlist (CTS buffers included): the LVS reference for the digital partition (item 4, below); the analog partition's LVS is under `analog/`, below |
| `decimator.sdf` | post-route SDF (SDF 3.0, written at the request's `tt_025C_1v80` corner) for the SDF-annotated functional-verification run (#162); regenerated, not hand-edited |
| `pnr-decimator.response.json` | the `klt place-and-route` response envelope, written by the driver with the producing checkout's absolute paths rewritten to repo-relative (`scrub_paths`, #333); T1 item 11 digital (#333) reads `power.pdn`/`power.tapcell_master`/`power.straps` from it |
| `sta_request.json` | the multi-corner `klt sta` request on the routed DEF |
| `sta-decimator.report.json` | the committed STA report (T1 item 5, digital, with `verification/decimator/fv-decimator.report.json`) |
| `erc_request.json` | the `klt erc` supply spec (T1 item 11, digital: `VDDD`/`VSSD` islands, ties, strap ownership) |
| `run_erc.sh` | driver; `layout/digital/run_erc.sh` regenerates the ERC report, `--check` re-hashes |
| `erc-decimator.report.json` | the committed ERC supply report (T1 item 11, digital; see the ERC section) |

Recorded choices (`pnr_request.json`):

- **Supplies**: PDN on `VDDD`/`VSSD` (sky130hd preset: met1 follow-pins, met4/met5 straps) with
  tap cells; separate from `VDDA`/`VSSA` per DR-004. 1625 tap cells; the tool's own
  power-delivery audit reads `complete`.
- **Die / core**: 360.22 x 360.22 um die (129,758 um^2), core 121,877 um^2, 40 % utilization
  target (42.4 % achieved), 5 um core margin. DR-004 gives no coordinates and the decimator
  is not placed against the analog block here (#29 reserves the strip south of the
  modulator's guard ring; #122 assembles the two), so this is a standalone block outline;
  the assembly step places the stream, unedited, in `top/adc_top.gds`
  ([Assembled top](#assembled-top-layouttop), below).
- **Clock**: `clk`, 195.3125 ns (fs = 5.12 MHz, spec row 5). Timing is graded by the STA below.

Reproducibility: three independent runs of the driver (same pinned PDK, OpenROAD
`26Q3-1510-g6cb3f2b704` container, seed 1) gave a byte-identical GDS, DEF and netlist — two
at klt 0.8.0, and one at the 0.9.2 pin (2026-11-21) that also wrote the `decimator.sdf` and
`pnr-decimator.response.json` committed here. The flow is not in CI; CI checks the envelope
and the graded verdict. The driver runs `klt` from the repo root because the containerised
`openroad` mounts only the working directory.

Wall time per stage, measured on the 2026-11-21 klt 0.9.2 run (`.github/klt-version`; PDK
`sky130A` per `sim/pdk.json`, `open_pdks f6eeac7…`; 8-vCPU host shared with other load):
floorplan 3 s, place 10 s, CTS 5 s, detailed route 29.5 min, post-route corner sweep 46 s,
parasitic extraction + SPEF/SDF write + SPEF-annotated STA 61 min — 92 min total.
`--check` is a **full re-run** of the same flow that then compares the fresh GDS with the
committed one byte for byte (exit 3 on drift); it is not a hash comparison of committed
files and costs the same ~90 minutes. Regenerate with `python3 layout/digital/run_pnr.py`
run with the pinned klt first on `PATH` (e.g. a venv with
`klayout-tools==$(cat .github/klt-version)` prepended, so the driver's own `klt` call
resolves the pin; the host `klt` may be a different version).

The SDF was written at the request's single liberty corner `tt_025C_1v80` (SDF header:
1.800 V, 25.0 °C; report `interconnect_corner: nom`) from the extracted SPEF
(`sha256:6b1736cd3f10138be682ffc00ac3e9dd22307b5a668bca033d9955f41f821bcd`, not committed —
the SDF is the only file the follow-on fv run consumes). The report's `spef_sta` block also
carries klt's annotation warning, quoted for the #162 fv run: the SPEF names 5238 of the
5256 nets in the linked design, so 18 nets take no interconnect annotation.

Provenance note: `pnr-decimator.response.json` was derived from the 2026-11-21 klt 0.9.2
run's saved response by the driver's own `scrub_paths` (no new P&R run), so the producing
checkout's root is rewritten to repo-relative; the artifact paths it names (`gds_path`,
`def_path`, `verilog_path`, `spef_sta.spef_path`, `spef_sta.sdf_path`) resolve only inside a
fresh run's checkout, and every one is re-created by the regeneration command above. The one
absolute path that survives is the PDK layer map (`/home/ubuntu/.ciel/sky130A/…/sky130A.map`),
which lies outside the repo root and which klt gives no option to emit relative — filed
generically as `2AMLogic/klayout-tools#5784`.

DRC (T1 item 3): see [DRC (T1 item 3, #31)](#drc-t1-item-3-31) below. The report
#83 committed, `digital/drc-decimator.report.json`, stays as history: it was produced
at klt 0.8.0, so under the 0.10.0 pin `digital/run_drc.sh --check` exits 3
(`provenance.deck.content_hash` `ba0f9788…` against `325e3e39…`), and nothing cites it.

What the router reports: 0 unrouted nets, detailed-route DRC
count converged to 0, 0 antenna violations. The report also lists max-transition (2053) and
max-capacitance (43) violations against the library limits, concentrated in the slow corners
(`ss_*`, 1.28-1.76 V); these are not addressed here. The router's own in-flow corner sweep
spans corners down to 1.28 V, below the spec's 1.62 V supply bound; the STA below declares
only corners at or above 1.60 V and sees those electrical violations at one corner
(`ss_n40C_1v60`).

## LVS (T1 item 4, digital)

`klt lvs` (pinned klt 0.10.0, klayout 0.30.14, `sky130` extraction deck, content hash
`sha256:325e3e3961a67f0ea98be5aa5157fff686d63cad5943c2c18bcc8ac5d0f2f1fc`) on
`decimator.gds`, top `decimator`, against the as-built gate-level netlist
`decimator_pnr.v` (`form: "gate-level-verilog"`, `library: sky130_fd_sc_hd`) is
`match` with 0 errors; report `digital/lvs-decimator.report.json`, request
`digital/lvs_request.json`. Reproduce with `digital/run_lvs.sh --check` (re-hash
of the committed layout, netlist, cell library and deck, about 2 seconds; exit 0
consistent, 3 drifted, 4 a recorded input unavailable), or `digital/run_lvs.sh`
to regenerate (about 25 seconds at the 0.10.0 pin; the layout extraction of the
19688 abstracted cell instances dominates), or `digital/run_lvs.sh --rerun` for
the full compare re-run, which re-diffs the verdict-bearing fields against the
committed report. Standard cells are compared at cell-instance level
(`abstract_cells: sky130_fd_sc_hd__*`, pins resolved from the cells' own
in-layout labels; every abstracted black box carries its signal pins plus
`VGND`/`VPB`/`VPWR` — `VNB` has no in-cell substrate-tie label and is dropped,
which the signal-only Verilog reference never carries anyway).

`power_connectivity.status` is `match` (0 findings): the request declares
`expected_nets` `VPWR: VDDD`, `VGND: VSSD` (`supply_nets: VDDD, VSSD`, which the
deck's default allowlist does not contain), and the per-instance pin-to-net
check covers all 19688 abstracted instances against the power-pin universe
derived from the layout (`VGND`, `VPB`, `VPWR`, declared by every one of the
103 instantiated masters, corroborated). The declared mapping verifies
`VPWR`→`VDDD` and `VGND`→`VSSD` on every instance; `VPB` is unnamed in the
declaration and gets the relative-consistency check instead — the verdict says
every instance's `VPB` reaches the same net, and does not name which. This
checks per-cell-instance pin-to-net correctness, not the geometric rails:
power-delivery evidence stays with item 11 (`klt erc`, #333).

Warnings-only disclosures (all five report entries, none an error; the verdict
is `match` with these listed, per the item-4 grading rule): three `topology`
entries for device classes `nfet`/`pfet`/`pnp` that have no counterpart on
either side and no extracted devices (an artifact of the cell-level compare);
`topology.power_only_pruned` — the five layout-side circuits whose every pin is
a power pin (`sky130_fd_sc_hd__fill_1/2/4/8`, `tapvpwrvgnd_1`) are pruned before
comparing, since the Verilog reference structurally cannot carry them;
`topology.top_level_pins_anchored` — 20 top-level pins anchored by name
(`options.anchor_top_level_pins` defaults on for this reference form), which is
what stops a bit-reversed `dout[15:0]` from comparing clean.

The analog partition's LVS is under `analog/`, below; the assembled top
([Assembled top](#assembled-top-layouttop), below) has no LVS yet: that is #32's.

The report pins the standard-cell library its pin orders came from
(`provenance.pin_order_sources`: a `$PDK_ROOT/<relative>` path and the
library's sha256), which replaces the absolute home path the klt 0.8.0 report
embedded (2AMLogic/klayout-tools#5812), and it is the same deck build
(`sha256:325e3e39…`) as the analog partition's evidence. `klt lvs --check`
re-hashes that library through `$PDK_ROOT`, and klt's own token resolution
misses it on a ciel store — whose layout is
`<root>/ciel/<family>/versions/<rev>/<variant>`, not `<root>/<variant>` — so
`run_lvs.sh` exports the root `klt pdk find` resolves (filed generically as
2AMLogic/klayout-tools#9543; without it the committed report checks
`unverifiable`, exit 4, on the host that produced it). The run resolved klayout
0.30.14 against the 0.30.13 klt 0.10.0 was tested with
(`klayout_version_mismatch: true`); the flag is provenance only.

## ERC supply continuity (T1 item 11, digital — #333)

`klt erc` (pinned klt 0.9.2, klayout 0.30.13, `sky130` device deck) on
`decimator.gds`, top `decimator`, with the supply spec `digital/erc_request.json`
(content-pinned by the report) reports `erc_status: clean` — 0 findings — with all
four declared supplies (`VDDD`, `VSSD`, `VPWR`, `VGND`) resolving to exactly one
island each. Report `digital/erc-decimator.report.json`; reproduce with
`digital/run_erc.sh --check` (re-hash of the committed layout/spec, seconds) or
`digital/run_erc.sh` to regenerate (under a minute; antenna ratios are not graded —
no `--pdk` — so the run exits 4 with antenna `not_checked` by design and the script
gates on `erc_status`). What the spec asks, and why it is evidence rather than a
formality:

- **One node per supply, twice-labelled.** The PDN joins the top-level `VDDD`/`VSSD`
  met5 strap labels to the per-cell `VPWR`/`VGND` met1 rail labels; each pair is
  declared `same_net_as`, so the join is a graded assertion (`erc.expected_short_missing`
  the day it is cut), not a suppressed short.
- **No orphan straps.** `VDDD`/`VSSD` own the strap layers (`roles: met4, met5`):
  conductor on those layers reachable from no label counts as `erc.unlabelled_conductor`
  (0 islands, 0 um2 measured). The few signal segments routed there (86 NEW met4,
  1 NEW met5 in the DEF) are label-reachable through cell pins, so the measurement
  stays the severed-strap negative.
- **Ties, through the 1625 `tapvpwrvgnd` cells.** The n-well (`64/20`) tie to `VPWR`
  and the substrate tie to `VGND` (sky130 draws no p-well: the substrate half is the
  stream-derived complement of nwell, `well_complement_of` — disclosed in
  `erc_coverage.checked_by_well_assertion`, not a literal box list) both graded
  `checked` via the dedicated tap layer `65/44`; nothing in `erc_coverage.skipped`.

This is the ERC third of item 11's compound citation. The P&R third is
`digital/pnr-decimator.response.json` (committed by #332): `power.pdn: true`,
`tapcell_master: sky130_fd_sc_hd__tapvpwrvgnd_1`, and straps on `met1`, `met4` and `met5`.
The three are cited as `11.digital` in
`manifests/sky130-sigma-delta-adc.json` (#333), and the pinned grader reads the
row `met`.

## Multi-corner STA (T1 item 5, digital)

`klt sta` (pinned klt 0.8.0, OpenROAD `26Q3-1510-g6cb3f2b704`) on the committed
`digital/decimator.def` — `geometry_source: "routed"`, clock `clk` at 195.3125 ns,
`constraints.propagated_clock: true` — with
`pdk.corners` naming ten corners, so one fixed geometry is characterized at all ten in a
single request. (`klt place-and-route` re-run per corner would give ten *different*
placements and routings, which is not a characterization of this layout.) Request
`digital/sta_request.json`, report `digital/sta-decimator.report.json`. Reproduce with:

```sh
# from the repo root; takes about half a minute. Pinned klt, not the host klt,
# and an explicit --pdk-root: both reach the committed report's own provenance
# (`provenance.klt_version`, `pdk.source: "--pdk-root flag"`).
uvx --from "klayout-tools==$(cat .github/klt-version)" klt sta \
  layout/digital/sta_request.json --pdk sky130A \
  --pdk-root "$(klt pdk find --pdk sky130A --format json | jq -r .root)" \
  --format json > layout/digital/sta-decimator.report.json
```

A re-run reproduces every timing number exactly, but **not** the file byte-for-byte:
each corner's `engine_log.invocation_id` is a fresh UUID, and `engine_log.script_sha256`
covers a generated TCL that embeds the checkout's absolute `read_def` path. Compare with
`jq -S 'del(.corners[].engine_log)'` on both sides, not `diff`.

**Result**: every one of the ten corners is `timing_status: "constrained"` with
non-negative setup and hold slack and zero setup/hold violations. Worst setup slack
157.838 ns of the 195.3125 ns period at `ss_n40C_1v60` (Fmax 26.69 MHz); worst hold slack
0.2698 ns at `ff_n40C_1v95`; best Fmax 109.79 MHz at `ff_n40C_1v95`. The clock is 5.12 MHz,
so the slowest declared corner leaves a 5.2x frequency margin.

These supersede the ideal-clock figures this report carried before #136 (worst setup
157.898 ns at `ss_n40C_1v60`, Fmax 26.73 MHz; worst hold 0.2586 ns at `ff_n40C_1v95`; best
Fmax 110.05 MHz), kept here so the replaced result stays readable. Propagating the clock
costs setup (insertion delay lands on the launch edge) and *earns* hold (it lands on the
capture edge too): worst setup fell 0.060 ns and worst hold rose 0.0112 ns. Both signs are
what a real clock tree does, and neither moves the verdict.

**Which DR-002 point each declared corner stands in for.** Spec §2 (DR-002) asks for 45
points: {tt, ss, ff, sf, fs} x {-40, 27, 125 C} x {1.62, 1.80, 1.98 V}. `sky130_fd_sc_hd`
ships 18 liberty files and none of them is at a DR-002 point exactly, so the declared set is
the closest available cover at or above 1.60 V:

| Declared liberty corner | DR-002 point it stands in for | How it differs |
|---|---|---|
| `tt_025C_1v80` | tt / 27 C / 1.80 V | 25 C, not 27 C |
| `tt_100C_1v80` | tt / 125 C / 1.80 V | 100 C, not 125 C (optimistic for setup) |
| `ss_100C_1v60` | ss / 125 C / 1.62 V | 100 C and 1.60 V (20 mV low: pessimistic for setup) |
| `ss_n40C_1v60` | ss / -40 C / 1.62 V | 1.60 V, 20 mV low (pessimistic for setup) |
| `ss_n40C_1v76` | ss / -40 C / 1.80 V | 1.76 V, 40 mV low (pessimistic for setup) |
| `ff_100C_1v65` | ff / 125 C / 1.62 V | 100 C; 1.65 V, 30 mV high |
| `ff_n40C_1v65` | ff / -40 C / 1.62 V | 1.65 V, 30 mV high |
| `ff_n40C_1v76` | ff / -40 C / 1.80 V | 1.76 V, 40 mV low |
| `ff_100C_1v95` | ff / 125 C / 1.98 V | 100 C; 1.95 V, 30 mV low (optimistic for hold) |
| `ff_n40C_1v95` | ff / -40 C / 1.98 V | 1.95 V, 30 mV low (optimistic for hold) |

**What the library cannot cover, and so this report does not claim.** There is no `sf` or
`fs` liberty file at all — 18 of the 45 points, uncovered outright. Of the 27 remaining
`tt`/`ss`/`ff` points, ten have the nearest-available stand-in above and 17 do not: the
library ships no file above 100 C (against the 125 C bound), none at 27 C, none at exactly
1.98 V, no `tt` file at -40 C, and no `ss` file above 1.76 V. The liberty files below
1.60 V (`ss_100C_1v40`, `ss_n40C_1v{28,35,40,44}`, `ff_n40C_1v56`) are
outside the spec's 1.62-1.98 V supply range and are deliberately **not** declared. `klt
signoff` grades exactly the corners a run declares, so **item 5 / digital is met on these
ten corners only — this is not 45-corner coverage.** The ten declared corners *are* the
digital partition's corner set, and the 35 uncovered DR-002 points are a **declared,
unclosable gap** under
[DR-008](../spec/decisions/DR-008-digital-timing-corners.md), which also records the
residual risk each missing axis leaves. The table above is the normative stand-in map that
record cites.

**Other limits of this report, stated rather than implied.**

- **No SPEF.** Routed-DEF timing with no extracted wire parasitics
  (`spef_path: null`, `power_basis.parasitics: "estimate_only"`). Parasitic-annotated
  timing is #35.
- **Propagated clock.** `clock_mode: "propagated"` — the session issues
  `set_propagated_clock [get_clocks clk]`, so the DEF's own clock tree carries insertion
  delay into both the launch and the capture edge of every check. The
  `clock_propagation` evidence block per corner reports the worst network latency actually
  reached: 0.3204 ns at `ff_n40C_1v95` up to 0.9745 ns at `ss_n40C_1v60`, i.e. up to 0.5 %
  of the 195.3125 ns period. Its `clock_sinks` count (2-3) is **not** the size of the tree:
  `report_clock_latency` prints only the min- and max-latency sinks, and `clock_sinks_sample`
  is a diagnostic sample. The latency is computed from the routed DEF's own interconnect
  with no SPEF, so it is an estimate of insertion delay, not an extracted one. The separate
  aggregate `clock_skew_ns` metric is unchanged at ~0.013 ns by propagation.
- **Register-to-register only.** Every corner reports
  `constraint_completeness.status: "incomplete"` with 17 unconstrained endpoints
  (`dout[15:0]`, `dout_valid`) and 0 unclocked registers. No block-boundary input/output
  delay budget is declared, because no ratified document states one; inventing one would be
  a timing contract no spec backs.
  [DR-008](../spec/decisions/DR-008-digital-timing-corners.md) assigns that budget to the
  assembled top (#122 / #29 / #35), so `incomplete` is the expected value here, not a
  defect; the first run that may report `complete` is the one made under the top's declared
  budget.
- **`fmax_mhz` is extrapolated**, `1/(T - WNS)`, not a bisected search.
- **Electrical rules.** `ss_n40C_1v60` reports 660 max-transition and 7 max-capacitance
  violations against the liberty limits (every other declared corner reports 0). These are
  electrical-rule violations, not slack violations: they do not enter the item-5 timing
  verdict and are not addressed here.

## Functional verification (T1 item 5, digital)

The second half of the item-5 digital citation is `klt functional-verification` over the
same cocotb suite CI already runs, against `rtl/decimator.v` + `rtl/decimator_coef.v`:
request `../verification/decimator/fv_request.json`, report
`../verification/decimator/fv-decimator.report.json` — `status: "pass"`, 8 tests, 0 failed,
0 skipped, Icarus 13.0, cocotb 2.1.0, `random_seed` pinned to 1. It is a pre-layout,
zero-delay RTL regression (`environment.sdf: null`); SDF-annotated gate-level
re-simulation is #35. Reproduce with:

```sh
klt functional-verification verification/decimator/fv_request.json \
  -o /tmp/klt-fv-decimator --format json \
  > verification/decimator/fv-decimator.report.json
```

`-o` is load-bearing for the committed artifact: the pinned klt writes the scratch log
paths into `environment.results_xml`/`test_log`/`build_log` as **absolute** paths, so
without it the report would carry the producing checkout's own directory. The same report
carries no `provenance` block at all, which is why the manifest pins a `content_hash` for
the STA citation (the routed DEF's own hash) but none for this one. Both gaps are filed
upstream as 2AMLogic/klayout-tools#5550.

The whole-chain response check (`verification/decimator/response.py`, spec rows 8-9) is
**not** part of the item-5 citation: it stays gated by
`verification/decimator/run_synth.py` and by its own CI step in
`.github/workflows/signoff.yml`.

## SDF-annotated gate-level re-simulation (T1 item 7, digital)

The item-7 digital evidence is the same cocotb suite re-run against the **as-built
post-route netlist** `digital/decimator_pnr.v` with the post-route SDF
`digital/decimator.sdf` back-annotated (`options.sdf`): request
`../verification/decimator/fv_sdf_request.json`, report
`../verification/decimator/fv-sdf-decimator.report.json` — `status: "pass"`, 8 tests,
0 failed, 0 skipped, Icarus 13.0, cocotb 2.1.0, `random_seed` pinned to 1,
`environment.sdf.annotated: true` (the machine-checkable statement this
is a post-layout run, not a zero-delay one). `klt signoff` grades item 7 / digital `met`
on exactly that predicate; the manifest's `7.digital` citation pins no `content_hash`
because the report carries no `provenance` block (2AMLogic/klayout-tools#5550, same as
the item-5 fv citation — a pin on a file without one grades `unverifiable_provenance`).

**Two different corners are involved, do not conflate them.** The SDF was *written* at
the P&R request's single liberty corner `tt_025C_1v80` (SDF header: 1.800 V, 25.0 °C;
report `interconnect_corner: nom`) during the 2026-11-21 P&R run that also reproduced
the committed GDS byte-identical (see the reproducibility paragraph above — that
`run_pnr.py --check` receipt is the AC "routed geometry unchanged" evidence, quoted
from #342). At simulation time `options.sdf.corner: "typ"` then *selects* the `typ`
triple of the min/typ/max delays inside that file — a compile-time `iverilog -T` flag,
not an `$sdf_annotate` argument. The SDF's own coverage limit carries over: the SPEF
named 5238 of the 5256 linked nets, so 18 nets take no interconnect annotation.

**Entry mode: `interconnect`, after `all` failed as the documented annotation-mechanism
kill.** The stronger `entries: "all"` was tried first and fails **all 8 tests with one
shared signature** — the first output strobe never appears (`clock: edge 41: rtl
valid=0, model valid=1`) — recorded verbatim in
`../verification/decimator/fv-sdf-decimator-entries-all.report.json`. That is not a
timing outcome and is not recorded as one: the design is timing-clean by a wide margin
(setup slack +179.55 ns at the SDF's own write corner `tt_025C_1v80` on the
195.3125 ns clock; worst across the ten committed STA corners +157.838 ns at
`ss_n40C_1v60`; TNS 0 and zero setup/hold violations at all ten), and klt's own isolation table
(klayout-tools issue #2364, quoted in the report's
`environment.sdf.dropped.iopath_interconnect_only.reason`) documents that on a
timing-clean sky130A design IOPATH annotation kills the simulation in Icarus "even at a
10x-relaxed clock period — an annotation-mechanism kill, not a timing outcome", while
INTERCONNECT-only annotation simulates correctly. The committed request therefore
selects `entries: "interconnect"`, and the committed report states what that drops:
`iopath_interconnect_only` 14797 entries (the requested mode itself) and `timingcheck`
924 entries (Icarus implements SDF delay annotation but no SDF TIMINGCHECK, so
`$setup`/`$hold`/`$width` run against the cell library's placeholder timing). No
*selective* failure — some tests passing, some failing — occurred in either run.

**Reproduce** (from the repo root, pinned klt on `PATH` — e.g.
`uvx --from "klayout-tools==$(cat .github/klt-version)" --with cocotb klt …`;
Icarus >= 13 is required for `options.sdf`). The committed request keeps its
`sources` repo-relative (only the gate netlist); the sky130 cell models are resolved at
run time by `verification/decimator/resolve_fv_sdf.py` (#360; #362), because a
`../../../../.ciel/…` escape would resolve only from a checkout at the primary clone's
depth. The committed reports were produced from the materialized request that helper
emits (absolute paths), PDK resolved by `klt pdk find --pdk sky130A --format json`
(on the producing host: `~/.ciel/sky130A`, open_pdks `f6eeac7…`, the `sim/pdk.json`
pin) — this is the machine-relative-path disclosure: the PDK install path differs per
host, `klt pdk find` is the resolver (the helper refuses an off-pin `SOURCES` stamp):

```sh
# 1. materialize the request (request-relative -> absolute; models appended)
python3 verification/decimator/resolve_fv_sdf.py > /tmp/fv_sdf_run.json
# 2. run (one corner, ~8 min measured; entries "all" fails in ~30 s)
klt functional-verification /tmp/fv_sdf_run.json \
  -o /tmp/klt-fv-sdf-decimator --format json > /tmp/fv-sdf-report.json
# 3. scrub: the pinned klt 0.9.2 always absolutizes environment.sdf.file (the
#    $sdf_annotate shim embeds it verbatim and vvp resolves a relative path
#    against its own cwd), so rewrite the producing checkout's root prefix to
#    repo-relative — the same scrub_paths treatment pnr-decimator.response.json
#    gets (#333); that field is the report's only producing-checkout path.
#    A post-pin klt retypes the field to a hashed repo-relative envelope
#    (klayout-tools #5784).
python3 -c "
import pathlib
repo = str(pathlib.Path('.').resolve()) + '/'
s = open('/tmp/fv-sdf-report.json').read()
assert s.count(repo) == 1, 'expected exactly one producing-checkout path'
open('verification/decimator/fv-sdf-decimator.report.json', 'w').write(
    s.replace(repo, '', 1))"
```

`-o /tmp/…` is load-bearing as for item 5: `environment.results_xml`/`test_log`/
`build_log` come out as `{path: null, scope: "external", sha256: …}` envelopes instead
of the producing host's paths. Both committed reports (`interconnect` and the
`entries: "all"` refusal record) were scrubbed by exactly step 3, and neither carries
any other absolute path.

The recipe re-runs the same seeded simulation — a verification re-run produced
`status: "pass"`, 8/8, with an identical `environment.sdf` block — but it does **not**
byte-reproduce the committed report: the per-test `real_time_s` fields and the `sha256`
envelopes of the scratch logs record one specific run's wall times, so the committed
bytes are that run's record (append-only evidence). This is not `run_pnr.py --check`'s
byte-exact GDS contract; the geometry half of reproducibility stays with the P&R
receipt quoted above.

## Analog partition: `layout/analog/`

Generated GDS of the modulator's analog cells, one directory per cell, and
`analog/modulator.gds`, the assembled analog block that places and wires them
(#29). Each cell was generated standalone first (its own directory, below);
the assembly adds the top-level floorplan, the supply plan and the wiring
between cells, and is the stream the LVS below and #31/#35/#39 read.

| Cell | Directory | Status |
|---|---|---|
| `ota_fd` — fully-differential folded-cascode OTA | `analog/ota_fd/` | generated, DRC `clean`, device count matches the netlist (#118) |
| `integrator` — switched-capacitor integrator + 1-bit feedback DAC | `analog/integrator/` | generated, DRC `clean`, device count matches the netlist per model including the low-Vth split (#119) |
| `clkgen` — non-overlapping two-phase clock generator | `analog/clkgen/` | generated, DRC `clean`, device count matches the netlist on both the line and the `m`-expanded basis (#121) |
| `modulator` — the two integrators, `clkgen`, the vendored comparator and the SR latch in one guard ring | `analog/` | generated; 0 DRC violations of the assembly's own (the vendored comparator brings 158 under this deck); extracted devices, nets and pins match the schematic; LVS `match` against the schematic (#32); ring closed and tied (#29); ERC supply check `clean` (#39) |

### `ota_fd` (#118)

`analog/ota_fd/ota_fd.gds`, top cell `ota_fd`, **356.49 x 144.16 um**
(51,392 um^2). Produced by `analog/ota_fd/gen_ota_fd.py` from
`design/ota/ota_fd.spice`: one `klt gen` call per device group (`diff_pair`
cross-quads for the matched pairs, `mos_array` for the single devices,
`res_array`/`cap_array` for the passives), two `guard_ring` body-tie rings, the
script's own floorplan and met1/met2 router, merged by `klt gen-compose` used as
a placer only. Nothing hand-drawn.

- **Reproducing**: `python3 layout/analog/ota_fd/gen_ota_fd.py --check` regenerates
  into a temp dir and **byte-compares** against the committed stream (it passes; two
  consecutive runs reproduce it exactly). Both the regeneration and the comparison are
  **local-only** — CI installs the pinned klt but no PDK, and every `klt gen`/`drc`/
  `extract` call needs a resolved `sky130A`. CI checks the committed envelopes instead,
  as it does for the digital partition.
- **Build that produced it**: klt `0.10.0` (the `.github/klt-version` CI pin, since the
  bump in #330), klayout `0.30.13`, `sky130A` / open_pdks `f6eeac7` (the `sim/pdk.json`
  pin). Byte-reproducibility is an assertion about that klt build and klayout, so the
  stream and its evidence are regenerated in the same PR when the pin moves.
- **DRC**: `klt drc` (sky130 curated deck at klt 0.10.0, content hash `sha256:325e3e39…`,
  `released: true`) on `ota_fd.gds` is `clean` — **0 violations**, so no rule names to
  quote; report `analog/ota_fd/drc.report.json`. `layers_in_stream_without_rules`: `68/5`
  (`met1.pin` port labels; the `66/13` resistor-ID marker is checked at 0.10.0);
  `rules_skipped`: 53. This is a
  different deck build from the one the digital partition's DRC report quotes
  above, and it is **not** a DRC-clean signoff claim — that stays with #31.
- **Device count**: `klt extract` gives 29 merged devices (14 `nfet_01v8`, 9
  `pfet_01v8`, 3 `cap_mim_m3_1`, 1 `res_high_po`, 2 `res_xhigh_po`), matching the
  netlist's 29 `X` lines; `analog/ota_fd/extract-device-count.json` records both the
  merged and the `mult`-expanded raw counts and names which was compared.
- **Pins and body ties**: all eight `.subckt` ports (`vdda vssa inp inn outp outn vcm
  ibias`) are labelled on `met1.pin` and come back out of `klt extract` as named pins;
  every nFET bulk extracts to `vssa` and every pFET bulk to `vdda` through the two tap
  rings.
- LVS: no standalone report — the cell is compared, twice through the two
  integrator instances, inside the modulator-level LVS
  (`analog/lvs-modulator.report.json`, below). Parasitic extraction (#35) is
  not claimed; power delivery is checked inside the assembly only (ERC, below).

Full floorplan, per-pair matching rationale, routing discipline and the klayout-tools
gaps hit along the way: `analog/ota_fd/README.md`.

### `integrator` (#119)

`analog/integrator/integrator.gds`, top cell `integrator`, **498.11 x 313.32 um**
(156,068 um^2, 4257 flattened polygons). Produced by
`analog/integrator/gen_integrator.py` from `design/integrator/integrator.spice`:
one `klt gen` call per distinct device geometry (11 of them cover all 50 netlist
devices, one block per device — nothing folded into a shared array), ten
`guard_ring` body-tie rings, the script's own floorplan and met1/met2 router,
merged by `klt gen-compose` used as a placer only. **The OTA is instantiated,
not redrawn**: a `blocks[].cell` entry naming the committed
`analog/ota_fd/ota_fd.gds`. Nothing hand-drawn.

- **Reproducing**: `python3 layout/analog/integrator/gen_integrator.py --check`
  regenerates into a temp dir and **byte-compares** against the committed stream
  (it passes; consecutive runs reproduce the 289,704-byte stream exactly).
  Local-only, for the same reason as `ota_fd` — CI installs the pinned klt but
  no PDK.
- **Pinned inputs**: the generator asserts the sha256 of **both**
  `analog/ota_fd/ota_fd.gds` (`852c9b6c…0bf02c2`) and
  `design/integrator/integrator.spice` (`6857c4ca…66e1c9d`) before generating,
  and aborts if either moved. That is what makes the stream detectably stale if
  #143 resizes the OTA or #129/#147 resize a switch drawn here.
- **Build that produced it**: klt `0.10.0` (the CI pin, since #330), klayout
  `0.30.13`, `sky130A` / open_pdks `f6eeac7` — the same build that produced
  `ota_fd.gds`; `blocks[].cell` does not regenerate the OTA,
  so the OTA half of the stream is whatever the committed `ota_fd.gds` holds.
- **DRC**: `klt drc` (sky130 curated deck) on `integrator.gds` is `clean` — **0
  violations**, covering the OTA instance too; report
  `analog/integrator/drc.report.json`. `layers_in_stream_without_rules`: `68/5`
  (`met1.pin`); the `66/13` resistor-ID marker from the OTA is checked at 0.10.0;
  `rules_skipped`: 51.
  The 28 `lvtn` markers are checked (`lvtn.angle.1`, `lvtn.ongrid.1`). **Not** a
  DRC-clean signoff claim — that stays with #31.
- **Device count**: `klt extract` over the stream, minus `klt extract` over
  `ota_fd.gds` alone in the same run, gives this cell's own **50 devices by
  netlist model**: 8 `nfet_01v8`, 14 `nfet_01v8_lvt`, 8 `pfet_01v8`, 14
  `pfet_01v8_lvt`, 6 `cap_mim_m3_1`, plus the OTA's 29 through its instance.
  **The low-Vth split is confirmed by extraction**, contrary to the premise
  #119's acceptance criterion was weakened on; `extract-device-count.json`
  records both that result and the flavour-blind 22/22/6 the criterion asks
  for, and explains the difference from the earlier probe.
- **Pins and body ties**: the sixteen `.subckt` ports are labelled on `met1.pin`
  and come back out of `klt extract`; `outp`/`outn` share a pin with the OTA's
  own `outp`/`outn` labels, which is how the OTA's outputs are shown to be the
  nets `Ci_p`/`Ci_n` sit on. 43 distinct device-terminal nets, the 30 this cell
  declares plus the OTA's 21 less the 8 they share. Every nFET bulk extracts to
  `vssa` and every pFET bulk to `vdda` through the ten tap rings.
- **Mirror symmetry**: the cell has a horizontal axis at y = 143.43 um and each
  capacitor group (`Csi`, `Csr`, `Ci`) is a true mirror pair about it, asserted
  from the placed geometry on every run. The amplifier-side plate of all six is
  bound to the MiM top plate, which is `design/integrator/SIZING.md:72-74`'s "to
  be confirmed in layout" step — though extraction cannot read a plate binding
  back, and whether `c0` is physically the top plate stays #146's question.
- **Summing nodes**: `sump` 121.465 um, `sumn` 122.505 um of drawn wire, the
  shortest nets in the cell that connect more than three anchors, symmetric to
  0.85 % (routed as a matched pair, and gated at 3 % by the generator — the
  first-come routing this pair replaced had drifted the pair to 9.3 %). Nothing
  is shielded, so all eighteen met1/met2 clock crossings are listed
  in `analog/integrator/route-summary.json` and in the cell's README; the
  matched-pair columns left no clock run within 1.0 um of a summing-node run
  on the same layer.
- LVS: no standalone report — the cell is compared, twice through its two
  instances, inside the modulator-level LVS (`analog/lvs-modulator.report.json`,
  below). Parasitic extraction (#35) is not claimed; power delivery is checked
  inside the assembly only (ERC, below).

Full floorplan, plate-binding rationale, the OTA pin-access scheme, and the
klayout-tools gaps hit along the way (#5607, #5608, #5609):
`analog/integrator/README.md`.

### `clkgen` (#121)

`analog/clkgen/clkgen.gds`, top cell `clkgen`, **146.28 x 48.39 um**
(7,078 um^2, 1,610 flattened polygons, nothing above met2). Produced by
`analog/clkgen/gen_clkgen.py` from `design/clkgen/clkgen.spice`: one `klt gen`
call per netlist device line (42 `mos_array` blocks, `dummy: 0`; the four
phase-output inverters' `m=2/3/4` are drawn as `fingers=m`, the integrator's
drawing of its own `mult=4` inverters), two `guard_ring` body-tie rings, the
script's own floorplan and the shared met1/met2 router, merged by
`klt gen-compose` used as a placer only. Nothing hand-drawn. **Nothing about
the schematic is transcribed**: `analog/clkgen/clkgen_netlist.py` re-reads
the netlist on every run and recognises its 18 static CMOS gates (15
inverters, 3 NOR2) structurally, so the generator aborts if the schematic
moves under its floorplan (`GATE_ORDER`) or routing (`NET_ORDER`) tables.

- **Reproducing**: `python3 layout/analog/clkgen/gen_clkgen.py --check`
  regenerates into a temp dir and **byte-compares** against the committed
  stream (it passes; regenerated twice, `--check` passed four times, the
  111,962-byte stream identical each time). Local-only, for the same reason
  as the siblings — CI installs the pinned klt but no PDK.
- **Build that produced it**: klt `0.10.0` (the CI pin, since #330), klayout
  `0.30.13`, `sky130A` / open_pdks `f6eeac7` — the build that refreshed both
  sibling streams. The first attempt at this cell parked on `gen-compose`'s
  router (2AMLogic/klayout-tools#5803, fixed in this release); this one does
  not use that router.
- **DRC**: `klt drc` (sky130 curated deck) on `clkgen.gds` is `clean` — **0
  violations**; report `analog/clkgen/drc.report.json`. 65 rules checked over
  13 layers, 88 inapplicable (no met3+, MiM or via2+ geometry here);
  `layers_in_stream_without_rules`: `68/5` (`met1.pin`). **Not** a DRC-clean
  signoff claim — that stays with #31.
- **Device count**: `klt extract` gives **56 transistors** (28 `nfet_01v8`,
  28 `pfet_01v8`), the netlist's 42 `X` lines expanded by SPICE `m=` — the
  issue's 42-device premise left out the four phase-output inverters'
  `m=2/3/4`. Merging devices that share a model and all terminals gives
  **21 + 21**, the netlist's lines per model. `extract-device-count.json`
  records both bases and the generator asserts both.
- **Pins and body ties**: the seven `.subckt` ports are labelled on 1.0 um
  `met1.pin` pads and come back out of `klt extract`; **the four phase
  outputs leave the north edge, `clk` enters the opposite (south) edge, and
  `vdda`/`vssa` sit on the west edge** — the pin-edge contract #29 assembles
  against (positions in `analog/clkgen/route-summary.json` → `pins`). All 28
  nFET bulks extract to `vssa` and all 28 pFET bulks to `vdda` through the
  two tap rings. 24 extracted device-terminal nets for the schematic's 24.
- LVS: no standalone report — the cell is compared inside the modulator-level
  LVS (`analog/lvs-modulator.report.json`, below) against the `clkgen`
  subcircuit `modulator.spice` embeds, which is this netlist statement for
  statement. Parasitic extraction (#35) is not claimed; power delivery is
  checked inside the assembly only (ERC, below).

Floorplan (one nFET row, one pFET row shifted 3.5 um east so the rows own
disjoint trunk columns, three routing channels), the column plan, the
`m=`/42-vs-56 correction, and the unit tests:
`analog/clkgen/README.md`.

### `modulator` (#29)

`analog/modulator.gds`, top cell `modulator`, **529.36 x 746.89 um** to the
outside of its guard ring (395,374 um^2; 498 cells, 23 layers, 12,630
flattened shapes, nothing above met4). Produced by `analog/gen_modulator.py`
from the three netlists a deck includes (`design/modulator/modulator.spice`,
`design/ota/ota_fd.spice`, `design/modulator/comparator/comparator.spice`),
each pinned by sha256 together with every cell stream it places: the two
integrator instances (#119), the clock generator (#121) and the vendored
comparator (DR-003: `analog/comparator/comparator.gds` is the sibling's
`layout/comparator.gds` at the `reuse.lock.json` pin, byte for byte, never
edited here — `analog/comparator/PROVENANCE.md`). The 20 top-level devices —
the cross-coupled-NAND SR latch (`XNq_*`) and its six-inverter buffering
(`XId*_*`, `XIbs*_*`) — are laid out as a `latch` cell on the clock
generator's own floorplan and router: one `klt gen mos_array` per netlist
device line, two body-tie rings, met1/met2, the gates (2 NAND2, 6 inverters)
recognised structurally from the netlist. The top level then places the five
cells and the ring with `klt gen-compose` (explicit origins) and wires them
on met3/met4. Nothing hand-drawn.

| File | Role |
|---|---|
| `analog/gen_modulator.py` | driver; `python3 layout/analog/gen_modulator.py` regenerates + verifies + emits, `--check` byte-compares |
| `analog/modulator.gds` | the assembled analog block (T1 item 2, analog); hash-pinned by `design/attest/item2-analog-envelope.json` |
| `analog/gds_shapes.py` | the stream reader: shapes, labels and instance transforms of a placed cell, without `klayout.db` (the met3/met4 obstacles and the label sets are read from the pinned streams, never transcribed) |
| `analog/comparator/comparator.gds`, `PROVENANCE.md` | the vendored comparator stream and its pin, sha256 and fetch command |
| `analog/extract-device-count.json` | `klt extract` evidence: device count per model, net count, the ten pins, label groups, the landing probes |
| `analog/ring-check.report.json` | `klt ring-check` on the tap and li1 loops, its negative control, and the vssa tie probe |
| `analog/drc.report.json` | `klt drc` over the assembly and over the comparator alone (the vendored stream's own violations, at the same rule and place) |
| `analog/route-summary.json` | the floorplan with coordinates, every cell's landings, every net's wire, the pins, the latch cell and the ring |
| `analog/lvs_request.json`, `analog/lvs_reference.spice` | the `klt lvs` request and its reference: the T1 item-1 netlists one after another, generated (LVS, below) |
| `analog/lvs-modulator.report.json` | the committed `klt lvs` report (T1 item 4, analog) |
| `analog/run_lvs.py` | LVS driver; `python3 layout/analog/run_lvs.py` regenerates, `--check` re-hashes, `--rerun` re-compares, `--negative-controls` proves the compare discriminates |
| `analog/erc_request.json`, `analog/run_erc.sh` | the `klt erc` supply spec and the entry point of its driver (`run_erc.py`); T1 item 11, analog (ERC, below) |
| `analog/erc-modulator.report.json` | the committed `klt erc` supply report (T1 item 11, analog) |

#### Floorplan (DR-004)

DR-004 gives no coordinates; this is where they are first written down. All
coordinates are in the top cell's frame, in um, and are the committed values
(`analog/route-summary.json` → `floorplan_um`, `cells`, `pins`,
`guard_ring`).

```
  y = 760.145  +=========================================================+  ring, north bar
              |                                                         |
              |   xi1  (integrator, mirror_y)                           |  first integrator:
              |   x 18.33 .. 516.44   y 436.70 .. 750.02                |  farthest from the decimator
              |                                                         |
  y = 436.70  +---------------------------------------------------------+  channel, 100 um
              |  xclk        |    xcmp      |   latch      |             |
              |  clkgen      |  comparator  |  SR latch    |             |
  y = 336.70  +---------------------------------------------------------+
              |   xi2  (integrator)                                     |
              |   x 18.33 .. 516.44   y 23.38 .. 336.70                 |
              |   west pins                       bs    clk  <- y 18.88  |  south edge:
  y =  13.255 +=========================================================+  decimator side
                x = 2.705                                        532.065
```

- **Decimator side: south.** The digital block is reserved the strip south
  of this ring's outer edge (y < 13.255). **Intended separation: 20 um** of
  untouched substrate between that edge and the digital region's own
  boundary — a first reservation, chosen here because DR-004 grades the
  separation rather than deriving it (#35, with the digital block placed);
  #122 assembles the top and may move the decimator within it, but not onto
  another side of this block without a new decision record. The decimator
  is **not** placed here and nothing of it is in this stream.
- **Cells and origins** (`route-summary.json` → `cells`):

  | Instance | Cell (stream) | Orientation | Origin (x, y) | Placed extent x | y |
  |---|---|---|---|---|---|
  | `xi2` | `integrator` (`analog/integrator/integrator.gds`) | none | (20.00, 20.00) | 18.33 – 516.44 | 23.38 – 336.70 |
  | `xi1` | `integrator` (same stream) | `mirror_y` | (20.00, 753.40) | 18.33 – 516.44 | 436.70 – 750.02 |
  | `xclk` | `clkgen` (`analog/clkgen/clkgen.gds`) | none | (30.00, 384.86) | 29.87 – 176.15 | 382.32 – 430.70 |
  | `xcmp` | `gen_compose_0` (`analog/comparator/comparator.gds`) | none | (185.00, 338.31) | 185.00 – 225.59 | 342.70 – 424.74 |
  | `latch` | `latch` (generated by this flow, not committed on its own) | none | (235.00, 390.86) | 234.87 – 301.40 | 388.32 – 430.70 |
  | `guardring` | `GUARDRING` (`klt gen guard_ring`, p+ tap, no well) | none | (2.83, 13.38) | 2.705 – 532.065 | 13.255 – 760.145 |

  `mirror_y` flips top to bottom (`y -> -y` about the origin), so the block
  is symmetric about the channel's mid-line and both integrators face the
  channel with the same edge.
- **Channel**: y 336.70 – 436.70, 100 um between the two integrators, holding
  the clock generator, the comparator and the latch, each 6 um from the
  nearer integrator. **DR-004 item 4**: the clock generator sits in its
  upper band on `vdda`/`vssa`, 6 um below the first integrator — at
  the edge its `phi1e`/`phi2` port landings on that cell sit (3.15 um inside
  it) — and 45.615 um above the second, which it reaches across the
  channel on a trunk; its `phi1`/`phi1b` land deeper in each cell, on trunks
  the length of both integrators.
- **DR-004 item 3**: `xi1` is the north cell; `xi2` (313 um) and the channel
  (100 um) lie between it and the south edge (418 um from edge to edge,
  against 5 um for `xi2`).
- **Outline**: the ring's outer edge, x 2.705 – 532.065, y 13.255 – 760.145.
  The core it encloses (cells plus a 5 um edge margin and the 10 um pin
  margin west/east): x 7.83 – 526.94, y 18.38 – 755.02 (382,397 um^2); the
  ring stands 3 um outside it, 2 um wide.
- **Supplies (DR-004 item 1)**: the block is on `vdda`/`vssa` only; no
  `VDDD`/`VSSD` label or net exists in the stream (the unit tests assert it
  on the stream and on the summary). The comparator's `VDD`/`GND` labels sit
  on `vdda`/`vssa` (`extract-device-count.json` → `label_groups`).
- **Guard ring (DR-004 item 2)**: one `klt gen guard_ring` — p+ tap in the
  p-substrate, `add_well` false, no deep n-well (DR-004 defers that to a new
  record after grading) — tied to `vssa` at its west, north and south taps
  (west: the `vssa` port pad itself at (3.83, 386.70); north (267.385,
  759.02) and south (267.385, 14.38): unlabelled pads on a `vssa` spine each,
  from the `vssa` trunk column). The east tap (530.94, 386.70) has **no
  spine of its own**: one would have to cross the comparator and the latch.
  Three spine ties are what this assembly draws. The east tap is on `vssa`
  all the same, through the ring's own tap and li1 loops, which is what the
  ERC below checks (the ring is one of its substrate regions); #39 found no
  connectivity defect in it and left the geometry as #29 drew it.
- **Pins** (`route-summary.json` → `pins`; one `met1.pin` label per
  `.subckt modulator` port, `vdda vssa vinp vinn vrefp vrefn vcm ibias clk bs`):

  | Port | Edge | x | y |
  |---|---|---|---|
  | `vdda` | west | 8.33 | 348.70 |
  | `vrefp` | west | 8.33 | 353.60 |
  | `vrefn` | west | 8.33 | 357.60 |
  | `vcm` | west | 8.33 | 361.60 |
  | `ibias` | west | 8.33 | 365.60 |
  | `vssa` | west, on the ring's west tap | 3.83 | 386.70 |
  | `vinp` | west | 8.33 | 520.20 |
  | `vinn` | west | 8.33 | 696.25 |
  | `bs` | **south** (decimator-facing) | 524.64 | 18.88 |
  | `clk` | **south** (decimator-facing) | 526.44 | 18.88 |

  **DR-004 items 3 and 4**: the bitstream and the clock are pinned on the
  south edge, the side the decimator faces. Both run east along the
  channel's top band and then south down the 10 um strip between the
  integrators' east edge (516.44) and the pin column (526.44) — no cell
  draws met3/met4 there — so neither crosses an integrator, and the clock
  does not enter the digital block. The bitstream crosses the boundary
  through this one pad; **it is not shielded here**: the shielded crossing is
  drawn at the top level ([Assembled top](#assembled-top-layouttop), below),
  and no `VDDD` clock buffer is drawn anywhere, because the decimator's own
  root buffer is one
  ([DR-015](../spec/decisions/DR-015-domain-crossing.md)).
- **Wiring**: met3 horizontal, met4 vertical, 0.49 um wide throughout
  (the landing pad side klt's access search certifies), 11,480 um of wire in
  22 nets, 544 top-level shapes and 111 via3 cuts. Every macro pin is landed
  where `klt gen-compose`'s `ports_from_labels` + `access` search certifies
  a via1/via2/via3 ladder (37 landings), and the ladder is drawn exactly
  there; the integrators' capacitor plates and OTA escapes are the only
  met3/met4 any cell draws, and are read from the streams as obstacles. The
  two exceptions are `xi1.voutp`/`voutn`, whose labels sit on pads that
  already carry a via1: they are landed on the OTA escape's own met3 run
  under the label (via3 and met4 pad only, `RUN_LANDINGS` in the driver,
  and the first klt gap noted below); the extraction's label groups and
  landing probes prove those two nets.
- **The latch cell**: 66.53 x 42.38 um, 20 `mos_array` blocks in a nFET row
  and a pFET row, two body-tie rings, DRC `clean`; 14 nets, 7 pads — `dp`,
  `dn`, `bs` north on their pFET-drain trunks, `outn`, `outp` south on their
  nFET-gate trunks, `vssa`, `vdda` west — the clock generator's own pin-edge
  contract. `LATCH_GATE_ORDER` and `LATCH_NET_ORDER` are checked against what
  the netlist reader derived before anything is drawn.

#### Evidence

- **Reproducing**: `python3 layout/analog/gen_modulator.py --check`
  regenerates into a temp dir and **byte-compares** against the committed
  stream. It passes: on one host (its own klt a newer dev build, so the
  recorded one was resolved from the pin through `uvx` with the recorded
  klayout), two full regenerations and two `--check` runs each reproduced
  the 854,750-byte stream, sha256 `64c4af36…c109`, and the three cell
  generators' own `--check` passed on the same shared code. The script has
  no randomness and every iteration order is sorted or table-driven.
  **Local-only** like the cells: CI installs the pinned klt but no PDK, so
  it does not re-run the flow. It re-grades the manifest, which re-hashes
  the committed stream against the envelope's pins, and
  `manifests/check_content_hashes.py` checks the manifest's pin against the
  envelope's `provenance.input.content_hash`. The envelope itself
  re-attests without a PDK — `klt signoff --attest 2 --input
  layout/analog/modulator.gds --check design/attest/item2-analog-envelope.json`
  (exit 0; against another stream it exits 3 `drifted`, naming the moved
  fields) — but that is not a gate step: it would mean editing
  `scripts/check-ci.sh`, which is in item 10's attested hygiene set.
- **Build that produced it**: klt `0.10.0` (the `.github/klt-version` pin),
  klayout `0.30.13`, `sky130A` / open_pdks `f6eeac7` — the build that produced
  the three cell streams. `--check` byte-compares only at that build: a host
  klt that is not the one `drc.report.json` records is resolved through `uvx`
  from the recorded `reinstall_spec` with the recorded klayout, and one that
  cannot be resolved exits 2 (`CANNOT VERIFY`) instead of comparing.
- **DRC**: `klt drc` (sky130 curated deck, content hash `sha256:325e3e39…`,
  `released: true`) over the assembly: **158 violations, 0 of them this
  assembly's own.** All 158 are the vendored comparator's, present at the
  same rule and place when the comparator is checked alone under this deck:
  `met1.enclosing_adjacent.via.1` 61, `met2.enclosing_adjacent.via.1` 46,
  `poly.endcap.diff.1` 45, `psdm.width.1` 3, `rpm.width.1` 3. The sibling
  signed that stream off `clean` under klt 0.7.0 and the deck of that day
  (`layout/drc-report.json` at the pin); this deck models rules it does not
  meet. It is imported by pin and never edited (DR-003), so the violations
  are **recorded, not fixed** (`drc.report.json` → `vendored_comparator`);
  they are waived for item 3 by [DR-014](../spec/decisions/DR-014-vendored-comparator-drc-waiver.md)
  ([DRC (T1 item 3, #31)](#drc-t1-item-3-31)). The `latch` cell alone is `clean`, 0
  violations. 102 rules checked over 22 layers, 51 inapplicable (no met5,
  via4, capm2, deep n-well, high-voltage or pad geometry);
  `layers_in_stream_without_rules`: `68/5` (`met1.pin`). **Not** a DRC-clean
  signoff claim — that stays with #31.
- **Device count** (`analog/extract-device-count.json`): `klt extract` over
  the flattened assembly gives, merged on model and all terminals, **18
  `cap_mim_m3_1`, 83 `nfet_01v8`, 28 `nfet_01v8_lvt`, 69 `pfet_01v8`, 28
  `pfet_01v8_lvt`, 5 `res_high_po`, 4 `res_xhigh_po`**, equal to the 236 `X`
  lines of the three netlists flattened and combined the same way. Exactly
  one pair folds on both sides: the two OTAs' diode-connected `XMB1`
  (`xi1.xota.XMB1`, `xi2.xota.XMB1`, both `ibias ibias vssa vssa`), so the
  schematic's 84 `nfet_01v8` lines count as 83. The raw counts — one entry
  per drawn transistor, 396 in all — are recorded beside them and not
  compared, because each cell's own finger and split choice decides them.
- **Nets, pins, labels**: 105 extracted device-terminal nets for the
  schematic's 105; the ten `.subckt` ports come back as exactly the ten pins
  (`--pins` + `--rename-declared-pins` + `--pin-source-cells` on the top's
  ROUTE cell, the positional filter `klt extract` documents for a composed
  assembly — the second integrator's `vinp` label sits on the first
  integrator's output, which a per-name match cannot tell from the `vinp`
  port); every port is a device-terminal net. The 79 `met1.pin` labels in the
  stream (69 carried by the cells and the top's 10 port labels) group exactly
  as the schematic says: 9 nets join differently named labels (`VDD|vdda`,
  `GND|vssa`, `CLK|phi1`, the OTA output and the next stage's input on
  `o1p`/`o1n`/`o2p`/`o2n`, the comparator's and latch's `outp`/`outn`), 8
  label texts sit on 2–3 separate nets as they should (the two OTAs'
  `inn`/`inp`, each integrator's own ports), 79 nets are anonymous.
  `95/20` (`lvtn`, 286 shapes) is outside the deck's connectivity graph; it is
  the low-Vth marker, not a conductor, and the driver fails on any other
  ignored layer. No dead metal: every met3/met4 shape of the top wiring joins
  a net (`dead_metal_summary`: 0 clusters).
- **Landing probes**: `klt extract --probe` at all 53 landing points (both
  integrators', the clock generator's, the comparator's and the latch's —
  `xi2` shares `xi1`'s frame). The extractor's connectivity has the MiM
  device, which klt's landing search lacks (the first gap below), so each
  landing is asked which net lies under it, and that net must carry exactly
  the label texts the schematic puts on the port's net. All 53 do
  (`extract-device-count.json` → `landing_probes`); the flow fails on any
  that does not, on a point on no net and on a probe the extractor did not
  answer.
- **Guard ring**: `klt ring-check` scoped to the ring's cell is `continuous`
  on the tap loop (65/44) and on the li1 loop (67/20), 0 violations each,
  and the negative control — the same ring with its east bar clipped out of
  the window — comes back `broken`, so the check discriminates on these layer
  sets. The tie is asserted with klt's own connectivity: a `vssa` label on
  `li1.pin` at each of the three tied taps, offered to `ports_from_labels`,
  resolves to the one net (it refuses a name on more than one).
- **The latch's own evidence** is in `extract-device-count.json` → `latch`:
  10 + 10 merged devices for 10 + 10 netlist lines, 14 nets, 7 pins, DRC
  `clean`.
- **T1 item 2 envelope and verdict**: `design/attest/item2-analog-envelope.json`
  is `klt signoff --attest 2 --input layout/analog/modulator.gds` under the
  pinned klt, with `--generator` and `--regenerated-hash` taken from the
  `--check` run above: `provenance.input` pins the stream by path and
  sha256, and `provenance.regeneration` records the generator and the hash
  the re-run produced (equal to the committed stream's). The manifest cites
  it as `2.analog` with that same `content_hash`, and the regenerated verdict
  of record grades item 2 / analog `met` with `input_verified: true` on the
  citation and on its artifact binding (the grader re-hashed the committed
  GDS). Regenerate after any change to the stream, in one PR:

  ```
  # the generate path takes its klt from PATH or --klt: use the recorded
  # build, or another klt/klayout writes the stream
  uvx --from "klayout-tools==$(cat .github/klt-version)" --with "klayout==0.30.13" \
      klt --version
  python3 layout/analog/gen_modulator.py --klt <that build's klt>
  python3 layout/analog/gen_modulator.py --check    # must PASS
  uvx --from "klayout-tools==$(cat .github/klt-version)" klt signoff --attest 2 \
      --input layout/analog/modulator.gds \
      --generator "python3 layout/analog/gen_modulator.py --check" \
      --regenerated-hash sha256:<sha256 of layout/analog/modulator.gds> \
      -o design/attest/item2-analog-envelope.json
  # then set 2.analog's content_hash in manifests/sky130-sigma-delta-adc.json
  # to the envelope's provenance.input.content_hash, and regenerate the
  # verdict of record as README.md (T1 evidence) describes
  ```
- Parasitic extraction of this stream is T1 item 7 (analog): `klt pex` over
  `analog/modulator.gds` re-runs the short modulator transient on the
  extracted netlist at the DR-002 anchors, beside the schematic leg
  (`sim/modulator-pex/`, #35). The ERC supply check is claimed (ERC, below);
  the post-layout grade with the decimator in place (DR-004 item 5) is not.
  Nothing here is shielded, and the capacitor arrays' common-centroid layout
  is the integrator cell's (#119).

#### LVS (T1 item 4, analog)

`klt lvs` (pinned klt 0.10.0, klayout 0.30.14, `sky130` curated deck, content
hash `sha256:325e3e39…`, `released: true` — the deck build of this partition's
DRC evidence and of the digital LVS above) on `analog/modulator.gds`, top
`modulator`, against the T1 item-1 netlists is `match` with 0 errors and 11
warnings. Report `analog/lvs-modulator.report.json`; request
`analog/lvs_request.json`; driver `analog/run_lvs.py`. The manifest cites the
report as `4.analog` and the verdict of record grades item 4 / analog `met`
with `input_verified: true`.

**The reference** (`analog/lvs_reference.spice`) is the three netlists a deck
includes — `design/ota/ota_fd.spice`,
`design/modulator/comparator/comparator.spice`,
`design/modulator/modulator.spice` — their bytes one after another behind a
comment header, written by the driver. It is one flat file because `klt lvs`
converts device cards only in the top-level text of a `reference.form:
"subckt-call"` reference: reached through `.include` they stay unconverted and
the reference side has no devices (2AMLogic/klayout-tools#9542). Freshness is
checked twice: `klt lvs --check` re-hashes the reference the report compared
against, and the driver's `--check` and `test_run_lvs.py` hold that reference
equal to the current netlists — the files the item-1 envelope pins and the
transistor-level bench includes.

**What was compared.** 235 devices, 105 nets and the 10 ports, all matched:
83 `nfet_01v8`, 28 `nfet_01v8_lvt`, 69 `pfet_01v8`, 28 `pfet_01v8_lvt`, 5
`res_high_po`, 4 `res_xhigh_po` and 18 `cap_mim_m3_1`, the schematic's lines
per model after the same combine pass `extract-device-count.json` counts. The
reference is flattened (`flatten_reference`) because the extracted layout side
is one flat circuit. Three request options are stricter than klt's defaults,
and the controls below show each is load-bearing:

- `combine_devices`: the layout's 396 drawn unit devices (every finger and
  every cross-quad split) fold into the schematic's 235, so an OTA pair drawn
  2 x W/2 sums to the schematic's `W`. Every MOS is then compared on `L` and
  `W`.
- `compare_mos_flavour`: the low-Vth switches are their own classes
  (`nfet__lvt`, `pfet__lvt`). By default a standard-Vth device in an LVT
  switch's place compares clean.
- `compare_parameters`: resistor `L`/`W` and MiM plate area `A` and
  perimeter `P` are compared. By default nothing about a resistor or a
  capacitor is.

The ten `.subckt modulator` ports are promoted with the extraction evidence's
own filter (`declared_pins`, `pin_source_cells: route__ROUTE$6`,
`rename_declared_pins`) and anchored by name (`anchor_top_level_pins`,
`strict_top_level_pin_count`): each pairs with its own pin.

**MiM caps**: all 18 are recognised as `sky130_fd_pr__model__cap_mim` and
compared on plate area and perimeter. What that does not say: the capacitance
`C` is not compared (the converted reference carries a placeholder value), and
which plate is top is invisible — the comparer permutes a capacitor's two
terminals (the #146 probe in `analog/ota_fd/README.md`). The comparator's
"MOS capacitors" (`XM_CLKCAP`, `XM_C1P/N`) are ordinary `nfet` devices and are
compared as such.

**Power connectivity.** `power_connectivity.status` is `unchecked` by
reference form: a schematic reference carries `vdda`/`vssa` as nets and pins,
so they take part in the ordinary compare and the per-instance pin-to-net
check (which exists for the signal-only gate-level form) does not apply. The
item and `klt signoff` read that as "does not apply", never as "verified".
`supply_nets: [vdda, vssa]` scopes the `net.supply_fragmented` finding to the
block's own rails: none is reported. This is not a rail or grid continuity
check — that is the ERC below (#39), which cites this report as its LVS half.

**Warnings-only disclosures** (all 11 entries, none an error; the verdict is
`match` with these listed): `device.placeholder_value` x3 — `R` and `C` of the
three passive classes are the converter's literal-0 placeholder on the
reference side, so the values were excluded on both sides (geometry is
compared instead); `device.parameter_excluded` x3 — the same exclusion,
attributed to `compare_parameters`; `device.geometry_not_compared` x2 — the
resistors' derived `A`/`P` are secondary parameters and took no part;
`topology` x1 — device class `pnp` has no counterpart and nothing of it was
extracted; `topology.flattened` x1 — the reference's hierarchy was removed
before comparing; `topology.top_level_pins_anchored` x1 — ten ports anchored
by name. MOS junction areas (`AS`/`AD`/`PS`/`PD`) are secondary and not
compared.

**Reproduce** (the curated deck needs no PDK):

```
python3 layout/analog/run_lvs.py                     # regenerate, about 2 seconds
python3 layout/analog/run_lvs.py --check             # exit 0 consistent, 3 drifted
python3 layout/analog/run_lvs.py --rerun             # full compare re-run, no drift
python3 layout/analog/run_lvs.py --negative-controls # about 13 seconds
```

The report is byte-identical across six consecutive regenerations. A run that
lands `status: inconclusive` with a `device.combine_incomplete` warning is
KLayout's own combine nondeterminism (klt's `docs/cli/lvs.md`, its #1185): seen
twice in about 150 runs on this design, both times in a probe with altered
request options, never on a regeneration — re-run.

**Negative controls** (`--negative-controls`): the committed layout against a
corrupted reference, judged under the committed request unless the option
named is changed.

| Reference corruption | Option | Comes out |
|---|---|---|
| gate and source of the first input switch exchanged | — | `mismatch` |
| `vrefp`/`vrefn` exchanged at the first integrator | — | `mismatch` |
| the same | `anchor_top_level_pins: false` | `mismatch` |
| `vrefp`/`vrefn` **and** `dp`/`dn` exchanged at the first integrator | — | `match` |
| OTA input device written at half `W` | — | `mismatch` |
| intact reference | `combine_devices: false` | `mismatch` |
| one LVT switch written as standard Vth | — | `mismatch` |
| the same | `compare_mos_flavour: false` | `match` |
| integrating capacitor plate 31.43 → 31.0 um | — | `mismatch` |
| the same | `compare_parameters` absent | `match` |
| OTA nulling resistor 4.5 → 4.0 um | — | `mismatch` |
| the same | `compare_parameters` absent | `match` |

The double swap compares clean because it is the same circuit: each reference
mux steers its output to `dp ? other : own` either way. The port anchors are
kept although topology already catches the single swap (the third row): they
bind the port names at no cost.

**Not claimed here.** A standalone LVS report per cell (each is compared
inside this one, against the subcircuit `modulator.spice` embeds, which is the
standalone netlist statement for statement); the assembled top (#122); R and C
values, MOS junction areas and capacitor plate order; post-layout extraction
(#35) and power delivery (the ERC below). A second engine's concurring verdict
was not run.

#### ERC supply continuity (T1 item 11, analog — #39)

`klt erc` (pinned klt 0.10.0, klayout 0.30.14, `sky130` device deck, content
hash `sha256:325e3e39…`, `released: true` — the deck build of this
partition's DRC and LVS evidence) on `analog/modulator.gds`, top
`modulator`, with the supply spec `analog/erc_request.json` (content-pinned
by the report) reports `erc_status: clean` — 0 findings — with `vdda` and
`vssa` resolving to exactly one island each. Report
`analog/erc-modulator.report.json`; driver `analog/run_erc.sh`. The manifest
cites that report and the LVS report above as `11.analog`, and the verdict of
record grades item 11 / analog `met`. What the spec asks, and why it is
evidence rather than a formality:

- **One node per rail.** `vdda` and `vssa` are the block's only supplies
  (DR-004 item 1); each resolves to one electrical island across every placed
  cell, and no short is reported between them, in metal or through the
  substrate (`erc.supply_short.substrate` is in `checked`). The vendored
  comparator's own port names for the two rails, `VDD` and `GND`, are
  **not** declared: item 11's no-PDN branch wants every `kind: supply` name
  paired under its own name in the LVS report, and the rails' pin rows carry
  only `vdda` and `vssa`, so the alias form grades `lvs_supply_unproven`
  (2AMLogic/klayout-tools#9563). Their join is still checked: the first
  control below declares them `same_net_as` and must come out clean, and the
  LVS compare puts their terminals on the nets it pairs as `VDDA` and
  `VSSA`.
- **The stackup is the stream's own conductor stack.** li1 to met4, poly as
  the gate role: nothing above met4 is drawn. Under the deck the report's
  `erc_coverage.layers_in_stream_without_declaration` is empty — the
  measurement that no drawn conducting layer lies outside the declaration.
- **Every n-well is tied to `vdda`, each on its own.** The 15 merged n-well
  polygons (`64/20`) are checked one by one; each holds exactly one n+ tap,
  which must reach a `vdda` island through a drawn `licon1` cut
  (`through: licon1`). `65/44` is tap-only, hence `tap_is_dedicated`; the
  `bare-tap` control shows what withholding it costs.
- **Every substrate region is tied to `vssa`.** The p-substrate is asserted
  as the five placed cells' extents and the four bars of the guard ring's tap
  loop (`well_boxes`, from `route-summary.json`): six merged polygons, each of
  which must hold a p+ tap that reaches `vssa`. The complement of nwell, the
  digital spec's form, is one polygon here and passes as soon as any one tap
  anywhere reaches the rail. Quoted from `erc_coverage.well_assertion_coverage`
  because the region is the caller's assertion: `drawn_tap_area_um2` 7099.28,
  `uncovered_tap_area_um2` 0.0, `uncovered_tap_fraction` 0.0 — the assertion
  spans every tap the stream draws.
- **No deep n-well.** The stream draws no `64/18` (DR-004 item 2 defers it to
  a new record), so there is no isolation layer and no dnwell tie to declare.
- **Device bodies are not wires.** `--deck sky130` carves the poly resistors
  (509.16 um² of `res_high_po` and `res_xhigh_po`) and 0.72 um² of `via3` at
  the MiM caps out of the wire graph (`provenance.devices`). Without the deck
  the substrate short is not evaluated but disclosed (`inapplicable:
  substrate_isolation_undecidable`, the `no-deck` control), which leaves
  item 11 `unmet`.

**Reproduce** (the curated deck needs no PDK; the spec's path is recorded
request-relative, so the driver runs from `layout/analog/`):

```
layout/analog/run_erc.sh                      # regenerate, about a second
layout/analog/run_erc.sh --check              # exit 0 consistent, 3 drifted
layout/analog/run_erc.sh --rerun              # --check plus a full re-run, no drift
layout/analog/run_erc.sh --negative-controls  # about 7 seconds
```

`--check` also refuses a spec that no longer describes the layout: a layer it
names that the stream does not draw, a net it declares that the stream does
not label, or substrate regions that are not the floorplan record's. The
report is byte-identical across six consecutive regenerations. Antenna ratios
are not graded (no `--pdk`), so `status` is `not_checked` and klt exits 4 by
design; the script gates on `erc_status`.

**Controls** (`--negative-controls`): the committed stream against a
corrupted spec, each judged under everything the committed spec says except
the corruption named.

| Control | Spec corruption | Comes out |
|---|---|---|
| `comparator-rails-joined` | `VDD`, `GND` declared `same_net_as` `vdda`, `vssa` | `clean`: each of the four names one island |
| `comparator-rails-crossed` | `VDD` declared `same_net_as` `vssa` | `erc.expected_short_missing` (VDD, vssa), `erc.supply_short` (VDD, vdda) |
| `comparator-rails-undeclared` | `VDD`, `GND` declared as supplies of their own | 2 `erc.supply_short` |
| `phantom-digital-rail` | `VDDD` declared as a supply | `erc.unconnected_net`: no labelled geometry |
| `island-count` | `vdda` declared as two islands | `erc.unconnected_net`: 1 island, expected 2 |
| `nwell-on-vssa` | the n-well tie asked for `vssa` | 15 `erc.missing_tie`, one per well |
| `substrate-on-vdda` | the substrate tie asked for `vdda` | 6 `erc.missing_tie`, one per region |
| `empty-substrate-region` | a substrate region asserted east of the ring | 1 `erc.missing_tie`: no tap drawn inside it |
| `trunk-cut` | `via3` left out of the stackup | `erc.unconnected_net` on both rails (5 and 4 islands), 2 `erc.missing_tie` |
| `rail-cut` | `mcon` left out | 15 + 6 `erc.missing_tie` |
| `roles-claimed` | `vdda`, `vssa` made to own every routing layer, li1 to met4 | 2 `erc.unlabelled_conductor`, 79 unlabelled islands each |
| `bare-tap` | `tap_is_dedicated` withheld | `clean_partial`, the n-well tie skipped as `degenerate_tap_declaration` |
| `no-deck` | run without `--deck sky130` | `erc.supply_short` `inapplicable`: `substrate_isolation_undecidable` |

The first is a positive control: it is the only committed way to show the
comparator's rails are one node with `vdda`/`vssa` in the ERC's own
connectivity model.

**What this does not say.**

- **The unlabelled remainder was not measured.** `nets[].roles` is not
  declared: the routing layers carry the block's 79 internal nets that have
  no label (the `roles-claimed` control: made to own li1 to met4, each rail
  measures 79 unlabelled conductor islands), so no layer is a supply's own,
  and `erc.unconnected_net` counts islands that carry the declared label. The
  verdict of record says so: `power_delivery.supply_unlabelled_islands` is
  `{}`. What covers a severed rail instead: every cell's supply pin is
  labelled and every top-level trunk lands on one, so a cut leaves a labelled
  piece behind and reports as extra islands (`trunk-cut`), and every tap must
  reach a labelled island of its rail.
- **The guard ring is checked as a whole.** Its tap loop must reach a
  labelled `vssa` island, which it does through the li1 loop and the west pad
  that carries the `vssa` port. That says nothing about which tap site ties
  it: the east tap, which has no spine of its own, is on `vssa` because both
  loops are continuous (`ring-check.report.json`). Whether it also needs a
  local spine for IR drop or EM is `klt power`'s question, which item 11
  excludes.
- **Diffusion and well continuity are not modelled** (klt's #2180): the graph
  is the declared conductor stack, so a rail joined only through diffusion
  would read as split. The device-aware LVS report above, which matches, is
  the cross-check for that case.
- **Antenna** ratios, **IR drop** and **EM** are not graded here.

#### klayout-tools gaps hit along the way

Filed at `2AMLogic/klayout-tools` under the friction protocol, none of them
design-specific:

- [klayout-tools#9528](https://github.com/2AMLogic/klayout-tools/issues/9528):
  `ports_from_labels` cannot land the integrator's `voutp`/`voutn`. Its
  label-to-net model is the deck's `metals`/`vias` stack, which has no MiM
  device and so cannot keep a capacitor's plates apart where the routing
  stack brings them together. Measured with `klt extract --probe`, which
  has the device: each label sits on its own net, and both landings the
  `access` search certified lie on a third net, the summing node's met1
  strap — 3.75 and 5.05 um from the labels — reported as a success. The
  driver lands those two on the met3 run the label sits over instead and
  lets the extraction prove the net (the label groups and the landing probes
  above), not klt's model.
- [klayout-tools#9529](https://github.com/2AMLogic/klayout-tools/issues/9529):
  no verb lists the individual shapes, labels or instance transforms of a
  stream (`klt cells` and `klt layers` count per cell and per layer), and
  the generators run under a `python3` without `klayout.db`;
  `analog/gds_shapes.py` is the reader that fills the gap for the record set
  klt itself writes.
- [klayout-tools#9542](https://github.com/2AMLogic/klayout-tools/issues/9542):
  `reference.form: "subckt-call"` converts device cards only in the top-level
  text of the reference; reached through `.include` they stay unconverted and
  the reference side has no devices, and an already-quoted relative `.include`
  is read against the temp directory. The LVS reference is one flat file
  because of it.
- [klayout-tools#9543](https://github.com/2AMLogic/klayout-tools/issues/9543):
  `klt lvs --check` cannot resolve the `$PDK_ROOT/<relative>` token a
  `gate-level-verilog` report writes for its pin-order library on a ciel
  store, so a fresh report checks `unverifiable` on its own host;
  `layout/digital/run_lvs.sh` exports the root `klt pdk find` resolves.
- [klayout-tools#9563](https://github.com/2AMLogic/klayout-tools/issues/9563):
  `klt signoff`'s item 11, no-PDN branch, requires every `kind: supply` name
  of the ERC spec to be paired under its own name in the LVS report's
  `net_correspondence`; a name declared `same_net_as` a paired supply is not
  resolved, and a pin row carries only the pin name. The analog supply spec
  therefore declares the two rails only, and the comparator's `VDD`/`GND`
  join is shown by a control (ERC, above).
- [klayout-tools#9567](https://github.com/2AMLogic/klayout-tools/issues/9567):
  no verb writes a copy of a stream with selected shapes removed, so a
  layout-level negative control (a trunk cut out of a copy) needs
  `klayout.db` scripting. The ERC driver's controls therefore corrupt the
  spec, not the layout.

#### Unit tests

`analog/test_gen_modulator.py` (47 tests, fixtures only — the committed
netlists, streams and evidence; no klt, no PDK), run with the rest of the
analog suites:

```
python3 -I -m unittest discover -s layout/analog -p 'test_*.py'
```

They pin the flattened schematic and its sha256 pins, the latch recognised
from the netlist, the label grade on a faithful extraction and on a short
and an open, the landing grade on a faithful probe report and on a wrong
net, the stream reader, the met3/met4 router's obstacle and cut rules, and
the committed stream, evidence, envelope and manifest citation against
DR-004 and against each other. The clkgen suites (`analog/clkgen/`) gained
the NAND2 shape and a caller-supplied gate order.

`analog/test_run_lvs.py` (23 tests, same fixtures-only shape) pins the LVS
evidence: that the reference is the item-1 netlists' own bytes (and those are
the bench's include list, pinned by the item-1 envelope); that the request
carries the load-bearing options; that the committed report is a warnings-only
`match` with exactly the disclosed warning categories, hashing the committed
stream, the reference and the partition's deck, having compared every device
class on its parameters, pairing each port with its own pin, and naming no
host path; that the manifest and the verdict of record cite it for item 4 in
both partitions; and that the digital report is fresh against its own
committed layout and netlist. The driver's gates (reference drift, a control's
one-card rewrite, the pinned-klt resolution) are exercised on fixtures.

`analog/test_run_erc.py` (32 tests, same fixtures-only shape) pins the ERC
supply evidence: that the spec declares the two rails on the conductor stack
the stream draws, with the n-well tie and the substrate regions equal to the
floorplan record's; that the committed report is `clean`, one island per
rail, every tie checked with nothing skipped or inapplicable, hashing the
committed stream, the spec and the partition's deck, with the deck's device
carve-outs applied and naming no host path; that the manifest and the verdict
of record cite it beside the LVS report for item 11, whose analog row reads
`met`; and the driver's gates on fixtures (report problems, each control's
corruption and expectations, spec drift, the entry point).

## DRC (T1 item 3, #31)

`klt drc` under the pinned klt 0.10.0, klayout 0.30.13 and the curated `sky130` deck
(`sha256:325e3e3961a67f0ea98be5aa5157fff686d63cad5943c2c18bcc8ac5d0f2f1fc`), PDK `sky130A`
at the `sim/pdk.json` pin. The partition reports are cited as `3.analog` and `3.digital` in
`manifests/sky130-sigma-delta-adc.json`, and the verdict of record grades item 3 `met` in
both partitions. The assembled top's report is cited there as `3.top`; `klt signoff` has no
row for it and ignores the key, so the verdict of record does not grade it and
`layout/run_drc.py` is its gate. Reports are append-only: `python3 layout/run_drc.py` writes new files named
by the UTC second of the run and replaces nothing; the manifest names the current ones.

| Partition | Stream, top cell | Report | `status` | Waived |
|---|---|---|---|---|
| analog | `analog/modulator.gds`, `modulator` | `analog/drc-modulator-20261209T030003Z.report.json` | `clean` | 158, all the vendored comparator's |
| digital | `digital/decimator.gds`, `decimator` | `digital/drc-decimator-20261209T030003Z.report.json` | `clean` | none |
| assembled top | `top/adc_top.gds`, `adc_top` | `top/drc-adc_top-20261209T154945Z.report.json` | `clean` | 158, all the vendored comparator's |

**The analog partition is clean by waiver, not by geometry** ([DR-014](../spec/decisions/DR-014-vendored-comparator-drc-waiver.md)).
The assembly's own geometry has 0 violations. The vendored comparator
(`analog/comparator/comparator.gds`, the sibling's stream at the `reuse.lock.json` pin,
never edited here) carries 158 markers under this deck, and
`analog/drc_waivers.json` waives exactly those: 21 entries, one per cell definition
and rule id, no globs. `klt signoff`'s citation does not show a waiver
(2AMLogic/klayout-tools#9549), so it is stated here.

| Rule | Count | What the rule measures | PDK's own deck on the bare cell |
|---|---|---|---|
| `met1.enclosing_adjacent.via.1` | 61 | minimum met1 enclosure of via1 on two adjacent edges (0.085 um) | `via1.5a` 61, same marker positions |
| `met2.enclosing_adjacent.via.1` | 46 | minimum met2 enclosure of via1 on two adjacent edges (0.085 um) | `m2.5` 46, same marker positions |
| `poly.endcap.diff.1` | 45 | minimum poly extension past diff at a gate (endcap) | not reported |
| `psdm.width.1` | 3 | minimum psdm width | not reported |
| `rpm.width.1` | 3 | minimum rpm (poly-resistor implant marker) width | not reported |

- **Every waived marker is that cell's own.** `analog/drc-comparator-20261209T030003Z.report.json` is
  the same deck on the comparator alone, unwaived: `violations`, 158, the
  same rule counts, and the same marker positions once moved to where the assembly places
  the cell. `layout/run_drc.py` compares the two marker by marker and refuses any waived
  marker that is not among them, so a violation of this block's own, or a sixth rule in the
  comparator, fails the run instead of being waived.
- **One entry is filed under a cell of this block's.** The bare cell's one unattributed
  marker, a `poly.endcap.diff.1` whose polygon reaches 0.13 um below the placed
  comparator's bounding box, is attributed by bounding-box containment to
  `GUARDRING__core`, the guard ring's container cell, which also holds this block's
  top-level wiring. The entry is admitted only because the bare cell reports that marker
  at that place (2AMLogic/klayout-tools#9548).
- **107 of the 158 are the foundry runset's findings too.**
  `analog/drc-comparator-native-20261209T030003Z.report.json` is one run of `sky130A.lydrc`
  (`--engine klayout`, standalone KLayout 0.30.12) on the bare
  cell: `violations`, 107, `via1.5a` 61 and `m2.5` 46 at the same positions as the two
  via-enclosure rules. The other 51 it did not report, which
  leaves a curated-deck over-approximation and a rule the native deck does not evaluate
  equally open. It is a diagnostic for the waiver justifications and is cited by nothing.
- **The assembled top carries the same 158.** `layout/run_drc.py --top` runs the top
  under the same deck and the same `analog/drc_waivers.json`: `clean`, 0 unwaived, 158
  waived, the same five rules and counts, no unused waiver. The gate is the analog one with
  the comparator's placement moved by the modulator's origin in `top/assembly.json`, so
  every waived marker is still proven to be the bare cell's own at the same rule and place,
  and the top's own 122 shapes and the decimator add none. The waiver ends with the pin move (#511).
- **The successor stream is clean.** The sibling's `main` comparator reports 0 markers
  under this deck (read 2026-12-09 at `67105a8dd507`), so the waiver ends with the pin
  move (#511).

**The digital partition is clean without waivers**: 0 violations, no waiver file, over
105 rules on 20 layers. It is re-run because the report #83 committed was produced at klt
0.8.0: `klt drc --check` on it exits 3 (`provenance.deck.content_hash` `ba0f9788…` against
`325e3e39…`) while `klt signoff` still graded it `met`
(2AMLogic/klayout-tools#9550). `digital/drc-decimator.report.json` stays as history;
nothing cites it. Its driver, `digital/run_drc.sh`, is unchanged, and its `--check` exits
3; a regeneration through it would write a 0.10.0 report over the historical file, which
is why item 3 regenerates through `layout/run_drc.py` instead.

**Coverage, quoted from each envelope's `coverage` block.** The manifest sets
`require_coverage_disclosure`, so `klt signoff` grades item 3 `unmet` /
`coverage_undisclosed` if these lists and the envelopes ever disagree. Neither `clean` is a
full-deck `clean`.

- `coverage.deck_scope` (all three reports): `cap2m`, `capm`, `ct`, `difftap`, `li`, `licon`, `m1`, `m2`, `m3`, `m4`, `m5`, `npc`, `nsdm`, `nwell`, `poly`, `psdm`, `rpm`, `urpm`, `via`, `via2`, `via3`, `via4`, `x`.
- `coverage.layers_in_stream_without_rules`
  - analog: `68/5` (1 entry:
    `met1.pin` port labels).
  - assembled top: `64/5`, `64/16`, `64/59`, `67/5`, `67/16`, `68/5`, `68/16`, `70/5`, `70/16`, `72/5`, `72/16`, `81/4`, `81/23`, `83/44`, `122/16`, `235/4`, `236/0` (17 entries, the same as the digital partition's).
  - digital: `64/5`, `64/16`, `64/59`, `67/5`, `67/16`, `68/5`, `68/16`, `70/5`, `70/16`, `72/5`, `72/16`, `81/4`, `81/23`, `83/44`, `122/16`, `235/4`, `236/0`
    (17 entries: pin and label datatypes of nwell, li1 and met1 to
    met3 among them; no `/20` conductor drawing layer is in the list).
- `coverage.rules_skipped`
  - analog (51): `areaid_re.ongrid.1`, `capm2.enclosing.via4.1`, `capm2.separation.via4.1`, `capm2.space.1`, `capm2.width.1`, `dnwell.angle.1`, `dnwell.ongrid.1`, `hvi.angle.1`, `hvi.ongrid.1`, `hvntm.angle.1`, `hvntm.ongrid.1`, `hvtp.angle.1`, `hvtp.ongrid.1`, `hvtr.angle.1`, `hvtr.ongrid.1`, `met4.enclosing.capm2.1`, `met4.enclosing.via4.1`, `met5.angle.1`, `met5.area.1`, `met5.enclosing.via4.1`, `met5.holes_area.1`, `met5.ongrid.1`, `met5.space.1`, `met5.width.1`, `mf.angle.1`, `mf.ongrid.1`, `ncm.angle.1`, `ncm.ongrid.1`, `nsm.angle.1`, `nsm.ongrid.1`, `nwell.enclosed.hvi.1`, `pad.angle.1`, `pad.ongrid.1`, `pwbm.angle.1`, `pwbm.ongrid.1`, `pwde.angle.1`, `pwde.ongrid.1`, `pwell_rs.angle.1`, `pwell_rs.ongrid.1`, `tunm.angle.1`, `tunm.ongrid.1`, `uhvi.angle.1`, `uhvi.ongrid.1`, `vhvi.angle.1`, `vhvi.ongrid.1`, `via4.angle.1`, `via4.ongrid.1`, `via4.space.1`, `via4.width.1`, `vpp.angle.1`, `vpp.ongrid.1`.
  - assembled top (37): `areaid_re.ongrid.1`, `capm2.enclosing.via4.1`, `capm2.separation.via4.1`, `capm2.space.1`, `capm2.width.1`, `dnwell.angle.1`, `dnwell.ongrid.1`, `hvi.angle.1`, `hvi.ongrid.1`, `hvntm.angle.1`, `hvntm.ongrid.1`, `hvtr.angle.1`, `hvtr.ongrid.1`, `met4.enclosing.capm2.1`, `mf.angle.1`, `mf.ongrid.1`, `ncm.angle.1`, `ncm.ongrid.1`, `nsm.angle.1`, `nsm.ongrid.1`, `nwell.enclosed.hvi.1`, `pad.angle.1`, `pad.ongrid.1`, `pwbm.angle.1`, `pwbm.ongrid.1`, `pwde.angle.1`, `pwde.ongrid.1`, `pwell_rs.angle.1`, `pwell_rs.ongrid.1`, `tunm.angle.1`, `tunm.ongrid.1`, `uhvi.angle.1`, `uhvi.ongrid.1`, `vhvi.angle.1`, `vhvi.ongrid.1`, `vpp.angle.1`, `vpp.ongrid.1`.
  - digital (48): `areaid_re.ongrid.1`, `capm.enclosing.via3.1`, `capm.separation.via3.1`, `capm.space.1`, `capm.width.1`, `capm2.enclosing.via4.1`, `capm2.separation.via4.1`, `capm2.space.1`, `capm2.width.1`, `dnwell.angle.1`, `dnwell.ongrid.1`, `hvi.angle.1`, `hvi.ongrid.1`, `hvntm.angle.1`, `hvntm.ongrid.1`, `hvtr.angle.1`, `hvtr.ongrid.1`, `lvtn.angle.1`, `lvtn.ongrid.1`, `met3.enclosing.capm.1`, `met4.enclosing.capm2.1`, `mf.angle.1`, `mf.ongrid.1`, `ncm.angle.1`, `ncm.ongrid.1`, `nsm.angle.1`, `nsm.ongrid.1`, `nwell.enclosed.hvi.1`, `pad.angle.1`, `pad.ongrid.1`, `pwbm.angle.1`, `pwbm.ongrid.1`, `pwde.angle.1`, `pwde.ongrid.1`, `pwell_rs.angle.1`, `pwell_rs.ongrid.1`, `rpm.angle.1`, `rpm.ongrid.1`, `rpm.width.1`, `tunm.angle.1`, `tunm.ongrid.1`, `uhvi.angle.1`, `uhvi.ongrid.1`, `urpm.width.1`, `vhvi.angle.1`, `vhvi.ongrid.1`, `vpp.angle.1`, `vpp.ongrid.1`.

  Every skipped rule is `inapplicable` / `no_applicable_geometry`: a rule whose layer the
  stream does not draw, so neither report is `clean_partial`. 102 rules ran on
  22 layers in the analog partition, 105 on 20 in the digital one, 116 on 25 in the assembled top.
- **Deep n-well.** The assembled top's `layers_in_stream_without_rules` lists `64/5`, `64/16`
  and `64/59`, all `nwell` pin, label and text datatypes: not a deep n-well layer. No stream
  draws `64/18`. The deck's two `dnwell` rules are in `rules_skipped` for want of
  geometry, and the deck declares `dnwell.1` to `dnwell.5` `unmodeled_rules`, so a stream
  that later draws one ([DR-004](../spec/decisions/DR-004-mixed-signal-floorplan.md)
  defers that decision) would be checked on its angle and grid alone.
- **Guard ring.** The ring's tap (`65/44`) and li1 (`67/20`) are in
  `coverage.layers_checked` of the analog report, so the rules on them ran.
- **Beyond the three fields.** `coverage.unmodeled_rules` lists 348 foundry rule ids the deck does not transcribe
  in each report, and `coverage.unmodeled_notes` carries the deck's own sentence: "The
  curated sky130 deck does not check nsdm/psdm implant enclosure of diffusion and tap,
  overlap of the implants with them, or implant area. A clean verdict says nothing about
  whether diffusion or tap has implant over it."

**Reproduce** (from the repository root):

```sh
python3 layout/run_drc.py --check            # the gates on the committed evidence, then
                                             # klt drc --check on each report (seconds)
python3 layout/run_drc.py --rerun            # ... and a full deck re-run against each report
python3 layout/run_drc.py --verify           # the gates alone: no klt, no PDK
python3 layout/run_drc.py --native           # regenerate all four reports (about 3 minutes)
python3 layout/run_drc.py --top              # only the assembled top: one new report
```

`--check` is a CI step (`scripts/check-ci.sh` runs `klt drc --check` on every report the
manifest leads to), and `test_run_drc.py` pins the evidence and the gates with fixtures only.
A regeneration prints the manifest entries to paste, with each report's `coverage_disclosed`
taken from its own block; the verdict of record is then regenerated as `README.md` (T1
evidence) describes.

**Not covered here.** The assembled top's report is `clean` by the same waiver and is
re-graded by no `klt signoff` row (the tool gap is filed below); its generator's own gate
covers only the crossing's shapes. `layout/top/drc.report.json` is the earlier, unwaived
report the generator wrote: `violations`, the same 158 markers, and cited by nothing. The PDK-native deck is not cited for either partition. Nothing is
said about antenna, density or the `unmodeled_rules` families.

**klayout-tools gaps filed:** [#9548](https://github.com/2AMLogic/klayout-tools/issues/9548)
(waivers are keyed on a cell-definition name, so one cannot be scoped to a placed instance,
and a marker that leaves its instance's bounding box is attributed to an ancestor cell),
[#9549](https://github.com/2AMLogic/klayout-tools/issues/9549) (a `met` DRC citation does
not show that `clean` was reached with `--waivers`) and
[#9550](https://github.com/2AMLogic/klayout-tools/issues/9550) (a DRC report whose deck hash
drifted grades `met`, and the citation carries neither deck hash nor klt version),
[#9617](https://github.com/2AMLogic/klayout-tools/issues/9617) (a mixed-signal manifest has no row
for an assembled top, and an evidence key that matches no row is ignored without a diagnostic).

## Assembled top: `layout/top/`

One stream, `top/adc_top.gds` (top cell `adc_top`), holding the modulator (#29) and the
routed decimator placed per [DR-004](../spec/decisions/DR-004-mixed-signal-floorplan.md) and
joined by the bitstream and the clock. How the two signals cross is
[DR-015](../spec/decisions/DR-015-domain-crossing.md): no level shifter, because both rails
are one supply; no new clock buffer, because the decimator's own root clock buffer
(`clkbuf_0_clk`, `sky130_fd_sc_hd__buf_4`, one cell after its `clk` pin) is the buffer on
`VDDD` that DR-004 item 4 names; and the bitstream on one shielded route tied to `vssa`.

`top/gen_adc_top.py` produces it from the two committed partition streams, each pinned by
sha256 and only read (`analog/modulator.gds` `64c4af36…c109`, `digital/decimator.gds`
`211d42ef…58d676`): `klt gen-compose` is the placer and `klt draw` writes the top's own 122
shapes. Every coordinate is read from the streams (the modulator's two decimator-facing
pads, its outline and guard-ring licon1, the decimator's die boundary and pin stubs), so a
moved input fails on its pin and a re-pinned one re-derives the crossing. Neither
partition's layout is changed.

| File | Role |
|---|---|
| `top/gen_adc_top.py` | driver; `python3 layout/top/gen_adc_top.py` regenerates, grades and emits (about 11 minutes with the pinned klt, 20 with `--negative-control`); `--check` byte-compares the stream and re-binds the evidence (about 10 seconds). Exit 0 pass, 1 regression or stale evidence, 2 cannot verify |
| `top/adc_top.gds` | the assembled stream, top cell `adc_top`; cited by no T1 item yet |
| `top/assembly.json` | the floorplan with coordinates, each crossing's layers and length, the shield, the ports, the input pins, the build and the evidence grades |
| `top/drc.report.json` | the generator's `klt drc` gate: no deck marker within 2 um of any shape the top draws |
| `top/components.report.json` | `klt components` on the li1/met1..met5 stack: the rails, the crossings and the probes |
| `top/components.negative-control.report.json` | the same run on a scratch copy carrying one vssa-VSSD bridge |
| `test_gen_adc_top.py` | the generator's fixtures-only tests (36 tests). It sits in `layout/`, not beside its generator, because the existing `-s layout` discovery entry collects it and a new entry would edit the attested gate script |

**Top cell and outline.** `adc_top` instantiates `modulator__modulator` at the origin, so
#29's coordinates hold unchanged in the top's frame; `decimator__decimator`, mirrored about
x, at origin (522.905, −366.965); and the top's own `route__ROUTE` cell. **Outline x 2.705 –
532.065, y −366.965 – 760.145: 529.36 x 1127.11 um**, the bounding box of the two blocks
(no pad ring, seal ring or die boundary is drawn: out of scope). Ports: the modulator's
`vdda vssa vinp vinn vrefp vrefn vcm ibias` on its west edge and `clk` on its south edge,
and the decimator's `dout[15:0]`, `dout_valid`, `rst`, `VDDD` and `VSSD` where it labels
them. `bs` and `din` are no longer ports: the crossing makes them one net.

**Analog/digital separation: 20 um.** The decimator's die (x 162.685 – 522.905, y −366.965 –
−6.745) is 20 um south of the modulator's outline, from y = 13.255 down to y = −6.745: the
first reservation #29 made, kept as it was. Its edge is 30.1 um below the second integrator
and 443.4 um below the first, so the first integrator is the cell farthest from the digital
block. The decimator is set east so that its pin edge sits beside the modulator's
decimator-facing pin column: both crossings then leave their pads straight south, and
neither enters the digital die beyond its pin stub (DR-004 item 4). Only the two routes and
the shield cross the separation, at x 523.4 – 526.7.

**The crossing.** Each signal continues the modulator's own met4 trunk south and lands on
the decimator's pin stub with one via3 (70/44) and a met3 strip, one width throughout:
0.49 um.

| Signal | From (modulator) | To (decimator) | Run | Landing | Length |
|---|---|---|---|---|---|
| bitstream | `bs` pad, (524.64, 18.88) | `din` stub, (522.505, −187.105) | met4 (71/20), 205.985 um | met3 (70/20), 2.135 um | **208.12 um** |
| clock | `clk` pad, (526.44, 18.88) | `clk` stub, (522.505, −173.505) | met4 (71/20), 192.385 um | met3 (70/20), 3.935 um | **196.32 um** |

Lengths are pad centre to pin label, the run plus the landing (`assembly.json` →
`crossings`).

**The shield** ([DR-015](../spec/decisions/DR-015-domain-crossing.md), decision 5) belongs
to the bitstream alone: a met3 (70/20) ground plane under the run, a met4 (71/20) wall
0.5 um each side of it, and 100 via3 cuts on a 4 um pitch joining the walls to the plane.
It runs from the modulator's pad to the decimator's pin: the walls over y −187.35 – 18.88,
the plane over y −186.46 – 18.235 less a 1.29 um slot at y −174.15 – −172.86, where the
clock's landing passes under it on met3. **It ties to `vssa` and to nothing else**, at one
point: (521.985, 14.38), an mcon on the guard ring's li1 south bar at one of the ring's own
licon1 positions, up the pad stack the modulator's ring ties use; the top labels it `vssa`
there. It is not tied to `VSSD` at the digital end: that would join the two grounds inside
the block, which DR-004 item 1 reserves for the star point off it. The west wall stands
0.5 um from the decimator's die boundary, and the east wall 0.32 um from the clock trunk,
the one gap below 0.4 (the deck's minimum is 0.30).

**Evidence** (klt `0.10.0`, klayout `0.30.13`, the pinned deck `sha256:325e3e39…`, PDK
`sky130A`):

- **Rails separate (DR-004 item 1).** `klt components` over the whole assembled stream on
  li1/met1..met5 with mcon and via1..via4, 17,114 components in all: `vdda` and `vssa` on
  two of them, `VDDD` and `VSSD` on two others, none shared. `top/components.report.json`
  is that output, verbatim except that the components carrying no rail label and named by
  no probe are omitted.
- **Each crossing is one conductor, and the shield is on `vssa`.** The same run's probes:
  the bitstream's pad, run and pin are one component, and it carries both the `bs` and the
  `din` labels; the clock's three probes are another; the shield's tie, both walls and its
  plane are the component the modulator's `vssa` pin is on, which carries no digital label.
- **The grade discriminates.** `--negative-control` composes a scratch copy with one
  met4/met5 bridge from the guard ring to the decimator's `VSSD` strap and runs the same
  `klt components`: `vssa` and `VSSD` then share a component and the rail grade fails
  (`top/components.negative-control.report.json`). The bridge is never committed as layout.
- **The crossing adds no DRC violation.** `klt drc` on the assembled stream reports the
  158 markers the analog partition always had, every one the vendored comparator's
  ([DR-014](../spec/decisions/DR-014-vendored-comparator-drc-waiver.md)), and none within
  2 um of any shape the top draws (`top/drc.report.json`). This is the generator's gate on
  its own geometry, not the assembled top's item-3 report: that is #31's remaining item.

**Reproducing** (from the repository root):

```sh
python3 layout/top/gen_adc_top.py --check       # byte-compare + re-bind (about 10 s)
python3 layout/top/gen_adc_top.py               # regenerate + grade (about 11 min)
python3 layout/top/gen_adc_top.py --negative-control   # ... and the rail control (about 20 min)
python3 -I -m unittest discover -s layout -p 'test_gen_adc_top.py'
```

A regeneration writes nothing unless every gate passes: the four contacts the crossing must
make, `klt drc` and `klt components`. `--check` re-runs the plan and the pre-draw clearance
check in a temp dir, byte-compares the stream at the klt build `drc.report.json` records
(resolved through `uvx` with the recorded klayout when the host klt is not that build),
then requires `klt drc --check` to pass and the two component reports and `assembly.json`
to name the committed stream's sha256. Like the partitions, this flow is local-only: CI
installs the pinned klt but no PDK, so it runs the fixtures-only tests and not the deck.

**Not claimed here.** The assembled top's own DRC report for item 3 (#31), its LVS (#32),
its extraction and post-layout grading (#35), power delivery (#39), a block-boundary timing
budget ([DR-008](../spec/decisions/DR-008-digital-timing-corners.md) item 3: the
decimator's `sta_request.json` still declares none), and pads, ESD and a seal ring. The
bitstream's edge into the shield's capacitance is not simulated, nor the clock's into its
192 um of met4.
