# sim/modulator-noise — DR-009 component grades on the assembled modulator

**Simulated, transistor-level sources, linear clocked propagation** (issue
#143, step 3 of 3 of #138). This bench takes the two amplifier lines
[DR-009](../../spec/decisions/DR-009-flicker-allocation.md) adds to §5.3 and
grades them on the assembled converter at every DR-002 corner:

| line (DR-009, target column) | value | compared with |
|---|---|---|
| amplifier 1/f, both OTAs combined, over [1.2207 Hz, 20 kHz] | 1.43e-10 V² | flicker of both stages, referred to the converter input |
| amplifier thermal + shot, both OTAs **and their φ2 switches counted once** | 4.5e-10 V² | thermal + shot of both stages, same referral |

The sampling-switch kT/C line is `sim/integrator-noise`'s (`ktc`) and is not
re-graded here. Nothing in this bench relaxes a line or changes the 80 dB
target.

## What is simulated and what is modelled

- **Sources and bias: transistor level.** `.noise` on
  `design/modulator/modulator.spice` with `design/ota/ota_fd.spice` and
  `design/modulator/comparator/comparator.spice`, with the one `ibias` the
  block is given (5 µA). **The assembled bias is 2.5 µA per OTA**: both OTAs'
  `XMB1` diodes sit on that one node, half of what every standalone OTA bench
  feeds one. The anchor probe reads `i(xmb1)` = 2.500 µA in each OTA.
- **Read where it accumulates.** Each stage's noise is read as the
  differential voltage across its two `Ci` (`v(nqci1)`, `v(nqci2)`), the
  per-cycle increment the next φ1 reset leaves behind — the same
  [accumulating read](../integrator-noise/README.md#the-accumulating-referral-issue-140)
  as `sim/integrator-noise`'s `ampq`, referred to that stage's input by
  1/k (k = drawn Cs/Ci), exactly as the signal is.
- **Mechanisms: measured, per corner.** klt's native `noise.mechanism` form
  (klayout-tools#5553, first used here) sums ngspice's per-generator spectra
  into flicker (`1overf`) and thermal + shot (everything else). Each corner's
  completeness evidence — the leaf power sum against `onoise_spectrum` and any
  unclassified generator — is gated at klt's own 1e-3.
- **The clocked path: a linear sampled-data model.** The increments are
  propagated through the loop `sim/bmodel/model.py` writes and the decimator's
  passband (`loop_model.py`). **No transistor-level transient-noise run was
  made**: resolving 1.2 Hz flicker needs seconds of transient at noise time
  steps. The record says so in `leaves_out`.

## Three variants, one grid

| variant | analysis | output | what it gives |
|---|---|---|---|
| `q1` | `.noise`, static φ2 | `v(nqci1)` | integrator 1's increments, both mechanisms, four bands |
| `q2` | `.noise`, static φ2 | `v(nqci2)` | the same for integrator 2 |
| `clk` | transient, real clock | φ2 crossings, `i(vdda)` | the loaded φ2 pulse width (the noise aperture) and the power drawn from the vdda rail |

A small-signal `.noise` run needs a static clock state, so `q1`/`q2` hold
`clk` low, which makes the real clkgen hold φ1 low and φ2 high with its delay
lines at their DC operating points. The deck feeds `Ibias vdda ibias 5u`
straight into the modulator instance. Bench-only DC stabilisation is the
1e12 H inductor of `sim/integrator-noise`, on each of the four summing nodes.

**The DC solve starts from a nodeset.** Left to find the operating point alone,
the assembled cell lands in a second, railed common-mode solution of the CMFB
loop at some corners (`tt`/1.800 V/125 °C read 7× too little noise there) and
finds none at four others. The decks therefore carry `.nodeset` lines: the
anchor's integrate-phase values for every OTA node, VCM on the integrating
nodes, and the latch and comparator in their held state. A nodeset is a first
guess and nothing else. `gmin` stays at its default: at 1e-9 (the
`sim/modulator-tran` deck's value) it shunts the capacitive feedback below
about 100 Hz and manufactures a 1/f² artifact 64× the signal at the grading
edge. Three reference-validity limits (`nz_grade`, the 20 kHz flicker and
thermal densities) refuse a corner whose operating point is not the
integrate phase's own.

`clk` runs the same circuit under its 5.12 MHz clock;
`Vclk0` is a unit step train that `Eclk` scales by the corner's own `vdda`, so
the clock swings rail to rail on every corner without a
`corners.supply_waveforms` entry.

## How the grade is formed, per corner

**Bands.** Every mechanism is integrated in four bands: the grading band
[f₀, 20 kHz] with f₀ = fout/2¹⁶ = 1.2207 Hz, the baseband [1 Hz, 20 kHz],
sub-Nyquist [20 kHz, fs/2] and folded [fs/2, 100 GHz].

**Correlation between successive increments.** A slowly varying source
sampled at fs is not an i.i.d. per-cycle sequence: below fs/2 it keeps its own
spectrum and passes to the band undivided, so 1/f noise is *not* band
integral / OSR. Only source power **above fs/2** folds, landing white at
1/OSR. The power between 20 kHz and fs/2 stays at its own frequency, outside
the band (the record also carries the archive's link — baseband plus
everything above 20 kHz / OSR — as `archive_link_stage1`, for comparison with
`record-i456.json` only).

**The loop.** With D(z) = (z−p)(z−p+k₂) + k₁k₂ and the leak pole
p = A/(A+1) taken per corner from the committed OTA DC-gain record:

- a first-stage increment is converter-input-referred through the STF
  k₁k₂/D(z): 1.000 at DC (0.994 with the leak), a 0.016 dB peak at 20 kHz;
- a second-stage one through (z−p)/(k₁k₂): a first-order high pass, 84 dB down
  at f₀ and −20.2 dB at 20 kHz.

The 1/f spectrum is read at ten spot frequencies across the band, integrated
log-log against the loop weight and scaled to the measured band integral; the
unscaled residual is reported (`flicker_shape_closure_rel`, gated at 10 %).
The decimator enters at unity passband weight (row 8 bounds its ripple to
0.1 dB), which can only over-state the result.

**Shared bias.** The only node both OTAs share is `ibias`, so the only
sources with a path through both stages are the two `XMB1` diodes. Their power
is measured at each stage's probe; the path signs are not, so the coherent sum
is bounded by the worst case (equal signs at the output) and the excess over
the incoherent sum is reported as `shared_bias_cross_term_bound` and **not**
added to the grade.

**Aperture.** The loaded φ2 pulse is measured per corner at half supply and at
1.3 V (about vcm + Vth of the lvt NMOS φ2 switches, where the integrate branch
starts to conduct). The static `.noise` integral is the steady-state
small-signal variance; a loop with time constant τ reaches 1 − e^(−2T/τ) of it
T seconds after it closes. τ is derived per stage from the stage's own thermal
spectrum (flat density² over four times the power above fs/2 = 1/(4·ENBW), the
τ of a single-pole response), and the bound is taken with 3τ and the shorter,
conduction-level width.

## Running

    python3 -I sim/modulator-noise/make_request.py          # regenerate decks + requests
    python3 -I sim/modulator-noise/run_noise.py --probe     # 1 corner of each variant, local, no record
    python3 -I sim/modulator-noise/run_noise.py --record --record-name record-<label>.json --hosts 3

The runner refuses a PDK whose `SOURCES` stamp differs from `sim/pdk.json`
(exit 2), refuses to overwrite a record (append-only) and never falls back to
a local grid. Each variant is one `klt sim` request over the 45-point DR-002
grid, submitted with `--wait-for-capacity 600`; the job ids are in the
record's `remote` block (`job_ids`, `fleet`). `--hosts 3` keeps each job at 15 units,
inside the fleet's whole-job ceiling. Before anything is written the runner
refuses a corner whose klt decomposition is incomplete, a missing
measurement, or a spot spectrum that does not reproduce its band integral.

Unit tests (no EDA tools):

    python3 -I -m unittest discover -s sim/modulator-noise -p 'test_*.py'

## Record

- [`record-i143.json`](record-i143.json) — the committed OTA (`7f4724e9…`),
  2026-12-10, batch fleet (q1 `klt-sim-90b943b9b6bb` / `klt-sim-7d5b789b21c7`
  / `klt-sim-db6bfe7d10aa`, q2 `klt-sim-697befd99b56` / `klt-sim-97ab9a675f77`
  / `klt-sim-00e34678a4aa`, clk `klt-sim-d9c50d338aa9` / `klt-sim-ec5d760b6fac`
  / `klt-sim-a679eb3ace51`), client and runner klt 0.10.0, ngspice 47, PDK
  `open_pdks f6eeac7`. **Both DR-009 amplifier lines are missed by the
  committed converter: flicker at 45 of 45 corners, thermal + shot at 26 of
  45.** `--record` exits 1 on that verdict; it is not a failed run.
  - **Amplifier 1/f, both OTAs, converter input, [1.2207 Hz, 20 kHz]:**
    7.64e-9 V² (`sf`/1.620 V/−40 °C) to 1.68e-8 V² (`fs`/1.620 V/125 °C)
    against 1.43e-10 V², i.e. **−17.3 to −20.7 dB**, no corner within 17 dB
    of the line. At the anchor 1.131e-8 V², −19.0 dB. The first integrator
    carries 99.90 % of it; the second, differentiated once by the loop,
    0.092–0.099 %.
  - **Amplifier thermal + shot, φ2 switches once:** 2.68e-10 V²
    (`ss`/1.620 V/−40 °C) to 7.82e-10 V² (`ss`/1.980 V/125 °C) against
    4.5e-10 V², i.e. **+2.2 to −2.4 dB: 19 of 45 corners pass**. Every −40 °C
    corner passes and every 125 °C corner misses; at 27 °C every 1.800 V and
    1.980 V corner misses, plus `fs`/1.620 V. At the anchor 4.996e-10 V²,
    −0.45 dB. The first stage carries 99.7 %; its φ2 switches carry 2.3–13.3 %
    of the first stage's folded part (3.8 % summed over the grid), counted
    here once and not on the kT/C line.
  - **Folding alone is most of the 1/f line.** The source power above fs/2,
    which no baseband cancellation removes, contributes 6.97e-11 to
    1.31e-10 V² in band: 49–92 % of the 1.43e-10 V² line before any residual
    baseband flicker. A flicker-cancelling OTA needs less noise above fs/2 as
    well.
  - **Shared bias.** The two `XMB1` diodes are the only sources with a path
    through both stages. Their worst-case coherent excess is bounded by
    3.1e-21 V² over the grid, 1e-12 of the grade: their noise stays
    common-mode inside each OTA on the nominal grid.
  - **Aperture.** The loaded φ2 pulse is 95.5–96.9 ns wide at the conduction
    level (97.66 ns nominal). With the per-corner closed-loop time constant
    (6.3–13.0 ns over both stages) taken three times over, the static integral over-counts the
    sampled variance by at most 0.73 % (0.03 dB), which cannot move a verdict.
  - **Analog power.** `p_ana_W` in the record is the mean power drawn from the
    `vdda` rail over two clock periods: 0.388 mW (`fs`/1.620 V/−40 °C) to
    0.657 mW (`fs`/1.980 V/125 °C). It excludes the reference current that
    spec row 13's `P_ana` includes and is not graded here.

## Limits

`leaves_out` in the record, and worth repeating:

- **The clocked path is the linear loop with drawn coefficients**, not
  extracted from the transistor-level converter: no transistor-level
  transient-noise or perturbation run confirms the STF or the second-stage
  shaping at the assembled bias.
- **The decimator's response is not re-derived**: unity passband weight, and
  its stopband assumed to reject everything outside 0..fout/2.
- **Small-signal about one operating point**: slew-limited phases and
  signal-dependent transconductance are not in the static φ2 read.
- **Nominal grid, no mismatch**: a tail or bias device's noise stays
  common-mode inside an OTA; mismatch would let part of it reach the
  differential output.
- Reference and bias noise at the boundary (DR-005: ideal and noiseless),
  clock jitter, and layout parasitics are not in these numbers.
