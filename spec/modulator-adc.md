# Target specification — sky130 delta-sigma ADC

- **Status**: ratified on merge of the pull request that carries it (issue
  #2). Later changes go through a new decision record under
  [`decisions/`](decisions/), never an in-place edit of a row.
- **Date**: 2026-10-17
- **Design under spec**: second-order, single-bit, switched-capacitor
  delta-sigma modulator plus a decimation filter, on SkyWater sky130
  1.8 V core devices (`sky130_fd_pr__*_01v8`).

## How to read this document

- **Target / fallback / stretch** follow `CLAUDE.md`: 80 dB in 20 kHz is the
  target, 70 dB the fallback, 90 dB the stretch. The columns are not
  independent knobs; see [§4 Consistency of the columns](#4-consistency-of-the-columns).
- **Evidence** names what will back each row, using the split in
  [DR-001](decisions/DR-001-evidence-split.md): **B** behavioural modulator
  model, **T** transistor-level ngspice, **P** post-layout simulation with the
  digital block in place, **D** DRC, **L** LVS.
- **Wording.** Every result in this repo is "simulated" or "post-layout
  simulated". Nothing is called measured until silicon exists
  (`measurements/` is empty until then).
- **SNDR convention.** Every SNDR number carries four things: the evidence
  source (B / T / P), the output-record length in samples, the analysis
  window, and the bin bandwidth (see [§1.2](#12-sndr-definition)). A number
  without them is not evidence.
- Arithmetic for every derived figure is in [§5](#5-derivations); where a
  number is a budget, the budget is shown.

## 1. Parameters

### 1.1 Table

| # | Parameter | Target | Fallback | Stretch | Evidence |
|---|---|---|---|---|---|
| 1 | Signal bandwidth, `BW` | 20 kHz | 10 kHz | 50 kHz | B, T, P |
| 2 | Peak SNDR over `BW` (simulated) | ≥ 80 dB | ≥ 70 dB | ≥ 90 dB | B (long record), T (non-idealities, cross-checked), P |
| 3 | Modulator | 2nd-order, single-bit, switched-capacitor | same | higher order or multi-bit (does not drive the architecture; see §4) | B, T |
| 4 | Oversampling ratio, `OSR = fs / (2·BW)` | 128 | 256 | 64 (at the 50 kHz bandwidth) | B, T |
| 5 | Modulator clock, `fs` | 5.12 MHz | 5.12 MHz (`BW` = 10 kHz, `OSR` = 256) | 6.4 MHz (`BW` = 50 kHz, `OSR` = 64) | B, T, P |
| 6 | Output word rate, `fout = 4·BW` | 80 kSps (decimate by 64) | 40 kSps (decimate by 128) | 200 kSps (decimate by 32) | B, RTL sim |
| 7 | Output word | 16-bit, two's complement | 16-bit | 16-bit (see §4) | RTL sim |
| 8 | Decimation passband | 0 – `BW`, ripple ≤ 0.1 dB | same | same | RTL sim |
| 9 | Decimation stopband | ≥ 90 dB in the alias bands `k·fout ± BW`, k = 1 … `fs/(2·fout)` (last clipped at `fs/2`), and ≥ 75 dB elsewhere from `fout − BW` to `fs/2` | ≥ 80 dB in the alias bands (75 dB elsewhere) | ≥ 100 dB in the alias bands (75 dB elsewhere) | RTL sim, B |
| 10 | Decimation filter order | CIC order ≥ 3 (= modulator order + 1), then FIR to `fout` | same | CIC order ≥ 4 if the modulator order rises | RTL sim |
| 11 | Input | fully differential, peak differential input ≤ 0.5 · `VREF` | same | same | B, T, P |
| 12 | Supply | `VDD` = 1.8 V ± 10 % (1.62 – 1.98 V), 1.8 V core devices only | same | same | T, P |
| 13 | Analog power, `P_ana` | ≤ 1 mW | ≤ 2 mW | ≤ 0.5 mW | T, P |
| 14 | Signoff | DRC + LVS clean, post-layout re-verified with the digital block in place | same | same | D, L, P |

Fallback and stretch columns of rows 1, 4, 5, 6 and 9 are one operating
point each (a bandwidth with its own OSR), not a free mix.

### 1.2 SNDR definition

SNDR is signal power over the sum of all other power in `[0, BW]`, from the
decimated output record, with a single-tone input at the stated amplitude.

- **Evidence source** — stated as B, T or P. B and T numbers are never
  quoted without the cross-check status of [DR-001](decisions/DR-001-evidence-split.md).
- **Record length** — a power-of-two number of *output* samples (target at
  least 2^16 = 65 536 for B; the T record length is whatever the cost
  allows and is stated per run, with its shorter-record limits).
- **Window** — Blackman-Harris 4-term (or the named alternative) with
  coherent sampling of the input tone to an integer number of cycles in the
  record, stated per run.
- **Bin bandwidth** — `fout / N` for `N` output samples, stated per run, with
  the tone-bin and leakage-bin exclusion used. The unweighted reference
  estimator excludes DC bins 0–4 and the tone bin ±4 from its noise sum.
  Report the first retained noise-bin frequency with the result.
- **Input amplitude** — stated per run in dBFS; "peak SNDR" is the maximum
  over an amplitude sweep, reported with the amplitude at which it occurs.

"Peak SNDR (simulated) ≥ 80 dB" means row 2 is met by the B model, the
T-extracted non-idealities in the B model *and* the cross-check of DR-001 at
every corner in DR-002. It does not mean a T transient of the full record.

### 1.3 Row rationale

1. **Signal bandwidth.** The `CLAUDE.md` target is 20 kHz; 10 kHz is the
   fallback because it halves the in-band noise bandwidth and doubles `OSR`
   at an unchanged clock (§5.2), the cheapest way to buy back margin. 50 kHz
   is the stretch.
2. **Peak SNDR.** The target is 80 dB over 0–20 kHz. At the row-11 limit
   (0.5 · `VREF` peak, 0.6 V peak or 0.424 V RMS differential for a sine
   at the planning `VREF` of 1.2 V),
   §5.1 gives a linear SQNR estimate of 88.20 dB. At 2000.73 Hz the ideal
   behavioural model B gives 86.352 dB through the reference `sinc^3` filter
   and **84.672 dB through the row-10 RTL model**, or **4.67 dB of simulated
   headroom** through the specified filter. §5.1 gives the FFT conditions.
   For comparison, TI specifies −93 dB typical THD+N for the PCM1808 at
   −0.5 dBFS and 48 kSps with a 400 Hz–20 kHz measurement filter. Our
   80 dB figure is a design target for one 1.8 V channel with a ≤1 mW
   analog budget (row 13). [TI PCM1808, §6.5](https://www.ti.com/lit/ds/symlink/pcm1808.pdf) ·
   [DR-007](decisions/DR-007-single-bit-ideal-ceiling.md)
3. **Modulator.** Second-order single-bit is the architecture that must
   close first (`CLAUDE.md`). A higher order or multi-bit modulator does
   not drive any other row until it does.
4. **OSR.** From the README draft: 128 / 256 / 64. Defined as
   `fs / (2·BW)`.
5. **Clock.** `fs = 2·BW·OSR`: 5.12 MHz, 5.12 MHz, 6.4 MHz. The target and
   fallback share a clock on purpose: the fallback is a digital-filter
   change (a longer decimation chain), not an analog change. Whether the
   adopted comparator's decision time fits the half-period (97.7 ns at
   5.12 MHz, 78.1 ns at 6.4 MHz) is a check owed by
   [DR-003](decisions/DR-003-sibling-reuse.md), not a claim made here.
6. **Output rate.** Decided here as `4·BW`. A rate of `2·BW` leaves no
   transition band between the signal edge and the first alias, which would
   force a brick-wall filter. At `4·BW` the transition band is `BW` to
   `3·BW`, and aliases into the signal band come only from above
   `fout − BW = 3·BW`. The target interface delivers 80 kSps (64 modulator
   clocks per signed 16-bit word). A 48 kSps host needs rate conversion.
7. **Output word.** Answered in §5.5: 13 bits would just carry the 80 dB
   target (ENOB 13.0), so 16 bits is **headroom**, kept so the output
   rounding noise is not the dominant term; it is a convention, not a
   requirement of the 80 dB target.
8–10. **Decimation filter.** The passband ripple budget is 0.1 dB (1.2 % of
   amplitude, far below the SNDR budget; it is a gain error, not a noise
   term). The stopband is set so alias leakage from the shaped
   quantization noise lands well below the thermal floor of §5.3: 90 dB
   against the 80 dB target. The 90 dB is graded in the alias bands, the only
   places where energy folds into `[0, BW]` on decimation to `fout`; the gaps
   between alias bands carry a lower 75 dB floor so the stopband is graded
   across its whole range, as public parts grade theirs
   ([DR-006](decisions/DR-006-decimation-stopband-reading.md)). The CIC order of (modulator order + 1) is the
   standard minimum to keep aliased shaped noise from dominating. Anything
   finer (stage split, coefficient widths) is RTL design, not spec.
11. **Input.** Differential at the boundary, decided here as a fraction of
    the reference: the peak differential input is at most **0.5 · `VREF`**
    (−6.0206 dBFS), where `VREF` is the differential reference span at the
    boundary ([DR-005](decisions/DR-005-reference-bias-boundary.md)). A
    single-bit second-order loop is stable well above this; 0.5 leaves
    margin for the non-ideal loop and keeps the integrator swings inside the
    swing a 1.8 V core amplifier offers (§5.4). The fraction does not fix
    the reference *value*; the SNDR is measured relative to the stated
    amplitude in dBFS.
12. **Supply.** 1.8 V core only; no I/O (thick-oxide) devices. ± 10 % is the
    fleet convention (`sky130-opamp`).
13. **Analog power.** Counted on the analog rail `VDDA`: integrator
    amplifiers, comparator, bias branches inside the block, switch drivers
    and the non-overlapping clock generator when supplied from `VDDA`, plus
    the current the block draws from the reference. Not counted: the
    reference and bias generator themselves (out of scope). The decimation
    filter and control are on `VDDD` and are **reported separately** as
    `P_dig`, alongside `P_ana`, never summed into it and never omitted.
    Both are simulated (T / P), never measured.
14. **Signoff.** "DRC + LVS clean" means the `klt` DRC and LVS flows of the
    pinned toolchain ([#4](https://github.com/2AMLogic/sky130-sigma-delta-adc/issues/4))
    report zero violations / a matched netlist on the full-block layout.
    "Post-layout re-verified" means: parasitics extracted from that layout
    *including the placed-and-routed decimation filter*, the modulator
    re-simulated across the DR-002 corners with the extracted parasitics
    and a digital activity vector, and rows 2 and 13 re-checked. A
    modulator graded without the digital block in place does not satisfy the
    row ([DR-004](decisions/DR-004-mixed-signal-floorplan.md)).

## 2. Operating conditions

| Condition | Value |
|---|---|
| Supply | 1.62 / 1.80 / 1.98 V |
| Temperature | −40 / 27 / 125 °C |
| Process corners | `tt`, `ss`, `ff`, `sf`, `fs` (sky130 1.8 V-core MOS corners) |
| Output load | the decimation filter's input; no off-chip load is specified |

Corner definitions and the anchor subset are in
[DR-002](decisions/DR-002-pvt-corners.md).

## 3. Open questions, answered

- **kT/C against the target.** Yes, with a sampling capacitor of at least
  about 0.4 pF at 125 °C, if sampled thermal noise takes half of the total
  thermal share. Derivation in §5.3. The planning value is **1 pF**; it is
  a budget result, not a layout commitment.
- **Single-ended or differential sampling.** Differential (row 11). Reason
  and the consequence for the integrator amplifier in
  [DR-003](decisions/DR-003-sibling-reuse.md).
- **16-bit output.** Headroom, see row 7 and §5.5.

## 4. Consistency of the columns

- **Stretch SNDR at stretch bandwidth.** At 50 kHz bandwidth (`OSR` = 64),
  the §5.1 linear model gives 79.2 dB at full scale and 73.2 dB at half
  scale, both below the 90 dB stretch. Row 3 identifies a higher-order or
  multi-bit modulator as the stretch design choice. DR-007 contains no
  nonlinear simulation at this bandwidth.
- **Stretch SNDR at target bandwidth.** At 20 kHz bandwidth (`OSR` = 128)
  the linear estimate is 88.20 dB at half scale. The simulated RTL-model
  chain gives 84.672 dB at that amplitude and a 2000.73 Hz tone. The stretch
  shortfall is 5.33 dB at this point. The formula assumes white quantizer
  error and a fixed noise-transfer function. Those assumptions give a
  planning estimate. Establishing a nonlinear peak needs an in-range sweep
  at each bandwidth.
- **Stretch SNDR and the 16-bit word.** 16 bits at 0.5 · `VREF` input rounds
  to a 92.1 dB SNR (§5.5); a 90 dB claim would be limited by the word. A
  stretch attempt widens the word through a decision record, not here.

## 5. Derivations

The estimates below use the stated assumptions. §5.1 also gives the simulated
results used for comparison.

### 5.1 Ideal quantization-noise ceiling

Corrected by [DR-007](decisions/DR-007-single-bit-ideal-ceiling.md); the
superseded form, every figure it produced, and the measurement behind the
correction are in that record.

For an `L`-th order, `N`-bit modulator at oversampling ratio `OSR`:

`SQNR = 10·log10(1.5·(2^N − 1)²) − 10·log10(π^(2L) / (2L + 1)) + (2L + 1)·10·log10(OSR)`

The quantizer term is `10·log10(1.5·(2^N − 1)²)` and **not** the usual
`6.02·N + 1.76` = `10·log10(1.5·2^(2N))`, which assumes a full-scale sine of
amplitude `2^(N−1)·Δ` — half a step beyond the outermost quantizer level. The
single-bit feedback of row 3 is ±1, so full scale is ±1, not ±2
(`sim/bmodel/model.py`, row 11). The two forms differ by
`20·log10(2^N / (2^N − 1))`: **6.02 dB at `N` = 1**, 0.001 dB at `N` = 13 and
0.00013 dB at `N` = 16, so §5.5 is unaffected.

With `L` = 2, `N` = 1: `1.76 − 12.90 + 5·10·log10(OSR)`

| OSR | `10·log10(OSR)` | SQNR at full scale | SQNR at 0.5 · `VREF` (row 11) |
|---|---|---|---|
| 64 | 18.06 dB | 79.2 dB | 73.2 dB |
| 128 | 21.07 dB | 94.2 dB | 88.2 dB |
| 256 | 24.08 dB | 109.3 dB | 103.3 dB |

Row 11 permits half scale. Subtracting 6.0206 dB from the full-scale estimate
gives **88.20 dB** at `OSR` = 128. The estimate assumes a white quantizer
error of variance `Δ²/12` and a fixed noise-transfer function `(1−z⁻¹)²`.

**Do not confuse the two 94.2 dB figures.** Here 94.2 dB is the *full-scale*
ceiling at `OSR` = 128; before DR-007 the same number appeared as the −6 dBFS
figure. A bare "94.2 dB" from a document or comment predating that record
means the superseded one.

At the row-11 limit, ideal model B gives **86.352 dB** through the
uncompensated `sinc^3` reference. The same bitstream gives **84.672 dB**
through the row-10 bit-exact RTL model (CIC-4 and droop-compensating FIR).
Both simulations use ideal parameters and lack a transistor-level cross-check.
After discarding the first 12 output words on each path, both FFTs analyse
65,536 outputs spanning 1639 cycles at 2000.73 Hz (1.220703 Hz/bin).
The 4-term Blackman-Harris estimator integrates 0–20 kHz and excludes DC
bins 0–4 and tone bins 1635–1643 from noise plus distortion.
[Half-scale and −6 dBFS cross-check](../verification/decimator/xcheck-row11-20261207T095653Z.json)

The historical #108 run used −6 dBFS (0.501187 · `VREF`). Its linear estimate
is 88.23 dB. The simulated brick-wall reading of 4,194,304 modulator clocks
is 85.02 dB (1.220703 Hz/bin). The `sinc^3` reference gives **86.263 dB
over 65,536 outputs**. Since
[DR-011](decisions/DR-011-model-b-analysis-window.md) the model-B runner
carries the input through the filter tail, so the FFT analyses the whole
requested record (1639 cycles at 2000.73 Hz, 1.220703 Hz/bin); on the
two-samples-shorter window it measured before that correction the same
stream gave 86.17 dB over 65,534 outputs. Its −2.74 dB droop at 20 kHz
attenuates shaped noise and exceeds row 8's 0.1 dB peak-to-peak ripple
budget. The row-10 RTL model gives 84.614 dB over 65,536 outputs. These
figures explain the original gap at its original amplitude.
[Gap decomposition](../sim/bmodel/records/20261204T075821Z-ceiling-gap-f8b2fa44.json)

### 5.2 Clock and rates

`fs = 2·BW·OSR`: 2 × 20 kHz × 128 = 5.12 MHz; 2 × 10 kHz × 256 = 5.12 MHz;
2 × 50 kHz × 64 = 6.4 MHz. `fout = 4·BW`: 80 / 40 / 200 kSps; decimation
`fs / fout` = 64 / 128 / 32.

### 5.3 kT/C budget (target column)

Assumptions, each stated so it can be challenged:

- Peak differential input 0.5 · `VREF` with `VREF` = 1.2 V, so the peak
  differential input is 0.6 V and the signal power is
  (0.6 V)² / 2 = 0.18 V². (`VREF` = 1.2 V is the planning value taken from
  the boundary, [DR-005](decisions/DR-005-reference-bias-boundary.md); the
  budget scales with the real value.)
- Total in-band noise allowed for 80 dB: 0.18 V² / 10^8 = 1.8 × 10⁻⁹ V²
  (42.4 µV rms).
- Half of that, 9.0 × 10⁻¹⁰ V² (30 µV rms), is the thermal share (sampling
  switches and amplifier); half of the thermal share, 4.5 × 10⁻¹⁰ V², is
  the sampling-switch kT/C share. The rest (quantization 2.7 × 10⁻¹⁰ V² at
  half scale, switch charge injection, settling, clock jitter, comparator
  offset leakage, output rounding, leakage and everything else) takes the
  other half. This split is a planning allocation. It is fixed here so the
  row has a budget; measured shares replace it through a decision record,
  not in place.
- At exactly 0.5 · `VREF`, the §5.1 estimate gives
  `0.18 V² / 10^(88.2045/10)` = 2.72 × 10⁻¹⁰ V² of quantization noise,
  or 30.2 % of the 9.0 × 10⁻¹⁰ V² non-thermal allocation. Applying the
  same conversion to the settled simulated SNDR gives **input-referred noise
  plus distortion** of 4.17 × 10⁻¹⁰ V² (46.32 %) through the `sinc^3` reference
  and 6.14 × 10⁻¹⁰ V² (68.21 %) through the specified RTL model. The latter
  includes 16-bit rounding. Use that aggregate once when estimating the
  remaining budget. §5.1 gives the simulation conditions and record.
- [DR-009](decisions/DR-009-flicker-allocation.md) splits the remaining
  2.86 × 10⁻¹⁰ V² equally. Both integrator OTAs share a 1.43 × 10⁻¹⁰ V²
  amplifier 1/f line over [1.2207 Hz, 20 kHz]. The other 1.43 × 10⁻¹⁰ V²
  funds the remaining analog errors and the low-frequency reserve for
  longer records. DR-009 gives the 45-corner first-stage baseline and
  the converter-wide grading conditions for both OTAs.
- Worst-case temperature 125 °C = 398.15 K, so `kT` = 5.497 × 10⁻²¹ J.
- Sampled noise on a differential input, counting the input and the
  reference sampling phases and both sides: `4·kT / Cs`, spread over
  `fs / 2` and filtered to `BW`, so in-band power `4·kT / (Cs · OSR)`.

`Cs ≥ 4·kT / (OSR · 4.5 × 10⁻¹⁰ V²)` = 4 × 5.497 × 10⁻²¹ /
(128 × 4.5 × 10⁻¹⁰) = **0.38 pF**.

Planning value `Cs` = 1 pF gives 1.72 × 10⁻¹⁰ V² (13.1 µV rms), a
kT/C-only SNR of 90.2 dB, a 4 dB margin over the 86.0 dB the allocation
needs at 0.38 pF. The area implication (a 1 pF MIM capacitor is of the order
of a few hundred µm² at roughly 2 fF/µm²) is to be confirmed against the
installed PDK capacitor models when the capacitors are drawn, and is not
used in any ratified number. At the 70 dB fallback (`OSR` = 256, the same
`Cs`) the in-band kT/C power halves, so the fallback is easier on this term.

At fixed temperature and OSR, quadrupling `Cs` reduces the sampled kT/C
power by 6 dB. The ideal-loop simulation already falls 5.33 dB short of the
90 dB stretch at the tested point with kT/C noise set to zero (§4).

### 5.4 Integrator swing

Peak differential input 0.6 V against a 1.2 V differential reference puts
each side within ± 0.3 V of the common mode at the input. The integrator
outputs of a second-order single-bit loop at this input stay well inside the
≈ 1.39 V<sub>pp</sub> output swing `sky130-opamp` reports at its worst
corner; this is checked in the behavioural model and the transistor-level
runs, not assumed.

### 5.5 Output word

ENOB for 80 dB: (80 − 1.76) / 6.02 = 13.0 bits. A 16-bit output with the
peak input at 0.5 of full scale has SNR = 6.02 × 16 + 1.76 − 6 = 92.1 dB.
Output rounding noise therefore consumes about 6 % of the 80 dB noise
budget (10^(−92.1/10) against 10^(−80/10)), which is why it is listed in the
"everything else" half of §5.3, and why 16 bits is headroom rather than a
requirement.
