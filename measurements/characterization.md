# Characterization report (T1 item 8)

Per-spec-row performance against [`spec/modulator-adc.md`](../spec/modulator-adc.md) §1.1,
with the evidence record each verdict rests on. Everything here is **simulated**
(B = behavioural model, T = transistor-level ngspice, RTL sim = cocotb/Icarus,
synthesis = Yosys via `klt`); nothing is measured. `measurements/` holds no
silicon data.

This file is hand-assembled and is the only place a verdict is written down. It
is bound to its evidence by `attestation/item8-envelope.json`, generated and
re-checked by `attestation/item8_envelope.py` (CI: `.github/workflows/signoff.yml`).
`klt signoff --attest` does not accept item 8 in the pinned klt (0.8.0 offers
only items 1, 9 and 10), so the pin-compatible form is the bare generic
envelope that item 8 is graded on; see the CI step for what `--check` covers.

**State as of this report: item 8 is not met.** Rows listed `partial` or `pending` wait on
loop scaling (#148), first-stage flicker cancellation (#533), ratification of
the long-record DR-001 cross-check (#290), Monte Carlo and post-layout
(#34, #35), and the uncovered STA corners (a declared gap under DR-008,
`spec/decisions/DR-008-digital-timing-corners.md`).
The item-5 tracker #33 closed 2026-11-17 on a Curator verdict of record
(item 5 analog `unmet`, digital `met`). Its remaining circuit work covers
integrator swing (#148) and first-stage flicker cancellation and verification
in the assembled modulator (#533). Monte Carlo (#34) and post-layout (#35)
are outside item 5. The per-row mapping below carries the item-5 verdict.

## Per-row characterization

Verdict is one of `evidenced` (the cited record covers the row as far as its
evidence column says, and passes), `partial` (a cited record covers part of the
row; the rest is named), `pending` (no record yet). A `pending` or `partial`
row names the open issue that supplies the rest. "Binding corner" is the worst
corner in the cited record, or the only one it has.

| Row | Parameter | Verdict | Binding corner | Evidence | Remaining |
|---|---|---|---|---|---|
| 1 | Signal bandwidth 20 kHz | partial | none (band is the analysis configuration every record stamps) | `sim/bmodel/item5-model-run.json` (B, rows 1 and 4, all seven DR-002 anchors; band 0-20 kHz) | T-level band evidence waits on the bench re-run (#148); post-layout: pending (#35) |
| 2 | Peak SNDR >= 80 dB | partial | ss/1.620V/125C (71.35 dB) | `sim/bmodel/item5-model-run.json`, `sim/bmodel/xcheck-record.json` (B with T-extracted corner parameters; 65,534 analysed sinc³ outputs per FFT, the pre-#114 window) | All seven B peaks fall 6.8–8.7 dB below target. The 1024-clock T record cannot resolve in-band SNDR, and the long-record cross-check method awaits DR-001 ratification (#290). Re-extract the parameters and repeat the cross-check and sweeps when loop scaling (#148) or first-stage flicker cancellation (#533) changes the circuit. |
| 3 | 2nd-order single-bit SC modulator | partial | all seven DR-002 anchors (1024-clock transient) | `sim/modulator-tran/record.json`, `sim/bmodel/xcheck-record.json`, `sim/bmodel/model.py` | The 1024-clock transient leaves the DR-001 in-band SNDR leg incomplete. Re-run the long T transient and cross-check on the assembled circuit when loop scaling (#148) or first-stage flicker cancellation (#533) changes it. |
| 4 | OSR 128 | evidenced | all seven DR-002 anchors (B) | `sim/bmodel/item5-model-run.json` (rows 1 and 4) | none |
| 5 | Modulator clock 5.12 MHz | partial | all seven DR-002 anchors (1024 clock edges) | `sim/modulator-tran/record.json` (phi1_edges, bs_edges pass at every anchor), `sim/modulator-pex/report.json` (P: phi1_edges 1024 and bs_edges within limits on the extracted leg at all seven anchors) | raw klt sim report not retained, so no envelope cites it; envelope credit waits on #148 (or upstream klt row-scoped citation credit, klayout-tools issue 6027) |
| 6 | Output rate 80 kSps | evidenced | tt/27C/1.80V (RTL sim) | `verification/decimator/record.json` | none for function; corner timing evidenced at the ten declared liberty corners (`layout/digital/sta-decimator.report.json`), which DR-008 sets as the digital partition's corner set; the other 35 DR-002 points are a declared gap under DR-008, not evidenced and not closable by a further STA run |
| 7 | 16-bit two's complement word | evidenced | tt/27C/1.80V (RTL sim) | `verification/decimator/record.json` | none |
| 8 | Passband ripple <= 0.1 dB | evidenced | analytic (0.0401 dB peak-to-peak) | `verification/decimator/record.json` | none |
| 9 | Stopband >= 90 dB (alias bands), >= 75 dB (gaps) | evidenced | analytic (93.91 dB at 300 kHz alias bands, 79.20 dB at 284.5 kHz gaps) | `verification/decimator/record.json` | none |
| 10 | CIC order >= 3, then FIR | evidenced | none (structure; CIC order 4, 41-tap FIR) | `rtl/decimator.v` | none |
| 11 | Differential input <= 0.5 VREF | partial | all seven DR-002 anchors (swing measured and failing) | `sim/modulator-tran/record.json` (o1/o2_swing_pp fail the 1.39 Vpp section 5.4 bound at every anchor, worst 3.500 Vpp; #148), `sim/modulator-pex/report.json` (P: both fail the same bound on the extracted leg at every anchor, o1 worst 3.214 Vpp) | swing failure recorded, not fixed (#148); raw klt sim report not retained, so no envelope cites it; envelope credit also waits on #148 (klayout-tools issue 6027 upstream) |
| 12 | Supply 1.62-1.98 V | partial | 1.62 V and 1.98 V anchors (transient ran) | `sim/modulator-tran/record.json` (seven anchors spanning the supply range; no row-12-tagged limit) | no row-12-tagged measurement in any committed envelope; the spec_row 12 tagging is deferred to the next justified re-run, owned by #148 |
| 13 | P_ana <= 1 mW, P_dig reported | partial | ff/1.980V/125C (0.5804 mW, pass) | `sim/modulator-tran/record.json` (p_ana tagged row 13, pass at all seven anchors), `sim/modulator-pex/report.json` (P: p_ana passes on the extracted leg at all seven anchors, worst 0.6179 mW at ff/1.980V/125C, 4.7-5.8 % above the schematic leg), `layout/digital/power/power-decimator.json` (P_dig, simulated: 0.4069-0.7092 mW over the ten declared liberty corners under a stated activity basis, DR-016; higher than before the #559 re-route, which took the netlist from 19 688 to 19 848 instances, see DR-016-corrigendum-01) | raw klt sim report not retained, so no envelope cites it; envelope credit waits on #148 (klayout-tools issue 6027 upstream); P_dig is reported on the ten DR-002 points that have a liberty stand-in and is a declared gap on the other 35 (DR-016) |
| 14 | DRC + LVS clean, post-layout | partial | all seven DR-002 anchors (extracted leg) | `sim/modulator-pex/report.json` (P: the modulator alone, extracted from `layout/analog/modulator.gds` and re-simulated; the decimation filter is not in the stream), `layout/digital/sta-spef-decimator.report.json` (the digital partition's post-route timing with its extracted parasitics: constrained, zero setup and hold violations, at all ten declared corners, on nominal-interconnect parasitics; it also reports 1 max-capacitance net and 11 max-transition rows at ss_n40C_1v60, see DR-020, proposed), `layout/analog/drc-modulator-20261209T211532Z.report.json` (the analog partition's DRC: clean, 0 violations, no waiver), `layout/digital/drc-decimator-20261225T162324Z.report.json` (the digital partition's DRC: clean, 0 violations, no waivers), `layout/top/drc-adc_top-20261225T162519Z.report.json` (the assembled top's DRC: clean, 0 violations, no waiver; no klt signoff row re-grades it, and the layout generator's DRC gate is its only check) | post-layout with the decimation filter in place and a digital activity vector is not evidenced: a declared gap for T1 item 7 per `spec/decisions/DR-017-item7-digital-in-place-declared-gap.md` (no klt route; the assembled top stream exists), the row stays open under #35; DRC is met with no waiver (T1 item 3 in the verdict of record) and LVS is met in both partitions (T1 item 4 in the verdict of record) |

### Notes on the cited records

- **Rows 1, 2, 4 (B with T-extracted corner parameters), added 2026-11-16
  (#128).** `sim/bmodel/item5-model-run.json` (the klt `model-run` envelope,
  generated by `sim/bmodel/make_item5_envelope.py`) cites seven long records,
  one per DR-002 anchor: `sim/bmodel/records/20261116T202*.json`. Each run
  requested 65,536 outputs. Its sinc³ FFT analysed 65,534 (1638.95 cycles at
  2000.73 Hz, 1.220740 Hz/bin), with a 4-term Blackman-Harris window over
  0–20 kHz, DC and tone-lobe bins excluded, OSR 128 and fs 5.12 MHz. That is
  the window `run.py` used before
  [DR-011](../spec/decisions/DR-011-model-b-analysis-window.md) supplied the
  `sinc^3` filter tail; these seven records predate it, are kept as recorded
  and were not re-run for #114.
  Each 12-point sweep peaked at −6 dBFS (0.501187 · `VREF` peak), slightly
  above the row-11 limit of 0.5 · `VREF`. Parameters come from
  `sim/bmodel/corners/<anchor>.json` (generated by
  `sim/bmodel/make_corners.py` from the committed T records: OTA DC gain
  `sim/ota-gain/record.json`, settling `sim/integrator-settling/record-i92.json`,
  charge injection `sim/integrator-ci/record.json`, thermal noise
  `sim/integrator-noise/record-i140.json`, comparator offset and hysteresis
  `sim/comparator-decision/record.json`; every parameter names its record and
  hash, and `ci_gain_error` and `jitter_rms_s` are declared no-T-source, not
  defaulted). Peak SNDR: 73.24 dB (sf), 73.20 (ff/-40C), 72.39 (tt), 72.39
  (ss/-40C), 72.20 (ff/125C), 71.56 (fs), 71.35 (ss/125C) — **every corner
  below the 80 dB row-2 target and every corner uncross-checked**: DR-001
  item 3's cross-check is incomplete at every anchor
  (`sim/bmodel/xcheck-record.json` — the committed T record is 1024 clocks,
  at which the in-band SNDR leg is not computable), so none of these numbers
  carries row 2 (spec section 1.2). They are recorded as the per-corner B
  results the spec asks the model to provide; the rows the envelope does
  carry are 1 and 4 (band and OSR configuration). The ideal-parameter record
  below remains the DR-001 item 1 baseline. #148 (integrator swing) and #138
  (first-integrator noise investigation) were open when these numbers were
  recorded at tree commit 9fa9dd8. The subsequent OTA resize screen retained
  the original sizing. The assembled baseline in
  `sim/modulator-noise/record-i143.json` exceeds the DR-009 flicker allocation
  by 17.3–20.7 dB at all 45 corners. The recorded sweeps describe the original
  circuit. A change under #148 or #533 requires a re-run of `make_corners.py`,
  the cross-check and the sweeps.
- **Row 2's cross-check (#128).** `sim/bmodel/xcheck-record.json`: model B,
  loaded with each anchor's corner parameters, run on the committed
  per-clock input sequence of the short T transient
  (`sim/modulator-tran/samples/`, 1024 clocks), integrator waveforms and
  in-band power compared per corner. In-band power agrees within 0.11 dB at
  every anchor (limit 3 dB, DR-001's tolerance verbatim); loop duty within
  0.05; integrator span within 10 % at five anchors, failing at
  ss/1.620V/125C (o1 16.9 %, o2 29.9 %) and ss/1.620V/-40C (o1 11.2 %) — the
  span failures are consistent with #106 (input sampling ~46 % incomplete at
  ss/-40C) and #148, recorded not fixed. That verdict carries an error bar:
  the leg's own seed-realisation spread is recorded in
  `sim/bmodel/records/20261118T052554Z-abf448d4.json` — simulated, model B
  with T-extracted corner parameters, only the model's seed parameter varied
  (20 seeds), on the committed 1024-clock T input — with the peak-to-peak
  integrator-state spread across the seed draw given per anchor against the
  same 10 % gate: o2 exceeds it at all seven anchors (ff/125C 16.8 %,
  ff/-40C 24.2 %, fs 18.3 %, sf 19.8 %, ss/125C 18.4 %, ss/-40C 22.3 %,
  tt 18.0 %), o1 at three of seven (fs 10.8 %, ss/125C 10.5 %, tt 10.3 %;
  the other four 7.6-9.9 %). The committed span verdict at the
  near-threshold anchors is therefore partly a property of the seed draw,
  not only of the model: at ss/1.620V/125C the implied verdict range lies
  entirely above the gate for both integrators (o1 11.0-23.3 %, o2
  15.4-38.7 %, 0 of 20 seeds within), and at ss/1.620V/-40C it straddles it
  (o1 7.7-18.9 %, 2/20 seeds within; o2 0.8-24.1 %, 8/20). Every corner is
  reported `incomplete` (never passed): DR-001's in-band SNDR leg is not
  computable at this record length. Sample-wise bitstream agreement is
  recorded but not gated (a single-bit loop is chaotic;
  `sim/modulator-tran/README.md`).
- **Row 3 (#128 update).** The assembled modulator's transistor-level
  behaviour is now recorded beyond the tt load check:
  `sim/modulator-tran/record.json` ran the full netlist stack
  (`design/modulator/modulator.spice` with the cell netlists) at all seven
  DR-002 anchors for 1024 clocks, and `sim/bmodel/xcheck-record.json`
  compares model B against those bitstreams and integrator waveforms. A later
  4096-clock transient (`sim/modulator-tran/record-long.json`) covers the
  original circuit. Its use for row 2's SNDR cross-check awaits ratification
  of DR-001 corrigendum 01 (#290).
- **Rows 5, 11, 12, 13 (T, #125 through #128).**
  `sim/modulator-tran/record.json`: ngspice, seven DR-002 anchors, 1024
  clocks each, every measurement carrying `limits` and a `spec_row` tag. Row
  5: phi1_edges 1024 of 1024 and bs_edges within limits at every anchor.
  Row 11: o1_swing_pp up to 3.500 V and o2_swing_pp up to 2.256 V against
  the 1.39 Vpp bound — failing at every anchor (#148). Row 13: p_ana worst
  0.5804 mW at ff/1.980V/125C against the 1 mW limit — passing at every
  anchor; the vcm source is reported as p_vcm and is not in the sum. Row 12:
  no row-tagged measurement. The bench's raw `klt sim` report was not
  retained (`sim/modulator-tran/.artifacts/` is gitignored), so the manifest
  declares these rows gaps with those findings in the gap reasons rather
  than citing an envelope that does not exist; re-running the bench to
  regenerate a citable report is out of scope (#125's bench). Per the #33
  verdict of record, rows 5 and 13 pass their limits at all seven anchors
  but klt 0.9.2 credits no per-row coverage from a failing envelope
  (2AMLogic/klayout-tools#6027), so they resolve when #148 lands or klt
  gains row-scoped citation credit.
- **Rows 1, 2, 4, 11 (B, ideal parameters).**
  `sim/bmodel/records/20261204T075818Z-f8b2fa44.json`:
  source B, ideal parameters (no finite gain, settling, charge injection, kT/C
  noise or comparator offset), uncross-checked against transistor level. The
  sinc³ FFT analyses all 65,536 requested outputs with a 4-term
  Blackman-Harris window (1639 cycles at 2000.73 Hz, 1.220703 Hz/bin), band
  0–20 kHz with DC bins 0-4 and tone-lobe bins 1635-1643 excluded, OSR 128,
  fs 5.12 MHz, output rate 80 kSps. At the diagnostic −6 dBFS input
  (0.501187 · `VREF`), ideal peak SNDR through sinc³ is **86.26 dB**.
  Row 2 remains open pending cross-checked corner evidence.

  At the permitted 0.5 · `VREF` peak (−6.0206 dBFS), ideal model B gives
  86.352 dB through `sinc^3`. The specified
  row-10 chain gives **84.672 dB**, **4.67 dB above target** at this tone
  (source B + bit-exact RTL model, simulated). Both FFTs discard the first
  12 outputs and analyse the next 65,536 (1639 cycles, 1.220703 Hz/bin)
  with the same tone, window, band and exclusions. The comparison
  record binds both model sources and the RTL and coefficient files.
  [Half-scale decimator cross-check](../verification/decimator/xcheck-row11-20261203T200607Z.json)

  **Supersedes 86.17 dB** from
  `sim/bmodel/records/20261113T142853Z-f8b2fa44.json` (reproduced as
  `20261130T201422Z-f8b2fa44.json` and `20261203T200546Z-f8b2fa44.json`;
  kept as evidence, not cited as a result). Until
  [DR-011](../spec/decisions/DR-011-model-b-analysis-window.md) `run.py`
  generated no filter tail, so the FFT analysed 65,534 of the 65,536
  requested outputs (1638.95 cycles, 1.220740 Hz/bin) and the tone was not
  coherent in the window it measured. The parameters are unchanged (same
  `params_sha256` `f8b2fa44...`); only the window moved: 86.170506 dB over
  65,534 outputs to 86.262995 dB over 65,536, **+0.0925 dB**, both source B,
  simulated, N = 2^16, 4-term Blackman-Harris, 0–20 kHz.

  **Supersedes 89.19 dB** from `sim/bmodel/records/20261023T172440Z-f8b2fa44.json`
  (kept as evidence, not cited as a result). `sim/bmodel/sndr.py` multiplied the
  lobe-summed signal-to-noise ratio by the window's equivalent noise bandwidth,
  so every behavioural-model SNDR read 10*log10(2.004) = 3.02 dB high; issue
  #107 removed the factor. The parameters are unchanged (same `params_sha256`
  `f8b2fa44...`) — only the estimator moved. Margin to the 80 dB target of
  row 2 is correspondingly 3.02 dB smaller than previously recorded wherever B
  is cited. The figure sits 7.98 dB below the spec §5.1 ideal
  quantization-noise ceiling **as that section read before
  [DR-007](../spec/decisions/DR-007-single-bit-ideal-ceiling.md)** (94.2 dB at
  -6 dBFS). DR-007 attributes that gap and corrects the section: 6.02 dB of it
  was the formula's full-scale convention for a single-bit quantizer, 3.20 dB
  is the real single-bit loop against the corrected bound (to 85.02 dB
  brick-wall), and `run.py`'s uncompensated `sinc^3` reference decimator gives
  1.24 dB back on the −6 dBFS stream over the full window (DR-007's 1.15 dB
  and 8.08 dB are the 65,534-sample-window readings).
  [Decomposition](../sim/bmodel/records/20261204T075821Z-ceiling-gap-f8b2fa44.json)

- **Rows 5, 11, 13, 14 (P, #35).** `sim/modulator-pex/report.json` is the
  analog partition's T1 item 7 evidence: `klt pex` (klt 0.10.0, klayout
  0.30.13) of `layout/analog/modulator.gds` (sha256 `050a0599…2ad6`), the
  short full-modulator transient re-run on the extracted netlist (396 devices
  on 105 nets; 1539 star resistors, 808 capacitors; `body_bias.status:
  "biased"`) at the seven DR-002 anchors, 1024 clocks each after 64 discarded,
  beside the same bench on the schematic and on a parasitic-free extraction.
  Post-layout simulated, transistor-level, an anchor subset; it computes no
  SNDR and makes no row 2 claim. Row 13 passes post-layout at every anchor:
  0.4308-0.6179 mW against the 1 mW limit, 4.7-5.8 % above the schematic leg
  at each anchor, of which the device-only leg puts 2.2-5.3 % on the drawn
  devices and junction areas as the extractor writes them and 0.4-2.4 % on
  the wiring. Row 11 fails post-layout at every anchor, as it does on the
  schematic: 2.888-3.214 Vpp (integrator 1) and 1.863-2.054 Vpp (integrator 2)
  against the 1.39 Vpp figure, lower than the schematic leg at every anchor
  for integrator 1 and at six of seven for integrator 2, and mostly in the
  parasitic share. Row 5 passes post-layout: phi1 rises
  1024 times at every anchor on every leg. The schematic leg reproduces
  `sim/modulator-tran/report.json` within 0.2-1.2 % on p_ana at every anchor;
  the swings and the bitstream counts differ by up to 7 % because the loop is
  chaotic and the two decks are not the same run. The envelope's status is
  `fail` because of row 11, so the verdict of record grades T1 item 7 (analog)
  `unmet` with `check_failed`: it leaves `no_evidence` and is not `met`. The
  decimation filter is not in the extracted stream and no digital activity
  vector runs, so row 14's "with the digital block in place" stays open as a declared gap
  (`spec/decisions/DR-017-item7-digital-in-place-declared-gap.md`);
  rows 1, 2, 3, 4 and 12 are not re-run post-layout. See
  `sim/modulator-pex/README.md`.
- **Rows 5, 12 (T, OTA settling bound).** `sim/ota-settling/record-i51-rcm2M-cff100f.json`: ngspice,
  `design/ota/ota_fd`, DR-002 full grid (45 corners), 45 of 45 pass
  `err_phase <= 1e-4`, worst 6.84e-05 at sf/1.620V/125C. The bench uses ideal
  reset switches and ideal Cs/Ci, so it bounds the OTA step only, not the
  integrator cell, the comparator or the clock generator. Its predecessor
  `sim/ota-settling/record.json` failed 45 of 45 for the previous sizing and is
  kept as evidence, not cited as a result.
- **Rows 6-9 (RTL sim).** `verification/decimator/record.json`: cocotb/Icarus,
  8 testcases, 0 failed, at the single corner the RTL simulation has (functional,
  no timing). The row 8 and 9 figures are analytic from the quantized
  coefficients (`verification/decimator/response.py`), 50 Hz grid. Row 9 is
  graded on the two lines DR-006 (`spec/decisions/DR-006-decimation-stopband-reading.md`)
  ratified: at least 90 dB in the alias bands `k·fout ± BW` (worst 93.91 dB at
  300 kHz) and at least 75 dB elsewhere from fout - BW to fs/2 (worst 79.20 dB
  at 284.5 kHz). `response.py` gates and reports both lines, and both pass on
  the cited record.
- **Row 3.** The structure matches model B (`design/modulator/README.md`). The
  only transistor-level run of the assembled netlist is a load and phase check
  at tt/27C/1.80V that writes no record and makes no SNDR claim
  (`sim/modulator-load-check/README.md`).

## Decimator Fmax, area and power (digital partition)

Spec §2 corners (DR-002): 45 points, process {tt, ss, ff, sf, fs} x
temperature {-40, 27, 125 C} x supply {1.62, 1.80, 1.98 V}. The standard-cell
library is `sky130_fd_sc_hd`.

| Quantity | Value | Corner | Evidence | Status |
|---|---|---|---|---|
| Cell area (synthesized) | 49 062.05 um^2, 5 390 instances | corner-independent (cell areas) | `verification/decimator/record.json` | evidenced (synthesis) |
| Placed die / core area | 129 758 um^2 die, 121 877 um^2 core, 43.0 % utilization | corner-independent | `layout/README.md`, `layout/digital/decimator.gds` | evidenced (place-and-route) |
| Fmax at the ten declared `sky130_fd_sc_hd` liberty corners | 28.22 MHz worst, 115.07 MHz best; every declared corner clears the 5.12 MHz clock | ss/-40C/1.60V binds (setup slack 159.883 ns of the 195.3125 ns period) | `layout/digital/sta-decimator.report.json` | evidenced (STA on the routed DEF; propagated clock, no SPEF) |
| Fmax at the other 35 DR-002 corners | none | the sf, fs, 1.98 V, 125 C and 27 C points | none | declared-gap per `spec/decisions/DR-008-digital-timing-corners.md`: the pinned PDK ships no liberty file for these points, so no STA run can close it. Not evidenced, and outside the digital partition's corner set per that record; it reopens only if a PDK pin bump brings new liberty files |
| Fmax at the ten declared corners, parasitic-annotated | 26.39 MHz worst, 106.54 MHz best; every declared corner clears the 5.12 MHz clock | ss/-40C/1.60V binds (setup slack 157.415 ns of the 195.3125 ns period) | `layout/digital/sta-spef-decimator.report.json` | evidenced (SPEF-annotated STA on the routed DEF; propagated clock; the extracted lumped R/C of `layout/digital/decimator.spef`) |
| Power `P_dig` at the ten DR-002 points with a liberty stand-in | 0.4069-0.7092 mW | ff/125C/1.98V, through `ff_100C_1v95` (0.7092 mW under its own stream) | `layout/digital/power/power-decimator.json` | evidenced (simulated: OpenSTA power on the routed DEF with the extracted SPEF, activity 0.3165-0.3177 from the seven long transistor-level streams; DR-016) |
| Power at the other 35 DR-002 corners | none | the sf, fs, 1.98 V, 125 C and 27 C points | none | declared-gap per `spec/decisions/DR-016-decimator-power-corner-set.md`: power reads the same liberty files timing does, and the pinned PDK ships none for these points, so no klt sta run can report it there. Not evidenced; it reopens with the same pin bump as the Fmax gap |

- **Fmax.** `klt sta` (0.8.0, OpenROAD `26Q3-1510-g6cb3f2b704`) on the committed
  routed DEF, one fixed geometry characterized at ten corners in one request
  (`layout/digital/sta_request.json`, `pdk.corners`), clock `clk` at 195.3125 ns
  (fs = 5.12 MHz, spec row 5). Every corner reports
  `timing_status: "constrained"` with non-negative setup and hold slack and zero
  setup/hold violations; worst setup is 159.883 ns at `ss_n40C_1v60` (Fmax 28.22 MHz), worst hold 0.2699 ns at `ff_n40C_1v95`. The Fmax figures are
  OpenSTA's extrapolated `1/(T - WNS)`, not a bisected search. The clock is
  **propagated** (`clock_mode: "propagated"`, `constraints.propagated_clock: true`),
  so the DEF's own clock tree carries insertion delay into both the launch and the
  capture edge: the per-corner `clock_propagation` block reports worst network
  latency from 0.3119 ns at `ff_n40C_1v95` to 0.9653 ns at `ss_n40C_1v60`. On the layout before the #559 re-route, the superseded ideal-clock run of that DEF gave worst setup 157.898 ns
  (Fmax 26.73 MHz) and worst hold 0.2586 ns — propagation costs setup and earns
  hold, and the verdict is unchanged. There is no SPEF: routed-DEF timing with no
  extracted wire parasitics, so the insertion delay above is estimated from the
  DEF's interconnect rather than extracted; the parasitic-annotated report
  below supersedes this report's timing figures, and both are cited.
  Every corner reports
  `constraint_completeness: "incomplete"` — 17 unconstrained endpoints
  (`dout[15:0]`, `dout_valid`), because no block-boundary I/O delay budget is
  declared, so this is register-to-register timing only. DR-008
  (`spec/decisions/DR-008-digital-timing-corners.md`) assigns that budget to the
  assembled top (delivered by #122, now closed), so `incomplete` is the expected value for the standalone
  block rather than a defect; the same record sets the ten declared corners as
  the digital partition's corner set and declares the other 35 DR-002 points a
  gap no further run can close. The router's
  max-transition and max-capacitance violations against the library limits
  do not appear in this no-SPEF report: it counts zero of both at all ten corners since the #559 re-route.
- **Fmax, parasitic-annotated (T1 item 5, #35).**
  `layout/digital/sta-spef-decimator.report.json` is the request above plus the
  extracted SPEF (`layout/digital/decimator.spef`, `klt extract --parasitics`
  over `layout/digital/decimator.gds`): the same DEF, the same ten corners, the
  same propagated clock. Every corner is `constrained` with zero setup and hold
  violations; worst setup is 157.415 ns at `ss_n40C_1v60` (Fmax 26.39 MHz), worst hold 0.28701 ns at `ff_n40C_1v95`, best Fmax 106.54 MHz. Against the
  no-SPEF report the parasitics cost setup 0.688-2.468 ns and 7.0-8.0 % of Fmax
  at every corner and earn hold 0.0159-0.0515 ns; annotation is complete at
  every corner (5307 of 5307 timed nets, no reader warning). Electrical rules against the SPEF are reported, not graded: nine corners read zero of both, and `ss_n40C_1v60` reads 1 net over its max-capacitance limit and 11 max-transition rows on the net it drives (DR-020, proposed). `layout/README.md` has the per-corner table and the
  model's limits.
- **Power `P_dig` (spec row 13, #35; DR-016).**
  `layout/digital/power/power-decimator.json`, simulated, with its basis:
  - *Source and record length.* Each of the seven long transistor-level streams
    of `sim/modulator-tran/samples-long/` (source T, 4096 modulator clocks =
    64 output words, one per DR-002 anchor) is the activity vector.
  - *Activity.* The routed gate netlist runs each stream at zero delay and the
    bench checks all 64 words against the bit-exact model; the toggles of its
    5305 traced bits reduce to one activity and one duty per stream
    (0.3165-0.3177 and 0.4865-0.4896), which `klt sta` applies to every pin
    (`constraints.power_activity`) on the routed DEF with the extracted SPEF.
  - *Result.* `P_dig` is 0.4069-0.7092 mW over the ten declared liberty
    corners, lowest at `ss_n40C_1v60` and highest at `ff_100C_1v95`. Five
    DR-002 points are reported under their own stream and five as a range over
    all seven, which is under 0.2 % wide. The measured activity reads
    46-51 % higher than the engine's built-in default.
  - *Misses.* The other 35 DR-002 points are recorded as misses with their
    reason: no liberty file at or above 1.60 V, the gap DR-008 records for
    timing and DR-016 extends to power.
  - *Limit.* The activity is one global pair, the tool's only input
    (2AMLogic/klayout-tools#9590), so a net is not timed at its own rate. `P_dig` is
    reported separately from `P_ana`
    and never summed into it; no T1 item grades it and row 13's limit is
    `P_ana`'s.
- **Area.** Synthesized cell area is the Yosys figure at `tt_025C_1v80`; cell
  area does not depend on the corner. The placed figures are from the routed
  flow of `layout/digital/`, not a signoff extraction.
