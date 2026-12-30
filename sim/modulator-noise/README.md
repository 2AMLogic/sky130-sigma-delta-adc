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

Both stages are referred to **one** point, the converter input the STF is
measured to. A raw Ci increment's output transfer is k₂/D (stage 1) and
(z−p)/D (stage 2); dividing each by the STF k₁k₂/D gives the input-equivalent
gain 1/k₁ and (z−p)/(k₁k₂). The runner applies the common 1/k₁ once
(`referral_v`), so the loop weight on top of it is **1** for stage 1 (its
increment is already input-equivalent and does not pass the STF a second time)
and |(z−p)/k₂|² for stage 2, a first-order high pass 84 dB down at f₀.
`test_each_path_is_tested_against_the_recurrence_with_a_unit_increment` checks
both against the recurrence.

The 1/f spectrum is read at ten spot frequencies across the band, integrated
log-log against the loop weight and scaled to the measured band integral; the
unscaled residual is reported (`flicker_shape_closure_rel`, gated at 10 %).
The decimator's response is applied frequency by frequency
(`verification/decimator/model.py:chain_mag` with the RTL's quantized
coefficients, −0.0199 to +0.0202 dB over 0..BW), not taken as unity.

**Folding.** The static read gives the TOTAL power above fs/2, not where it
sits, and a source at 5.121 MHz lands at 1 kHz while one at 5.150 MHz lands at
30 kHz, outside the band. The point estimate spreads the power uniformly over
the images (exact for a flat density). The folded term is **bracketed**:
0 ≤ folded ≤ fs/(fs/2 − BW) = 2.016 × the estimate, the upper factor holding
only if the density does not rise above fs/2 (an assumption this bench cannot
check). A corner's verdict is `pass` only if the upper bound meets the line,
`fail` only if the lower bound (baseband alone) misses it, else `unresolved`.
The measurement that settles it is the density integrated over each image band
[k·fs − 20 kHz, k·fs + 20 kHz], which the `.noise` decks do not report.

**Shared bias.** The only node both OTAs share is `ibias`, so the only
sources with a path through both stages are the two `XMB1` diodes. Their power
is measured at each stage's probe; the path signs are not, so the coherent sum
is bounded by the worst case (equal signs at the output) and the excess over
the incoherent sum, 2·√(P₁P₂), is reported as `shared_bias_cross_term_bound`.
Each Pᵢ is bounded from above — the XMB1 power the stage's contributor list
shows **plus all the band power the list omits** (the committed lists hold
160 leaves and omit about 1.75e-14 V² of folded thermal power, and name no
XMB1 diode in either thermal list at 45 of 45 corners) — and the whole band
power stands in for it where no list was kept (baseband thermal). The bound is
added to each grade's upper bound, not to its estimate.

