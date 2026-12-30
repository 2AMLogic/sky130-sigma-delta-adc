# sim/integrator-settling — integrator + ota_fd settling bench (issue #53)

**Simulated, transistor-level** (ngspice on `design/integrator/integrator.spice`
with `design/ota/ota_fd.spice`; not the behavioural model). Question: does the
97.66 ns integrate phase (spec row 5) close to 0.01 % (DR-005) for the full
integrator cell, with both sampling caps on the summing node (beta = 0.496,
hand-calc in `design/integrator/SIZING.md`)?

**At the assembled 2.5 µA per OTA, both stages miss 1e-4 at all 45 DR-002
corners** (`record-i532-2p5uA-cbffe78.json`: `int1` **0/45**, worst 3.14e-2;
`int2` **0/45**, worst 2.75e-1, both at `fs`/1.620 V/-40 C). That is the bias
the converter applies, and it is the operating point the cell has to close.
The four historical sweeps used 5 µA per OTA. After the #92 switch fix,
`int1` passed every corner on those earlier cells, while `int2` missed
corners under the case-A load bound. The merged cell's 5 µA grid is open.
[Assembled-bias decision and results](../../spec/decisions/DR-005-corrigendum-01.md)

| Record | Cell | `int1` | `int2` | Vdda = 1.620 V |
|---|---|---|---|---|
| `record.json` | as built (#53) | 29/45 | 10/45 | **0/15 both variants** |
| `record-i92.json` | with the #92 switch fix | **45/45** | 13/45 | **15/15 `int1`** |
| `record-i147.json` | Historical #147 cell (`dee9bbd2`, Sci/Scr PMOS half added), 5 µA per OTA | **45/45** (worst 5.26e-5) | 12/45 | **15/15 `int1`** |
| `record-i129.json` | with the #129 `Sin` low-Vth fix | **45/45** | 13/45 | **15/15 `int1`** |
| `record-i532-2p5uA-cbffe78.json` | Merged #147 and #129 cell (`6857c4ca`), 2.5 µA per OTA | **0/45** (worst 3.14e-2) | **0/45** (worst 2.75e-1) | **0/15 both variants** |

`record-i129.json` (2026-11-17, batch fleet jobs `klt-sim-fca8952108d7` /
`klt-sim-89f25e92a593`) is the #92 table re-run on the #129 cell (the `Sin`
input gate went low-Vth; see `design/integrator/SIZING.md` -> "Issue #129"):
**no corner that passed 1e-4 on `record-i92.json` now fails** — `int1` stays
45/45 (worst 4.8e-5 at `ss`/1.620 V/-40 C, marginally better than `i92`'s
5.9e-5) and `int2` stays at exactly the same 13 passing corners (its residual
is the comparator input capacitance, an open item against #147's switch
family, untouched by a `Sin` change). `record-i92.json` is append-only
evidence of the pre-#129 cell and stays as committed.

Both are the 45-point DR-002 grid per variant (90 points each), all simulated
on the batch fleet, nothing measured. The 1.620 V collapse `record.json` shows
was the cell's `vcm`/summing-node switches losing their overdrive at the low
rail, not the OTA -- see "Mechanism at 1.620 V" below. `int2`'s residual is an
open item against the comparator input capacitance, not a passing result; it is
stated in `design/integrator/SIZING.md` and nothing about it relaxes DR-005.

## Bench (`integrator_settling.cir.tmpl` -> `integrator_settling_{int1,int2}.cir`)

The full cell, including switch Ron and the DAC cap on the summing node.
The isolated cell receives ideal VCM 0.9 V, VREFP/VREFN 1.5/0.3 V and the
per-OTA current selected by `--ibias-ua` (default 5 µA).
Stimulus: vin diff +0.6 V and `dn` = 1 (y = -1), the worst-case first-integrator
step: ideal charge transfer `0.5 * (0.6 + 1.2)` = 0.9 V differential
(0.45 V per side, the same step as `sim/ota-settling`).
Phi1/phi1b/phi1e/phi2/dn are behavioural rail-to-rail sources on Vdda with
200 ps edges and no non-overlap generator (clock generation is out of scope).
A bench-only ideal reset (1 ohm, across `Ci`, closed until 31 ns) starts `Ci`
discharged; the cell has no reset. phi2 stays high after its edge at 35 ns; the
tail gives the settled value.

**Stage phasing.** The integrators are delaying (`sim/bmodel`): while integrator
1 integrates (phi2) integrator 2 only samples in phi1, so its `Sin` is off and
integrator 1's output sees only parasitics: **case B** of `SIZING.md`
(236 uS needed). The `int1` variant uses 0.1 pF per side. The `int2` variant
adds 1 pF per side, the **case A** bound (449 uS needed), because the
comparator input and feedback network loading is not defined yet. Both use the
same cell and step; `int2` is a load bound, not a separate circuit.

## Measurements

Same definitions as `sim/ota-settling`, sampled 97.66 ns after the phi2
mid-edge: `err_phase` (**pass <= 1e-4**), `t_1e4/t_1e3/t_1e2`, `slope_pk`,
`t_slew`, `slew_frac`, and the reference-validity gates `end_ripple_rel`
<= 1e-3 and `step_err_vs_ideal` <= 0.05.

`t_slew` is the elapsed time from the first to the last sample whose
absolute differential output slope reaches at least 80% of its peak. The
peak and threshold use samples after 35.3 ns. A single qualifying sample
gives zero. This output-slope proxy alone cannot determine how long the
OTA input pair steers its tail current into one branch.
[Measurement expressions](../settling_common.py)

## Result (record.json, 2026-11-13)

Jobs `klt-sim-8ea68b4baa34` (int1) and `klt-sim-761cf51b44ee` (int2), AWS batch
fleet, ngspice 47, klt 0.9.2.dev885+ge4c446bd91f2, open_pdks
f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7. Both receipts read `state: failed`:
that is `klt sim` exit code 3, **corners missing their limits**, not a fleet
failure — all 90 points returned measurements.

Worst `err_phase` per process corner (all at 1.620 V / -40 C, the binding
PVT point for both variants):

| Process | int1 pass | int1 worst | int2 pass | int2 worst |
|---|---|---|---|---|
| tt | 6/9 | 0.672 | 2/9 | 0.679 |
| ss | 6/9 | 0.739 | 2/9 | 0.746 |
| ff | 6/9 | 0.551 | 2/9 | 0.562 |
| sf | 6/9 | 0.485 | 4/9 | 0.497 |
| fs | 5/9 | **0.777** | 0/9 | **0.784** |

The grid separates cleanly by **supply**, not by process:

| Vdda | int1 pass | int2 pass |
|---|---|---|
| 1.620 V | 0/15 | 0/15 |
| 1.800 V | 14/15 | 2/15 |
| 1.980 V | 15/15 | 8/15 |

At 1.620 V every corner misses 1e-4, but the failure is not uniform across the
supply corner. At the **8 worst corners per variant** the cell never settles:
`t_1e4` sits at 299-300 ns (the whole transient window) and the `end_ripple_rel`
gate is violated (the output is still moving when the window ends), so
`err_phase` there reads "never settled", not a precise residual. Those 8 are
all five process corners at -40 C, plus tt/ss/fs at 27 C. At 7 of them the
`step_err_vs_ideal` gate is violated too; the exception is tt/27 C, where the
step has reached 0.89 V of the ideal 0.9 V by the end of the window
(`step_err_vs_ideal` 0.011 int1, 0.012 int2, inside the 0.05 gate).
At the **remaining 7** both gates hold, `t_1e4` is 107-257 ns (int1) and
148-273 ns (int2), and `err_phase` is 2.1e-4 to 0.107 (int1) and 2.5e-3 to
0.151 (int2) — a real but bounded residual, not a dead cell. Across all 15,
`err_phase` spans 2.1e-4 to 0.777 (int1) and 2.5e-3 to 0.784 (int2). Among the
37/45 corners per variant where both gates hold at any supply, the worst
`err_phase` is 0.107 (int1) and 0.151 (int2).

## Result (record-i92.json, 2026-11-13) — with the #92 switch fix

Jobs `klt-sim-7c3fda8ee3bb` (int1) and `klt-sim-f11099d8ec3d` (int2), AWS batch
fleet, ngspice 47, klt 0.9.2.dev887+gec7400b7d8e5, open_pdks
f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7. `integrator_netlist_sha256`
`18fc51475f667eea993fbef4e9a3abe7eaa35863ae88f86c25bfb56bc4074d53`;
`ota_netlist_sha256` `7f4724e9631c05760bc98d161100c41b06928b98e0526c027e6a9271d70f7977`,
**byte-identical to `record.json`'s** -- `design/ota/ota_fd` did not change, so
`sim/ota-settling/record-i51-rcm2M-cff100f.json` (45/45) still stands and was
not re-run. Both receipts read `state: failed`, which is `klt sim` exit code 3
(corners missing their limits), not a fleet failure; all 90 points returned
measurements.

**`int1` (0.1 pF, case B): 45/45, every corner inside 1e-4.**

| Vdda | `int1` pass | worst `err_phase`, and where |
|---|---|---|
| 1.620 V | 15/15 | 5.89e-5 at `ss`/-40 C |
| 1.800 V | 15/15 | 4.16e-5 at `sf`/125 C |
| 1.980 V | 15/15 | 3.07e-5 at `ss`/125 C |

The binding corner is `ss`/1.620 V/-40 C at 5.89e-5, a 1.7x margin on the 1e-4
level. `t_1e4` is 52.5-92.5 ns across all 45 corners, i.e. the cell now reaches
the 1e-4 level **inside** the 97.66 ns phase everywhere rather than at 300 ns.
At the nominal tt/1.800 V/27 C corner `err_phase` is 4.56e-6, slightly better
than the 6.4e-6 the as-built cell measured there.

**`int2` (1.1 pF, case-A bound): 13/45 — still failing, and not acceptable.**