**Aperture.** The loaded φ2 pulse is measured per corner at half supply and at
1.3 V (about vcm + Vth of the lvt NMOS φ2 switches, where the integrate branch
starts to conduct). The static `.noise` integral is the steady-state
small-signal variance; a loop with time constant τ reaches 1 − e^(−2T/τ) of it
T seconds after it closes. τ is derived per stage from the stage's own thermal
spectrum (flat density² over four times the power above fs/2 = 1/(4·ENBW)).
That fixes only a **mean** time constant: a mixture with the same density and
power can hide a slow pole (97 % of the power at 4 ns and 3 % at 150 ns infers
8.4 ns, and at a 96 ns aperture leaves 0.83 %, not the single pole's ~1e-5).
The over-count is therefore bounded over *any mixture of single-pole
responses* with that mean, e⁻¹·τ̄/(2T), at the shorter conduction-level width
(`loop_model.aperture_over_count_mixture_bound`). It is a model bound inside
that class, not a measurement of the OTA's loaded response; the tail of the
loaded response (a transistor-level step or transient-noise run of the loaded
phase) is what would settle it.

## Running

`run_noise.py --regrade <record> --record-name <new>.json` re-propagates a
committed record's own measurements (band integrals, spot densities,
contributor lists, loaded pulse widths) through the current loop model with no
simulation; `record-i143.json` was produced that way from the first run after
review (`regraded_from` in the record names the prior file's hash).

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

## The 10 µA bias (issue #539)

`--ibias-total-ua 10` selects the `*_ib10u` decks and requests (DR-005
corrigendum 02). `--variant q1|q2|clk` runs one variant and keeps it in
`.partials/`; a re-run passes `--resume` for shards the fleet refused.
Every variant must supply the requested corners and match its deck hash and
the common included-netlist and PDK identities. The same checks apply to
cached variants. `--probe --record` writes a nominal-only record.
`record-i539-ib10u.json` is the 45-corner grid (batch fleet, simulated): 1/f
fails at 45/45, thermal + shot is unresolved at 45/45. It was written with
`--ibias-total-ua 10 --from-partials --record`, which simulates nothing and
reads all three variants from `.partials/` under the same identity checks.
`record-i539-ib10u-tt.json` is the earlier local tt/1.800 V/27 C run.

## Record

- [`record-i143.json`](record-i143.json) — the committed OTA (`7f4724e9…`),
  2026-12-10, batch fleet (q1 `klt-sim-90b943b9b6bb` / `klt-sim-7d5b789b21c7`
  / `klt-sim-db6bfe7d10aa`, q2 `klt-sim-697befd99b56` / `klt-sim-97ab9a675f77`
  / `klt-sim-00e34678a4aa`, clk `klt-sim-d9c50d338aa9` / `klt-sim-ec5d760b6fac`
  / `klt-sim-a679eb3ace51`), client and runner klt 0.10.0, ngspice 47, PDK
  `open_pdks f6eeac7`. The first propagation was corrected after review
  (one input reference for both stages, the decimator's response, the fold
  bracket, the bounds below) and the committed numbers re-derived from the
  same measurements; no simulation was re-run (`regraded_from`). **The
  committed converter misses the DR-009 flicker line at 45 of 45 corners; its
  thermal + shot verdict is unresolved at 45 of 45.** `--record` exits 1 on
  that verdict; it is not a failed run.
  - **Amplifier 1/f, both OTAs, converter input, [1.2207 Hz, 20 kHz]:**
    7.68e-9 V² (`sf`/1.620 V/−40 °C) to 1.69e-8 V² (`fs`/1.620 V/125 °C)
    against 1.43e-10 V², i.e. **−17.3 to −20.7 dB**. The lower bound
    (baseband alone) is already 7.6e-9 V² and the upper bound (fold at its
    bound, cross term) 1.7e-8 V², so the fail does not depend on where the
    folded power falls. At the anchor 1.136e-8 V², −19.0 dB. The first
    integrator carries 99.98 % of it; the second, through |(z−p)/k₂|²,
    0.023–0.025 %.
  - **Amplifier thermal + shot, φ2 switches once: unresolved at every corner.**
    Point estimate (fold spread uniformly over the images): 2.68e-10 V²
    (`ss`/1.620 V/−40 °C) to 7.84e-10 V² (`ss`/1.980 V/125 °C) against
    4.5e-10 V², +2.2 to −2.4 dB, over the line at 26 corners (every 125 °C
    corner, and at 27 °C every one but the four 1.620 V `ff`/`sf`/`ss`/`tt`
    corners). The folded term is 88–94 % of it, and its placement above fs/2
    is not measured: the bracket is [1.9e-11, 7.7e-11] V² (baseband alone) to
    [5.1e-10, 1.5e-9] V² (fold at 2.016×, plus the cross term), about 1.9×
    the estimate at the least, so no corner's bracket sits on one side of the
    line. At the anchor 5.003e-10 V², −0.46 dB (bracket 3.6e-11 to
    9.7e-10 V²). The first stage carries 99.92–99.93 %; its φ2 switches carry a
    share of its folded part, counted here once and not on the kT/C line.
    **The measurement that resolves it** is the thermal density integrated over
    each image band [k·fs − 20 kHz, k·fs + 20 kHz]: it turns the factor
    between 0 and 2.016 into a number.
  - **Folding alone is most of the 1/f line.** The source power above fs/2,
    which no baseband cancellation removes, contributes 7.0e-11 to
    1.31e-10 V² in band (estimate): 49–92 % of the 1.43e-10 V² line before any
    residual baseband flicker. A flicker-cancelling OTA needs less noise above
    fs/2 as well.
  - **Shared bias.** The two `XMB1` diodes are the only sources with a path
    through both stages. Their coherent excess is bounded from above with the
    power each contributor list omits included (neither thermal list names an
    XMB1 diode at any corner, and each omits about 1.75e-14 V² of folded power
    at the anchor): at most 4.5e-12 V² over the grid, 0.66 % of the thermal
    estimate at the worst corner. It is in the upper bound, not the estimate.
  - **Aperture.** The loaded φ2 pulse is 95.5–96.9 ns wide at the conduction
    level (97.66 ns nominal). With the per-corner mean closed-loop time
    constant (6.3–13.0 ns) the static integral over-counts the sampled
    variance by at most **2.5 % (0.11 dB)** over any mixture of single-pole
    responses with that mean: a model bound, not a measurement of the OTA's
    loaded response (see "Aperture" above). It lowers only the thermal lower
    bound; the verdict does not depend on it.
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
- **The decimator's stopband** is assumed to reject everything outside
  0..fout/2; its passband response is applied (not assumed unity).
- **Where the noise above fs/2 sits** is not read: the folded term is
  bracketed, and the thermal verdict is unresolved until the image-band
  densities are.
- **Small-signal about one operating point**: slew-limited phases and
  signal-dependent transconductance are not in the static φ2 read.
- **Nominal grid, no mismatch**: a tail or bias device's noise stays
  common-mode inside an OTA; mismatch would let part of it reach the
  differential output.
- Reference and bias noise at the boundary (DR-005: ideal and noiseless),
  clock jitter, and layout parasitics are not in these numbers.

## First-stage chopper experiment (#533)

The candidate top level is `design/modulator/modulator_chop.spice`. It
selects the chopper at `xi1` and uses the production integrator at `xi2`.
The following commands take one nominal point with the pinned PDK. The
clocked probe uses NumPy and ngspice. Output files are append-only.

    python3 -I sim/modulator-noise/run_chop_probe.py signal --output signal.json
    python3 -I sim/modulator-noise/run_chop_probe.py offset --group pair --output pair-dc.json
    python3 -I sim/modulator-noise/run_chop_probe.py band-edge --group pair --output pair-20k.json
    python3 -I sim/modulator-noise/run_held_noise.py --probe --state straight --output held-straight.json
    python3 -I sim/modulator-noise/run_held_noise.py --probe --state crossed --output held-crossed.json

Repeat the two group experiments for `sinks` and `sources`. A matched pair
of gate sources perturbs XM1/XM2, XMN1/XMN2 or XMP1/XMP2 by a differential
±0.5 mV. Both signs start from the same divider polarity. The test repeats
with the same switch geometries held straight. The DC stimulus starts after
eight clocks. The band-edge stimulus is a 20 kHz sine. Sixteen more clocks
elapse before reduction. The DC window contains 32 cycles and the coherent
sine window contains 256. The original sink DC probe used a 0.5 ns maximum
step (`--max-step-ns 0.5`), the pair and source probes 0.25 ns.

The real clkgen, comparator, both integrators and actual phase loads operate
in every trace. Both references and the signal are set to VCM for the
offset experiments, so a different comparator decision cannot inject a
different DAC step into the ± subtraction. For each falling φ2 crossing of
1.3 V, the reducer interpolates the differential output and differential
voltage across Ci. It verifies alternate switch orientations, subtracts the
two signed runs and divides by two. The DC, Nyquist and coherent 20 kHz
components of the resulting increments and held output are reported in
volts. The full-reference signal experiment uses the original 15 kHz
transient deck and integrates VDDA plus reference power over complete
clock periods. It also fits the input coefficient, DAC coefficient and
state retention using the measured φ1e sampling times.

The held-state runs use the original `q1` or `q2` request and its numerical
closure checks. A 1 TH inductor presets the slave storage bit at DC,
following the existing Ci operating-point fixture. The output reports
mechanism power in V² across the selected stage's Ci and its ratio to the
same stage and corner of the #539 record. Omit `--probe` for the 45-corner
fleet request, add `--hosts N` to shard it, and use `--stage 2` to select
the second output. Store separate records for both orientations. The
clocked transfer, aliasing near half-integer clock harmonics and shared
bias correlation still have to be applied for a converter-input grade.
[Decision and simulated results](../../spec/decisions/DR-022-first-integrator-chopper.md)

For the first folding image, `first-image --group pair` drives a 2.56 MHz
gate tone. Two input phases a quarter period apart each run at both signs.
Their signed mean increments give the two quadratures of the transfer to
DC. The norm is reported in volts across Ci per volt of differential gate
drive. The same experiment accepts `sinks` and `sources`. These runs use
the nulled references and 32-clock averaging window of the offset probe.

For a narrow spectrum, pass `--image 1` to `run_held_noise.py`. This uses
81 linear frequency points across 2.54–2.58 MHz. Each mechanism is
integrated separately from the lower edge to 1.2207 Hz below the centre
and from 1.2207 Hz above the centre to the upper edge. The record retains
both sidebands, the total, and power in the listed contributors. Integer
`N` selects the same two sidebands about `N × fs/2`. A `reference` state
selects the original assembled circuit for a matched comparison. The
source power across Ci and the transfer from a gate disturbance to DC
have different references. Combining them for a noise grade also requires
the noise generators' transfers and the other images.

Use `run_held_noise.py --clock` with the same probe or fleet selection to
exercise the assembled noise fixture with its real clock. It records the
loaded φ2 thresholds and widths, both enable voltages' minimum separation
during conduction, the intervening polarity edges and the two-clock
VDDA-only power measurement.

To check startup sensitivity, run the paired DC experiment with both divider
starts. A fixture switch presets the slave storage node at power-up and
opens before the first clock. The reducer verifies that the actual first
apertures have opposite polarities. It reports the half-sum and
half-difference of the two signed means for both the stage output and its
per-cycle increment across Ci.

    python3 -I sim/modulator-noise/run_chop_probe.py offset-startup --group pair --max-step-ns 0.5 --output pair-startup.json

### Converter-input model using every image of the held spectra

Run the native noise request for both stage outputs in each orientation.
The Python environment for this reduction needs NumPy and the pinned
`klayout_tools` package. From the repository root, for the nominal point:

    for state in reference straight crossed; do
        for stage in 1 2; do
            python3 -I sim/modulator-noise/run_sampled_images.py --probe \
                --state "$state" --stage "$stage" --output "q$stage-$state.json" || exit 1
        done
    done
    python3 -I sim/modulator-noise/run_sampled_images.py \
        --combine q1-reference.json q2-reference.json q1-straight.json q2-straight.json \
                  q1-crossed.json q2-crossed.json --output ideal-images.json

For the 45 DR-002 corners, omit `--probe` from the six simulation commands
on the batch fleet, then pass all six grid records to `--combine`.
The reducer checks that their corner sets and model netlists match.

Each simulation produces a 221-point noise spectrum from 1 Hz to 100 GHz.
The reducer checks the squared device noise densities against the total at
every frequency. Each record retains the spectrum hash and integrated
contributions by source group.
For an in-band frequency `f`, it interpolates power density linearly in
log frequency. Stationary sources contribute at `f` and at `n·fs ± f` for
positive integers `n`. Ideally alternating sources contribute at
`(n + ½)·fs ± f` for nonnegative integers `n`. It integrates these
one-sided spectra with the DR-009 loop and digital passband weights over
257 log-spaced points between 1.2207 Hz and 20 kHz. Output is mean-square
voltage in V² referred to the converter input. Records include the circuit,
PDK, executed request, spectrum and input file hashes.

The model assumes perfect alternation for the first-stage input, sink,
source and cascode devices. It assigns equal stationary and shifted power
to the matched half-duty commutator banks. It treats the other paths as
stationary, averages the two held orientations and adds the stages. The
record gives the independent-source sum, the maximum cross term for the
shared XMB1 bias devices and a covariance interval allowing full
correlation between the stage contributions. The matched reference uses
the same frequency interpolation, drawn coefficients and leak pole. The
loaded clock probe measures the actual aperture duration. Its variation
in gain within that aperture, charge transferred at edges and noise
correlation across successive switching events still need clocked
measurement. The conditional model cannot qualify the converter alone.

The `impulse` probe applies one held differential gate sample after 24
startup clocks. Its two 1 ns ramps are one clock period apart. Both signed
runs are repeated for the opposite divider start and for a straight,
fixed-polarity control. The output keeps 32 sampled increments across Ci
per volt of gate drive. Averaging the two active impulse responses gives
the baseband response of this period-two linearization to held input
samples. The reducer compares it with the control at 257 frequencies
across the grading band using both 16 and 32 response taps. The window
comparison indicates sensitivity to tail truncation. A continuous gate
tone at 20 kHz is a separate check on the held-input approximation.

    python3 -I sim/modulator-noise/run_chop_probe.py impulse --group pair --max-step-ns 0.5 --output impulse-pair.json

For a longer `band-edge` pair, `--polarity clocked` and `--polarity fixed`
let the two signed comparisons finish and be retained independently. Each
uses both signs and the same aperture checks. Compare their 20 kHz
increment amplitudes only for the same gate stimulus, time step and
operating point. A record for one polarity alone carries no suppression
ratio.