| Vdda | `int2` pass | worst `err_phase`, and where |
|---|---|---|
| 1.620 V | 1/15 | 1.42e-3 at `fs`/125 C |
| 1.800 V | 5/15 | 9.34e-4 at `fs`/125 C |
| 1.980 V | 7/15 | 7.74e-4 at `fs`/125 C |

Worst overall 1.42e-3, against 0.784 as built -- a 550x improvement in the
worst residual, and the character of the failure has changed completely: the
`int2` residual is now a bounded settling shortfall spread fairly evenly over
PVT (1.1e-4 to 1.4e-3, worst at 125 C), where before it included eight corners
that did not settle at all. Nominal tt/1.800 V/27 C is 1.06e-4, against 2.28e-4
as built.

**Both validity gates now hold at all 90 points** (`end_ripple_rel` <= 6.5e-6
and 7.3e-6, `step_err_vs_ideal` <= 0.013, against limits of 1e-3 and 0.05),
where `record.json` violated them at 8 corners per variant. So every
`err_phase` in this record is a real residual, not a "never settled" reading.

Whether case A applies at all depends on the comparator input capacitance,
which is still not extracted; 1 pF is a bound, not a measurement. `int2` is
therefore an open item, tracked in `design/integrator/SIZING.md`.

### Mechanism at 1.620 V — the `vcm` / summing-node switches (issue #92)

**Established.** `run_diag.py` -> `diag-i92.json` runs this bench's circuit at
the single binding corner `fs`/1.620 V/-40 C with internal node and device
probes, against both the netlist `record.json` was taken on and the fixed one.
Simulated, one corner, local; not measured.

The twelve `vcm`/summing-node switches (`XSbi_*`, `XSci_*`, `XSti_*`,
`XSbr_*`, `XScr_*`, `XStr_*`) were NMOS-only, gated rail-to-rail on `Vdda`
while passing `vcm` = 0.9 V, so their overdrive is `Vdda - vcm - Vth`. The
probe measures, as built at that corner:

| Quantity | Measured | Meaning |
|---|---|---|
| `Sti` Vgs | 0.713 V | `Vdda - vcm`, and it shrinks with `Vdda` |
| `Sti` Vth | **0.924 V** | 0.9 V source-body bias plus -40 C |
| overdrive | **-0.211 V** | the switch is in subthreshold |
| `Sti` / `Sbi` Id | 111 nA / 116 nA | leakage, not a conducting switch |
| drop across `Sbi` | **+0.281 V** | bottom plate stranded at 1.181 V, not `vcm` |
| `step_dv` | 0.068 V | against an ideal 0.9 V |
| `err_phase` | 0.776 | reproduces the 0.777 in `record.json` |

The other three hypotheses the previous revision of this section left open are
**refuted** by the same probe:

- **Not the OTA's input or output common mode.** The summing nodes sit at
  0.9069 / 0.9079 V and the output common mode at 0.8991 V -- all correct. The
  OTA sees only 0.97 mV of differential input error, so it has nothing to
  drive; the charge never arrives.
- **Not slew limiting.** The tail delivers 67.5 uA and the input pair splits it
  33.8 / 33.6 uA -- balanced, i.e. the OTA is in its linear region throughout.
  A slewing OTA puts the whole tail in one branch (which is exactly what the
  *fixed* run shows at the phi2 edge: 76.3 uA of 76.8 uA in `M1`, then back to
  35.6 / 34.0 uA by mid-phase). The `slew_frac` of 0.82-0.89 this record
  reports at those corners is an artifact of the metric: with `step_dv`
  collapsed to 0.068 V, `slope_pk` is tiny and the "80 % of peak slope" window
  spans most of a nearly flat waveform.
- **Not a PMOS-limited path.** That hypothesis read the process ordering
  (`fs` and `ss` worst, `sf` and `ff` best) as pointing at a slow PMOS, on the
  assumption that sky130's first corner letter is the NMOS. **It is the other
  way round.** In the pinned models (`open_pdks`
  f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7) the second letter is the NMOS:

      grep vth0_diff_0 .../sky130_fd_pr__nfet_01v8__{tt,ff,ss,fs,sf}.corner.spice
      grep -E 'vth0|toxe ' .../sky130_fd_pr__pfet_01v8__{fs,sf}.pm3.spice

  gives NMOS `vth0_diff_0` of fs **+0.0495** > ss +0.0302 > tt -0.0244 >
  ff -0.1007 > sf **-0.1087** V, so `fs` has the *slowest* NMOS and `sf` the
  fastest; the PMOS goes the other way (`fs` 4.01 nm `toxe` and |vth0| 1.048 V
  versus `sf` 4.45 nm and 1.069 V, i.e. `fs` is the *fast* PMOS). The `int1`
  `err_phase` ordering at 1.620 V/-40 C -- fs 0.777 > ss 0.739 > tt 0.672 >
  ff 0.551 > sf 0.485 -- is therefore monotonic in **NMOS** Vth, which is what
  an NMOS switch limit predicts and the opposite of what a PMOS limit would.

**Cross-check that it is the switches and nothing else:** replacing just those
twelve switches with ideal 1 ohm switches, leaving the same `ota_fd`, gives
`err_phase` 9.08e-7 (`fs`), 2.85e-6 (`sf`) and 9.86e-7 (`ss`) at 1.620 V/-40 C,
and 4.29e-7 / 1.43e-6 / 3.08e-6 (`ss` / `fs` / `sf`) at 1.980 V/-40 C. Against
the 0.485-0.777 the as-built cell shows at 1.620 V/-40 C that is five to six
orders of magnitude, and it is 30x to 300x below the 1e-4 criterion -- so the
OTA closes this phase at every one of these corners and the whole failure was
the switch conduction. Bench: `run_variants.py`, results in
`variants-i92.json` (`ideal_*` rows; simulated, one corner each, run locally).

**Fix, and why it is shaped the way it is:** see
`design/integrator/SIZING.md` -> "Why the `vcm` switches need a PMOS half".
In short, each phi2-gated switch gained a low-Vth PMOS half whose gate drive
(`Vsg` = `vcm` = 0.9 V against its gate at `vssa`) does not shrink with `Vdda`,
and the NMOS halves moved to `nfet_01v8_lvt` at identical geometry. The PMOS
halves are small, and `Sci`/`Scr` have none, because their junction
capacitance costs settling at the *high* rail where the NMOS is already strong.

### Versus the hand-calc

Against `SIZING.md` (beta = 0.496, gm 302 uS at the smoke bias point), at the
nominal tt/1.800 V/27 C corner:

| Case | Hand-calc | Measured | Verdict |
|---|---|---|---|
| B (`int1`, 0.1 pF) | 1.1e-5, needs 236 uS | **6.4e-6** | passes 1e-4, as predicted |
| A (`int2`, 1.1 pF) | 1.6e-3, needs 449 uS | **2.3e-4** | misses 1e-4, as predicted |

The hand-calc is confirmed in structure and conservative in magnitude (7x on
case A). The OTA alone passes all 45 corners on its own bench
(`sim/ota-settling/record-i51-rcm2M-cff100f.json`, worst 6.8e-5, same
`ota_fd.spice` sha256 `7f4724e9...` this run used). At 1.800 V and above the
int1-versus-int2 split is what beta = 0.496 loading predicts, and that is
exactly the gap #53 was filed to measure. It does **not** follow that beta
loading explains the 1.620 V failure: the OTA bench drives ideal switches, so
the two benches differ in more than beta (see "Mechanism at 1.620 V" above).

## Result (record-i532-2p5uA-cbffe78.json, 2026-12-26) — at the assembled 2.5 µA per OTA

The bias the converter actually applies: one 5 µA block current shared by two
`XMB1` diodes, 2.5 µA nominal into each OTA
([DR-005 corrigendum 01](../../spec/decisions/DR-005-corrigendum-01.md)).
The stimulus, aperture and OTA netlist (`7f4724e9`) match the 5 µA sweeps.
The assembled-bias grid and its tt probe both use the merged #147 and #129
integrator (`6857c4ca`) at `--ibias-ua 2.5`. The 5 µA grids predate that
merge. The two most recent used the #147 cell (`record-i147.json`,
`dee9bbd2`) and the #129 cell (`record-i129.json`, `00df9de0`).

Jobs `klt-sim-a7138da55443` (int1) and `klt-sim-7bd2167a6a53` (int2), AWS batch
fleet, ngspice 47, open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7. Both
receipts read `state: failed`: `klt sim` exit code 3, **corners missing their
limits**, not a fleet failure -- all 90 points returned measurements. The
int2 submit was refused before launch six times (`batch_no_capacity`, each
600 s capacity wait exhausted) before the seventh was admitted; nothing ran
locally. The two jobs ran from different client klt builds
(`0.10.13.dev12+gec6f6dd06b23`, then `0.10.13.dev94+g043766eec766` after this
host's tool environment was refreshed between them); both fleet runners were
klt 0.10.0.

**Both stages miss 1e-4 at every corner: `int1` 0/45, `int2` 0/45.**

| Stage | Pass | `err_phase` range | `t_1e4` range | Best corner | Worst corner |
|---|---|---|---|---|---|
| `int1` (0.1 pF) | **0/45** | 2.85e-4 to 3.14e-2 | 104 to 154 ns | 2.85e-4 at `ss`/1.980 V/-40 C | 3.14e-2 at `fs`/1.620 V/-40 C |
| `int2` (1.1 pF) | **0/45** | 3.54e-2 to 2.75e-1 | 164 to 259 ns | 3.54e-2 at `ss`/1.980 V/-40 C | 2.75e-1 at `fs`/1.620 V/-40 C |

| Vdda | `int1` worst `err_phase`, and where | `int2` worst `err_phase`, and where |
|---|---|---|
| 1.620 V | 3.14e-2 at `fs`/-40 C | 2.75e-1 at `fs`/-40 C |
| 1.800 V | 1.59e-2 at `fs`/-40 C | 2.31e-1 at `fs`/-40 C |
| 1.980 V | 9.91e-3 at `fs`/-40 C | 1.96e-1 at `fs`/-40 C |

At 2.5 µA on the merged cell, `t_1e4` exceeds the 97.66 ns phase at all
45 corners of each variant. The excess ranges from 6.4 ns
(`ss`/1.980 V/-40 C) to 56.8 ns (`fs`/1.620 V/-40 C) for `int1`, and from
66.5 ns to 162 ns for `int2`. At the seven DR-002 anchors, the first-stage
residual is 63x to 537x the historical #147 value at 5 µA. Both bias and
integrator revision differ between the two grids.
The grid reproduces the nominal probe exactly at tt/1.800 V/27 C (9.0747e-4
and 5.1646e-2, `probe-i532-2p5uA-tt-cbffe78.json`, same request and deck
hashes).

At fixed process and temperature the residual falls monotonically with
supply, at all 90 points. `fs` is the outlier process at both stages: 2.2x to
5.2x the next-worst process at the same point on the first stage (5.96e-3 to
3.14e-2 against 2.85e-4 to 7.01e-3 for the other four) and 1.4x to 1.8x on the
second (1.08e-1 to 2.75e-1 against 3.54e-2 to 1.61e-1).

**Both validity gates hold at all 90 points** (`end_ripple_rel` <= 6.6e-6
(`int1`) and 6.3e-5 (`int2`), `step_err_vs_ideal` <= 0.0122, against limits of
1e-3 and 0.05), so every `err_phase` is a residual against a settled reference.

The output-slope proxy `t_slew` reaches 46.5 ns for `int1`
(`sf`/1.980 V/-40 C) and stays below 0.08 ns for `int2`. At tt/1.800 V/27 °C,
`int2` has a single qualifying sample, giving `t_slew = 0` with a 5.165%
phase-end residual. In the nominal simulation M1 carries 40.80 µA of the
40.90 µA tail at 40 ns (5 ns into integration), and 37.11 µA of 37.35 µA
at 80 ns.
Nearly all the tail current flows through one device at both instants. The
respective contributions of large-signal and linear settling to the residual
remain unquantified.
[Nominal current diagnostic](https://github.com/2AMLogic/sky130-sigma-delta-adc/pull/574#issuecomment-8087329614)

**DR-001 SNDR with fixed stage gains.** For each anchor, model B applies the
two signed transfers from the 0.9 V step at 97.66 ns on every clock, using
the 1.1 pF per-side bound for stage 2. Against the same transistor-level
samples and estimator, all five robust SNDR failures persist (0/20 seeds
within 3 dB). Both indeterminate anchors stay indeterminate, with 6/20 seeds
within 3 dB at `sf`/1.800 V/27 C and 10/20 at tt, compared with 6/20 and
11/20 before. The largest SNDR shifts are 0.31 dB at seed 1 and 1.41 dB at
an ensemble bound, against misses of 6.6 to 25 dB. The integrator-span check
passes at 3 of 7 anchors before and 4 after. The `ff`/1.980 V/125 C and tt
anchors move to pass, and `ff`/1.980 V/-40 C moves to fail.

The replay tests only the fixed gains. The contribution of amplitude- and
state-dependent settling in the assembled converter remains open. The cell
misses DR-005's 1e-4 target at every corner for both tested loads.
[Seven-anchor comparison](../bmodel/xcheck-settling-i532-2p5uA-cbffe78.json) ·
[Method](../bmodel/xcheck_settling.py)

## Result at 5 µA per OTA on the merged cell (issue #539)

DR-005 corrigendum 02 makes 5 µA per OTA the assembled bias.
`record-i539-5uA-int2-6857c4ca.json` holds the `int2` grid (13/45, worst
1.43e-3 at `fs`/1.620 V/125 C; batch fleet, simulated).
`record-i539-5uA-int1-6857c4ca.json` holds the `int1` grid (45/45, worst
5.17e-5 at `ss`/1.620 V/-40 C, both reference gates met everywhere; batch
fleet, simulated). Each is a one-stage record written from a completed
`.partials/` grid with `--record --record-stage <stage>`: it names the other
stage in `missing_stages` and is never a pass.
`probe-i539-5uA-tt-6857c4ca.json` has both stages at tt/1.800 V/27 C (`int1`
2.88e-6, `int2` 1.05e-4).

When the fleet's admission takes longer than klt's 900 s launch timeout
(`batch_launch_unknown`), set `SIM_LAUNCH_TIMEOUT_S=3600`. Every runner that
submits through `settling_common.run_klt` then adds `batch.launch_timeout_s`
to a temporary copy of the request; the committed request is unchanged, and
the settling, noise and transient records carry a `submit_override` block
naming both request hashes.

## `int2` at its assembled load (issue #586)

`o2p`/`o2n` drive only the comparator inputs, so the 1.1 pF bound of
`request_int2.json` is not the load the stage sees. At the assembled load
`int2` passes 45/45: [`sim/int2-load`](../int2-load/README.md). The `int2`
request and records here are kept as the bound they were.

## B-model comparison at permitted input amplitudes

    python3 -I sim/integrator-settling/bmodel_threshold.py --out /tmp/settling.json

Use a fresh path for each summary. Add `--records` to append the two measured
bracket sweeps to `sim/bmodel/records/` and record their paths in the summary.

On the 0.01 settling-error grid, the largest tested value meeting 80 dB is
**0.50** (80.155 dB at exact half-scale). At 0.51 the best of all 12
permitted amplitudes gives 79.673 dB at half-scale. The sweep spans −60 dBFS
to 0.5 · `VREF` (−6.020600 dBFS). These are uncross-checked behavioural
simulations with only `settling_error` varied. Each 4-term Blackman-Harris
FFT analyses 65,536 outputs, 1,639 tone cycles and a 0–20 kHz band with
1.220703125 Hz bins at OSR 128.
[Scan](bmodel-threshold-half-scale.json) · [Passing sweep](../bmodel/records/20261204T084132Z-7a30291f.json) · [Failing sweep](../bmodel/records/20261204T084132Z-8bbcf282.json)

The historical −6 dBFS diagnostic sweep reaches 0.501187 · `VREF`, above
row 11. On the full window it brackets 80 dB at 0.49 (80.506739 dB) and
0.50 (79.969709 dB). Both points use standalone model parameters. The
original 08:04 UTC bracket records mislabelled their source as T-extracted.
The corrected records reproduce all 12 amplitudes at both settings.
[Diagnostic scan](bmodel-threshold-i114.json) · [0.49](../bmodel/records/20261204T083631Z-bd79c8f1.json) · [0.50](../bmodel/records/20261204T083659Z-7a30291f.json)

> **The historical −6 dBFS scan on the shorter analysis window is
> `bmodel-threshold-i107.json` (threshold 0.49, peak 80.48 dB; 0.50 giving
> 79.95 dB), with its bracket records
> `sim/bmodel/records/20261113T143238Z-bd79c8f1.json` and
> `20261113T143255Z-7a30291f.json`.** Until
> [DR-011](../../spec/decisions/DR-011-model-b-analysis-window.md) `run.py`
> generated no sinc^3 filter tail, so its FFT analysed 65,534 of the 65,536
> requested outputs at 1638.95 tone cycles (1.220740 Hz/bin). On the full
> window every point of the scan reads higher -- by +0.0925 dB at
> `settling_error` 0 and +0.0249 dB at 0.49 -- and the crossing does not
> move.

> **Superseded: the threshold was quoted as 0.57 (peak 80.06 dB, 0.58 giving
> 79.57 dB) until issue #107.** `sim/bmodel/sndr.py` multiplied the lobe-summed
> signal-to-noise ratio by the window's ENBW, so every behavioural-model SNDR
> read 10*log10(2.004) = 3.02 dB high. The superseded scan is kept unmodified in
> `bmodel-threshold.json`, and the records that bracketed the old threshold
> (`sim/bmodel/records/20261113T094826Z-1e74d78e.json` at 0.57 and
> `20261113T094837Z-aa4731a8.json` at 0.58) are kept as evidence, not cited as a
> result. The fix is a uniform shift: every point in the re-scan is the old
> value minus 3.02 dB, so the curve's shape is unchanged and only the 80 dB
> crossing moves, from 0.57 to 0.49.

**The transistor-level bench measures a different error.** `settling_error` is
a *linear* gain factor `(1 - settling_error)` applied equally to both integrator
inputs and constant over the record, so it prices only the signal-independent
part of incomplete settling — a second-order loop at OSR 128 absorbs a uniform
loop-gain deficit very well, which is why the number is so large. The failures
measured here are not a uniform linear deficit of that kind: at 7 of the 8
non-settling corners per variant the charge transfer itself is incomplete
(`step_err_vs_ideal` 0.09 to 0.93), and at fixed 1.620 V `err_phase` varies by
more than three orders of magnitude across PVT — signal- and state-dependent in
a way a constant gain factor cannot represent. Whether the dominant term there
is slew limiting or incomplete switch conduction is **not** established by this
record (above). Comparing the two:

- At **1.800 V and above**, the measured error (1.9e-4 int1, 2.9e-3 int2 worst)
  sits more than two orders of magnitude below the 0.50 linear threshold.
  This answers the open risk `SIZING.md` leaves to the B-model: case A's 1.6e-3
  is **not** what limits SNDR at nominal supply. Necessary, not sufficient —
  the distortion term is not modelled.
- At **1.620 V** the worst measured error — **0.777** (int1) and **0.784**
  (int2), both at fs/-40 C — exceeds the 0.50 linear threshold. At this
  supply 6 of 15 corners in each variant exceed 0.50. The sf/-40 C int2
  result of 0.497 falls below it. Seven corners in each variant sit at or
  below 0.16 (worst of those 0.107 int1, 0.151 int2). The measured charge
  transfer is incomplete at 7 of the 8 non-settling corners, a behavior
  outside this linear model. Against DR-005's 1e-4 criterion this is a hard
  failure at **all 15** corners per variant regardless, and that criterion is
  unchanged by the B-model threshold.

## Running

The assembled-bias grid and its seven-anchor grade are the two records named
below (`record-i532-2p5uA-cbffe78.json`, 2026-12-26, and
`xcheck-settling-i532-2p5uA-cbffe78.json`). Both commands refuse to overwrite,
so a re-run on a changed cell takes new `--record-name` / `--record` names.
To reproduce the flow, run the grid on a batch-enabled host, then grade the
seven DR-001 anchors:

```sh
python3 -I sim/integrator-settling/run_settling.py --ibias-ua 2.5 --record \
  --record-name record-i532-2p5uA-cbffe78.json
python3 -I sim/bmodel/xcheck_settling.py \
  --settling-record sim/integrator-settling/record-i532-2p5uA-cbffe78.json \
  --record sim/bmodel/xcheck-settling-i532-2p5uA-cbffe78.json
```

The runner returns 1 after writing a complete record with a failing stage.
A failed submission writes no record. The comparison requires the record at
the assembled bias and uses the stage residuals only where the settled
reference passes both validity gates. For the tt-only comparison, add
`--probe both` to the settling command and `--nominal-only` to the cross-check.
Use new output names for each run. The local probe stamps the parent
45-corner request hash as `grid_request_sha256` beside the simulated deck hash.
The 2026-12-26 int2 grid took seven submissions: six were refused before
launch by the shared Spot vCPU budget while the int1 grid was admitted at
once, and the runner reused the int1 result from `.partials/` on each retry
(`--variant int2`). `xcheck_settling.py` needs numpy (`.venv`, see the
top-level README's Reproduce section).

    python3 -I sim/integrator-settling/make_request.py              # regenerate decks + requests
    python3 -I sim/integrator-settling/run_settling.py --probe int1 # 1 corner, local
    python3 -I sim/integrator-settling/run_settling.py --record     # 2 x 45 corners, batch fleet
    python3 -I sim/integrator-settling/run_settling.py --variant int2 --record  # one variant
    python3 -I sim/integrator-settling/run_diag.py                  # 1 corner + node probes, local
    python3 -I sim/integrator-settling/run_diag.py --write          # ... and save diag-i92.json
    python3 -I sim/integrator-settling/run_variants.py              # 10 single-corner variants, local
    python3 -I sim/integrator-settling/run_variants.py --write      # ... and save variants-i92.json

`run_variants.py` is the switch-isolation cross-check behind "Mechanism at
1.620 V" and behind the PMOS-half size bounds in
`design/integrator/SIZING.md`. It runs the same deck, stimulus and timing as
`run_diag.py` -- so its `err_phase` is comparable to that bench and to
`record.json` -- against four netlists: the baseline cell with its twelve `vcm`
switches replaced by **ideal 1 ohm switches** (`ideal`), the baseline unchanged
(`no_pmos_std`), the baseline with those twelve moved to `nfet_01v8_lvt` and
still no PMOS half (`no_pmos_lvt`), and the working-tree cell (`fixed`). The
three baseline variants are transformed out of `--baseline-rev`, so they stay
reproducible after the fix lands. One corner per row, local, simulated; results
in `variants-i92.json`. It refuses to overwrite (append-only; use `--out`).

The switch-level inputs to the same argument -- on-state Ron and off-state
leakage per device -- are a separate bench, `sim/switch-probe/`.

`run_diag.py` is the diagnosis path, not a record path: it runs
`diag_1v62.cir.tmpl` at **one** corner locally (default `fs`/-40 C/1.620 V, the
binding point) with internal node voltages and device operating points saved,
which `--probe` cannot do and could not reach anyway (`--probe` is pinned to
tt/27 C/1.8 V). It runs that corner twice -- against the netlist in the working
tree and against the one at `--baseline-rev` (default `ffbbb3b`, the commit
`record.json` was taken on, pulled with `git show`) -- so the failing cell stays
reproducible after the fix. It builds its `Xint` line from the netlist's own
`.subckt` port list rather than hard-coding it, because `klt netlist` groups
subckt ports by pin type and the two revisions differ in port order (see
"Limits"). `--corner`/`--temp`/`--vdda`/`--load` move it; `--write` refuses to
overwrite.

The runner refuses a PDK whose `SOURCES` stamp differs from `sim/pdk.json`
(exit 2), never falls back to a local grid, refuses to write a record unless
all 45 points of both variants returned **and every corner produced an
`err_phase`** (a dead fleet job returns 45 empty points, which the count gate
alone would accept), and refuses to overwrite a record (append-only; use
`--record-name`). Each variant is one `klt sim` request (DR-002 full grid,
5 process x -40/27/125 C x 1.62/1.80/1.98 V) submitted with
`--wait-for-capacity 600`, so a refused launch waits with backoff instead of
failing the run.

`--variant` runs one variant; each completed variant is cached under
`.partials/` (gitignored, keyed to the request, deck, included netlist
hashes and PDK stamp) so a capacity refusal on one variant does not discard
the other's 45 corners. Both fresh and cached results must carry matching
report provenance and the actual 45 requested corner identities; older
partials without this metadata require a rerun. Re-run the
missing variant and `--record` assembles both. A variant requested in *this*
invocation is never taken from `.partials/`: if its submit fails, the run
refuses with exit 1 and writes no record, so a failed submit can never be
reported as a result. The raw `klt` report, batch receipt and stderr land in
`.artifacts/` (gitignored) *before* the completeness gate, so a failed or
partial grid is still inspectable.

## Limits

Noise, charge injection, clock-generator timing, Monte Carlo, layout parasitics
and the model-versus-transistor cross-check (DR-001) are not covered.

**`phi2b` skew is not simulated (owed).** The PMOS halves are gated by `phi2b`,
an on-cell inverter of `phi2`, so they switch one inverter delay after the NMOS
halves. This bench drives `phi2` with an ideal 0.2 ns ramp and leaves a 5 ns
gap, and it only exercises the phi2 **rising** edge; turn-*off* of `Sti`/`Str`
against the real `clkgen` non-overlap -- where that skew could briefly leave a
half open into the summing node -- is not covered here and is owed to the
clock-generator timing work. Not measured and not bounded by any number in this
file. The
1 pF in `request_int2.json` is a bound, not the load `int2` drives (see "`int2`
at its assembled load" above). The B-model
threshold covers the linear part of settling only (above). Nothing here is
measured and nothing relaxes DR-005 or the spec.

**Charge injection was a live owed item after the #92 fix; it has been extracted
and it is cheap.** `sim/integrator-ci` (issue #102) measures the residual with
the shipped switch sizes over the DR-002 full grid and a Monte Carlo campaign at
the anchors: the switch-attributable differential sigma under PDK mismatch is
59 to 90 uV per clock (4.9e-05 to 7.5e-05 in model-B `ci_offset` FS units), which
costs **0.17 dB** of peak SNDR in model B (86.00 dB against the 86.17 dB
post-#107 ideal record, both on the pre-#114 analysis window; source B,
uncross-checked). The post/pre growth is
1.84x to 3.61x --
*faster* than the sqrt(W L) this file predicted, because #92 also swapped
standard-Vth for low-Vth on those switches and the area-only argument omits that
term. Records: `sim/integrator-ci/record.json`, `record-mc.json`; discussion and
limits: `sim/integrator-ci/README.md`; the corrected argument:
`design/integrator/SIZING.md` -> "kT/C and charge injection".

That bench also found something this one cannot see: at `ss`/1.620 V/-40 C the
**input** sampling switch `Sin` charges `Cs` to only ~46 % of a +/-0.1 V
differential input in a full 90 ns phi1, while the integrate phase at that same
corner settles exactly. This bench never saw it because its stimulus is the
worst-case *large* step (`vinp` = 1.2 V), where `Sin`'s PMOS half has ~0.3 V of
overdrive instead of ~0.1 V, and because it measures the integrate phase only --
it does not check that the sampling phase completed. Tracked as #106.

**Port-order drift in the committed netlists.** `klt netlist` (klt
0.9.2.dev885, xschem 3.4.7) orders a subckt's ports by **pin type** --
`iopin`, then `ipin`, then `opin` -- not in the schematic's pin declaration
order, even though `integrator.sch` comments that "Order sets the .subckt
terminal order". So regenerating `design/integrator/integrator.spice` moved
`voutp`/`voutn` from positions 5-6 to the end, and the three decks that
instantiate the cell had to move with it. `design/modulator/modulator.spice`
was already on the type-grouped order, so the two committed netlists had
disagreed since before this issue; `klt netlist --check` exits 3 against the
pre-#92 `integrator.spice` on `main` and no CI job runs that check. This change
regenerates `design/modulator/modulator.spice` as well, so its embedded
`integrator` body now carries the low-Vth switch fix too -- without that, every
assembled-modulator deck (which includes `modulator.spice`, never
`integrator.spice`) would have kept simulating the unfixed cell. A
silently-reordered port list is a tool gap worth filing against klayout-tools:
it can only be caught by an electrical test, and here it showed up as the
summing node sitting at -0.48 V in a diagnosis run. Filed as
klayout-tools#5473 (a narrower follow-up to its closed #4524, whose `--check`
diagnostic is what identified it).

### First-stage chopper (#533)

    python3 -I sim/integrator-settling/run_settling.py --chopped-int1 --probe both --record --record-name probe-chop-tt.json
    python3 -I sim/integrator-settling/run_settling.py --chopped-int1 --hosts 5 --record --record-name record-chop-grid.json

These cases use the same 5 µA single-OTA bias, 0.1 pF per-side load,
0.9 V differential step, settling instant and end-reference checks as
`int1`. A bench-only switch preloads each latch storage node while the Ci
reset is closed. The preset opens at 8 ns, the reset at 31 ns and φ2 rises
at 35 ns. The gate differential must maintain at least 0.8 of the actual
rail throughout φ2. `chop_pos` and `chop_neg` select opposite orientations.
The new standalone integrator netlist includes both OTA and divider.
