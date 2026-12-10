# DR-009: An explicit amplifier 1/f line in the §5.3 budget; the 80 dB total is unchanged

- **Status**: proposed; ratified when the PR carrying it (issue #142) is
  Judge-approved and merged
- **Date**: 2026-11-14
- **Decided by**: Builder agent, issue #142 (step 2 of 3 of #138)
- **Supersedes**: nothing. No ratified decision record is edited; The spec records the split in §5.3
  and clarifies the row-2 estimator in §1.2.

## Context

§5.3 of `spec/modulator-adc.md` budgets 1.8 × 10⁻⁹ V² of in-band noise for
the 80 dB target and splits it: 9.0 × 10⁻¹⁰ V² thermal (of which
4.5 × 10⁻¹⁰ V² sampling-switch kT/C, the amplifier's thermal share the
remaining 4.5 × 10⁻¹⁰ V² implicitly), and the other 9.0 × 10⁻¹⁰ V² to
"quantization ..., switch charge injection, settling, clock jitter,
comparator offset leakage, output rounding, leakage and everything else".
Amplifier 1/f noise is named nowhere in that split (read on
`origin/main` @ `72a4837`, 2026-11-13).

The first transistor-level noise extraction
(`sim/integrator-noise/record.json`, issue #126 via PR #139) found the
amplifier's in-band noise flicker-dominated, so a flicker result had no
line to be graded against and was compared with the thermal-only line
"conservatively" — which is not a verdict. §5.3 itself provides the path:
"This split is a planning allocation ... measured shares replace it through
a decision record, not in place."

Issue #140 then simulated the baseband flicker/thermal split at the DR-002
anchor corner with an accumulating charge referral
(`sim/integrator-noise/record-i140.json`, PR #171, merged 2026-11-14, on
`main` @ `6ce52dc`). This record cites that archived evidence as context
for adding a planning 1/f line to §5.3 without altering any ratified spec
row.

## Simulated first-stage evidence

Both the historical [#140 record](../../sim/integrator-noise/record-i140.json)
and the current [#456 record](../../sim/integrator-noise/record-i456.json)
are **T, simulated**. Each covers the 45 corners of the DR-002 grid.
The `.noise` sweeps span **[1 Hz, 100 GHz]** and the baseband integrals
span **[1 Hz, 20 kHz]** (`method.lower_edge` = 1 Hz;
`var_audio_band_V2` repeats the baseband integral over **[20 Hz, 20 kHz]**
so the lower-edge sensitivity is visible). The anchor corner is
`tt/1.800V/27C`.

**Netlists and probe scope.** The #140 record pins the pre-change integrator
(`18fc5147…` at `6ce52dc`). The #456 record pins the post-switch integrator
(`6857c4ca…`) and OTA (`7f4724e9…`), matching
`design/integrator/integrator.spice` and `design/ota/ota_fd.spice`.
#147 and DR-010 changed the sampling and integration switches between runs.
The [bench](../../sim/integrator-noise/integrator_noise_ampq.cir) instantiates
one integrator with the first stage's load and supplies 5 µA to its
diode-connected bias reference, XMB1. The
[assembled bench](../../sim/modulator-load-check/modulator_load.cir) supplies
5 µA total to the shared bias node, about 2.5 µA per XMB1 under nominal
matching. The #140 and #456 comparisons below apply to the standalone bias.
#456 supplies the current pre-redesign baseline for both probes. #143 grades
the redesigned OTAs at the assembled operating point.
DR-010 also cites #266 for charge injection and the model-B `ci_*` parameters.

**Referral naming** (`budget.reported_twice`): `record-i140.json` reports
the composite grid comparison twice — the pre-#140 **static** treatment
and the #140 **accumulating** referral — against the same budgets. Every
grid number below names which referral it uses. The baseband
flicker/thermal split applies to the accumulating figure (`ampq`).

**Unit trap and mechanism-split scope.** The per-device split
(`device_split.blocks.inband_nqci`) is recorded at the raw `nqci` node;
the per-corner `ampq.*` figures are **input-referred** (`input_referral` =
2.0, ×4 in power). The table estimates the two baseband mechanism powers
by multiplying the grid run's `ampq.var_baseband_V2` by the separate
device-split run's `flicker_share` or `thermal_and_shot_share`, respectively.
Both estimates cover all devices in the probe over **[1 Hz, 20 kHz]**.
`device_split.blocks` contains **no mechanism or device split for the
folded above-band term `var_aliased_V2 / OSR` (`[20 kHz, 100 GHz]`)**, and
the phase-2 `ampq` probe includes both OTA devices and `phi2` switches
(`record-i140.json` `leaves_out` notes that `phi2` switches contribute in
the aliased band). Assigning all of `var_aliased_V2 / OSR` to OTA
thermal + shot therefore gives an **upper bound**, not a verified
thermal-only variance.

At the `6ce52dc` anchor `tt/1.800V/27C`, accumulated referral (T,
simulated, 1 Hz lower edge):

| quantity | value | band / scope |
|---|---|---|
| `ampq.var_baseband_V2` | 1.1280 × 10⁻⁸ V² | `[1 Hz, 20 kHz]`, input-referred |
| `ampq.var_aliased_V2 / OSR` | 7.640 × 10⁻¹⁰ V² | folded from `[20 kHz, 100 GHz]`, unsplit by mechanism or device |
| `ampq.inband_V2` | 1.2044 × 10⁻⁸ V² | sum (`[1 Hz, 100 GHz]` sweep, 1 Hz edge) |
| `flicker_share` (baseband only) | 0.9979 | anchor-only split over `[1 Hz, 20 kHz]` |
| `thermal_and_shot_share` (baseband only) | 0.0021 | anchor-only split over `[1 Hz, 20 kHz]` |
| **baseband flicker, all devices** | **1.1257 × 10⁻⁸ V²** (93.5 % of `inband_V2`) | cross-run estimate over `[1 Hz, 20 kHz]` |
| **baseband thermal + shot, all devices** | **2.368 × 10⁻¹¹ V²** (5.3 % of implicit 4.5 × 10⁻¹⁰ line) | cross-run estimate over `[1 Hz, 20 kHz]` |
| **amplifier thermal + shot upper bound** | **7.876 × 10⁻¹⁰ V²** | baseband thermal + shot + 100 % of unsplit folded term (conditional upper bound; thermal-only verdict unresolved) |

The baseband mechanism split exists at **one corner only**
(`device_split.one_corner_only`; 70 devices, the four named OTA devices
carrying 95.7 % against a 0.9 coverage target). Since that run,
`klt sim` has gained thermal and flicker measurements summed across
devices. [klayout-tools#5649](https://github.com/2AMLogic/klayout-tools/pull/5649)

The archive still lacks a grid-wide split and a folded-band
breakdown separating OTA devices from `phi2` switches. The anchor's
0.21 % baseband thermal share applies only to that corner and band.

Grid-wide on the pre-change `6ce52dc` integrator (45 corners,
`record-i140.json`, `[1 Hz, 100 GHz]` sweep, 1 Hz lower edge):

- **Total phase-1 probe noise** (`ktc.inband_V2`) ranged from 8.206 × 10⁻¹¹ V²
  (`sf/1.980V/-40C`) to 1.568 × 10⁻¹⁰ V² (`fs/1.800V/125C`) against the
  4.5 × 10⁻¹⁰ V² sampling-switch kT/C allocation. **All 45 corners passed**
  with 4.58–7.39 dB of margin. The white-noise approximation
  (`ktc.inband_white_V2 = ktc.var_total_V2 / OSR`) gives 85.9–99.4 % of
  the corresponding `ktc.inband_V2`. The archive provides no phase-1
  mechanism split.
- **Composite kT/C + amplifier thermal + amplifier flicker.** These three
  lines total **1.043 × 10⁻⁹ V²** under DR-009 (4.5 + 4.5 + 1.43, in units of 10⁻¹⁰ V²).
  For each archived corner the accumulated margin is
  `10 log₁₀[1.043 × 10⁻⁹ / (ktc.inband_V2 + ampq.inband_V2)]`. Even the
  first-stage bench alone exceeds that allowance at its 1 Hz edge. Margins
  range from **−9.17 dB** (`sf/1.620V/-40C`) to **−12.07 dB**
  (`fs/1.980V/125C`), **0/45 pass**. Using the static referral
  (`amp.inband_V2`) gives −14.98 to −17.77 dB, also 0/45.
  For comparison, the archive used the then-existing 9.0 × 10⁻¹⁰ V²
  thermal allowance for this same composite. It reported −9.81 to −12.72 dB
  accumulated and −15.62 to −18.41 dB static (#138's "16–18 dB").
  At the same corner, the accumulating referral improves the margin by
  5.68–5.86 dB (`accumulated_vs_static_db` in magnitude).
  A thermal-only verdict requires a mechanism split.
- **1 Hz vs. 20 Hz lower edge (`6ce52dc`, 45 corners).** The ratio of the
  composite `ampq` baseband integrals (flicker + thermal and shot),
  `var_baseband_V2 / var_audio_band_V2`, ranges from 1.2092 to 1.2175
  (mean 1.2132). At the anchor the ratio is 1.2130, or 0.84 dB.

**Current first-stage baseline (#456, T, simulated).** With the same 1 Hz
lower edge, `ktc.inband_V2` ranges from 7.7121 × 10⁻¹¹ V²
(`ss/1.620V/-40C`) to 1.5386 × 10⁻¹⁰ V² (`ss/1.800V/125C`). All 45
phase-1 results fit the sampling-switch line, with 4.66–7.66 dB of margin.
For the phase-1 plus phase-2 composite, the record's comparison against
9.0 × 10⁻¹⁰ V² gives −9.85 to −12.75 dB accumulated. Against the
three component lines above, the accumulated margins run from −9.21 dB
(`sf/1.620V/-40C`) to −12.11 dB (`fs/1.980V/125C`), and the static
margins from −14.99 to −17.78 dB. Both referrals miss at all 45 corners.

At `tt/1.800V/27C`, #456 reports `ktc.inband_V2` = 1.1279 × 10⁻¹⁰ V²
and `ampq.inband_V2` = 1.2147 × 10⁻⁸ V². Applying its 0.997913 baseband
flicker fraction to `ampq.var_baseband_V2` (1.1381 × 10⁻⁸ V²) gives
1.1357 × 10⁻⁸ V² of all-device flicker over [1 Hz, 20 kHz]. The remaining
baseband thermal + shot estimate is 2.376 × 10⁻¹¹ V². Assigning the entire
folded term (7.655 × 10⁻¹⁰ V²) to the OTA gives a conditional thermal + shot
bound of 7.893 × 10⁻¹⁰ V², 2.44 dB above the amplifier line. Including
the same corner's phase-1 probe gives 9.0208 × 10⁻¹⁰ V², 0.010 dB above
the thermal half under that assumption. The folded-band device contributions
and finite-aperture transfer remain unresolved.

## Decision

This record sets a target-column planning allocation and grading band for
the 80 dB target. Converter-level closure requires the row-2 output record.

§5.3's non-thermal half (9.0 × 10⁻¹⁰ V²) carries an explicit **amplifier
1/f planning line of 1.43 × 10⁻¹⁰ V²**, carved from the "everything else"
remainder. Both OTAs in the [modulator](../../design/modulator/modulator.spice),
`xi1` and `xi2`, share this one converter-wide line. At each corner, evaluate
each independent physical flicker source at the assembled bias point and
propagate it through the connected, clocked loop and decimator. Include
correlation between successive charge increments and noise that aliases into
the grading band. Both integrators share `ibias`, which connects their
[OTA](../../design/ota/ota_fd.spice) bias references and mirror gates.
Noise from either XMB1 can therefore reach the output through both stages.
Combine all paths from a given source coherently before computing power to
retain their cross terms. Refer each source's resulting power to the converter
input and sum powers across independent sources for comparison with the line.
The archived first-stage bench supplies only a sizing estimate.

[DR-007](DR-007-single-bit-ideal-ceiling.md) gives the half-scale
analytical quantization estimate as 0.18 V² / 10^(88.2045/10) =
2.72 × 10⁻¹⁰ V² at OSR 128. That estimate alone leaves 6.28 × 10⁻¹⁰ V².
For the allocation, §5.3 uses the simulated noise **plus distortion** through
the specified row-10 RTL model. The [row-11 cross-check](../../verification/decimator/xcheck-row11-20261207T095653Z.json)
uses the ideal B bitstream at exactly 0.5 · VREF, a 2000.73 Hz tone, 65,536
output words, a four-term Blackman–Harris window and 1.2207 Hz bins over
0–20 kHz. The 84.672 dB RTL result consumes 0.18 V² / 10^(84.672/10) =
6.14 × 10⁻¹⁰ V² including 16-bit rounding. The reference sinc³ path gives
4.17 × 10⁻¹⁰ V². The budget
charges the RTL aggregate once. The analytical quantization estimate and
§5.5's standalone rounding estimate (1.11 × 10⁻¹⁰ V²) are comparisons.

| Target-column budget | 10⁻¹⁰ V² | µV rms |
|---|---:|---:|
| Total for 80 dB | 18.0 | 42.4 |
| Thermal subtotal | 9.0 | 30.0 |
| — Sampling-switch kT/C | 4.5 | 21.2 |
| — Amplifier thermal + shot, both OTAs and their φ2 switches combined | 4.5 | 21.2 |
| Non-thermal subtotal | 9.0 | 30.0 |
| — Ideal-loop noise plus distortion through the RTL model, including rounding | 6.14 | 24.8 |
| — Amplifier 1/f, both OTAs combined | 1.43 | 12.0 |
| — Charge injection, settling, clock jitter, comparator offset leakage, leakage and the low-frequency reserve | 1.43 | 12.0 |

Subtracting the RTL aggregate leaves **2.86 × 10⁻¹⁰ V²** (9.0 − 6.14,
in units of 10⁻¹⁰ V²) as the donor. Following §5.3's equal-split planning convention, half goes to
flicker and half remains for the other terms. Giving flicker half of the
original non-thermal subtotal would overdraw the donor by 1.64 × 10⁻¹⁰ V²
before reserving for any other term. The five leaf entries sum to
4.5 + 4.5 + 6.14 + 1.43 + 1.43 = 18.0 (× 10⁻¹⁰ V²).

**Component grading band and planning reserve.** Grade both OTAs together
over **[1.2207 Hz, 20 kHz]** at every record length. The lower edge
`f₀ = fout / 2¹⁶` is one bin spacing at the DR-001 minimum B record length
and the 80 kSps target output rate. For a longer record, budget the ideal
1/f power between `fout / N` and `f₀` from the **1.43 × 10⁻¹⁰ V²** residual.
The longer-record estimates below carry forward the RTL allowance from the
65,536-word cross-check. At the full flicker allocation the reserve is
`1.43 × 10⁻¹⁰ V² × ln(N / 2¹⁶) / ln(20 kHz / f₀)`. It starts at zero and
each doubling adds 1/14 of the flicker allocation because `20 kHz / f₀ = 2¹⁴`.
At N = 2¹⁸ the extension to 0.3052 Hz adds 0.58 dB of ideal 1/f power:
the reserve uses **2.04 × 10⁻¹¹ V²**, leaving **1.23 × 10⁻¹⁰ V²** (11.1 µV rms).
At N = 2²⁵ it leaves 5.11 × 10⁻¹¹ V². At N = 2³⁰ the reserve exhausts
the residual. The first larger power of two, 2³¹, is short by 1.02 × 10⁻¹¹ V²
from the reserve alone. Report any excess of reserve plus other residual
terms in V² and grade row 2 from the actual record.

**Row-2 SNDR.** Report the unweighted result from the actual decimated
record. The §1.2 reference estimator applies a four-term Blackman–Harris
window and sums signal power in the coherent tone bin and its four neighbors
on each side. Its noise denominator sums bins 5 through the 20 kHz band edge,
excluding those signal bins. Bins 0–4 are excluded for DC leakage. At N = 2¹⁶
and 2¹⁸ the first retained noise bin is centered at 6.1035 Hz and 1.5259 Hz,
respectively. Low-frequency noise contributes to reported SNDR through the
windowed power that reaches retained noise bins. Report the peak input level
in dBFS, output rate, record length, analysis band and bin exclusions
(including the first retained noise-bin frequency) with the unweighted SNDR.
Report the planning reserve separately. [Row-2 estimator](../../sim/bmodel/sndr.py)

The historical #140 record reports composite baseband integrals from 1 Hz and 20 Hz.
At TT its `ampq.spectrum_V_per_rtHz` falls from 3.073 µV/√Hz at 20 Hz to
0.1662 µV/√Hz at 20 kHz, an effective power-spectrum slope of approximately
`1/f^0.845` between those points. Extrapolating that slope below 1.2207 Hz
at the same full-line normalization would reserve 7.9 × 10⁻¹² V² at
N = 2¹⁸. The planning rule deliberately uses the larger ideal-1/f estimate.
Raising the lower edge from 1 Hz to 1.2207 Hz removes 0.088 dB (2.01 %)
for an **ideal 1/f spectrum**, or about 0.038 dB under the fitted slope.
The sweep starts at 1 Hz and the archive has no integral at 1.2207 Hz.
At the archived anchor, the composite loss from 1.2207 Hz to 20 Hz equals
the **0.84 dB** loss from 1 Hz to 20 Hz less the unknown loss in dB from
1 Hz to 1.2207 Hz. A flicker-only ratio would also need band-specific
mechanism integrals at the grading edge. A 20 Hz component cutoff would
omit flicker between 1.2207 Hz and 20 Hz.

The anchor still shows a first-stage bench miss at the grading edge.
At `tt/1.800V/27C`, the archived all-device audio-band flicker integral
(`device_split.blocks.audio_nqci.flicker_V2` = 2.3150 × 10⁻⁹ V², from the
single device-split run) multiplied by the squared input referral (2² = 4)
is **9.2601 × 10⁻⁹ V²** over [20 Hz, 20 kHz], an **all-device** figure.
For an OTA-only bound, take the same run's OTA variance
(`ota_input_referred_transfer.audio.ota_var_nqci_V2` = 2.32081 × 10⁻⁹ V²),
subtract that run's all-device thermal + shot variance
(5.915 × 10⁻¹² V²), and apply the same squared referral: **at least
9.2596 × 10⁻⁹ V²** of OTA flicker in the narrower band, **64.75×** the
1.43 × 10⁻¹⁰ V² planning line. Both are first-stage bench estimates and
already exceed the line. The archive's two flicker integrals (1 Hz and 20 Hz
lower edges) differ by **0.838 dB** at TT; the loss from 1 Hz to 1.2207 Hz
remains unknown. Extending either figure down to 1.2207 Hz can only add power.

**Clock and analog error margin.** For a 20 kHz sine of 0.18 V² signal
power, small independent sampling-time errors of rms size σₜ give mean-square
error `0.18 × (2π × 20,000 × σₜ)²`. Counting it all in band, the residual
permits at most 224 ps rms at N = 2¹⁶ or 208 ps rms at N = 2¹⁸ if jitter
is its only remaining consumer. These ceilings apply to total sampling
aperture jitter, including the supplied clock and on-chip clock path.
A host clock limit requires an allocation to internal jitter and to the other
residual terms. The clock generator has no simulated jitter result
(`design/clkgen/SIZING.md`). Settling and charge-injection benches report
transfer errors that also need propagation through the loop and decimator.

For comparison, the standalone SG13G2 op-amp sets its noise limit from
its worst simulated corner over 100 Hz–1 MHz. Here the shared allowance
comes from the converter budget over 1.2207 Hz–20 kHz.
[SG13G2 op-amp noise specification](https://github.com/2AMLogic/sg13g2-opamp/blob/9e6e2b25d867f5899e5f5ef7b918f08518c880f9/spec/target-spec.md#L124)

**Replacement rule.** A future decision record may replace the planning
split using converter-input-referred, per-mechanism evidence for both OTAs.

## Interpretation of the first-stage evidence

#456 establishes the current-cell pre-redesign baseline above. The
historical checks below use `sim/integrator-noise/record-i140.json`
at `6ce52dc` to document what #140 established and the bench limits
that still apply to #456.

- **First-stage static-phase bench estimates.** At the `6ce52dc` anchor
  (`tt/1.800V/27C`, `[1 Hz, 20 kHz]`), the all-device cross-run estimate
  is 1.1257 × 10⁻⁸ V² of baseband flicker, 6.25× the total noise budget and
  15.95 dB above the entire 2.86 × 10⁻¹⁰ V² donor. With 0.18 V² signal power,
  that estimate gives a flicker-only SNR of **~72.0 dB**. The bench power
  exceeds the new line by **18.96 dB** (about **79×**). With device types,
  bias and transfer held fixed, inverse-area scaling of all flicker
  contributors would suggest about **79× effective gate area**. These estimates
  inherit the bench's transfer and correlation assumptions. The second `leaves_out`
  entry in `record-i140.json` says the independent-increment approximation
  still overcounts in-band flicker. DR-009 treats the sign of that correction
  as unresolved for the assembled converter pending a clocked calculation of
  the covariance between increments. Separately, the static read across Ci
  retains a parasitic Cp charge that cancels from the per-cycle increment. The
  fourth entry cites `static_across_ci_over_counts_by_db`, **0.7103 dB**
  at TT (in-band).
  A clocked two-stage assessment is needed to establish how much the
  amplifier flicker contributes at the converter input. The archive identifies
  XM1/XM2 and XMN1/XMN2, all `nfet_01v8`, as the first sizing candidates.
  In the same `device_split.blocks.inband_nqci` run, subtracting the four
  `devices_to_coverage` variances and all-device `thermal_and_shot_V2` from
  `total_V2`, then multiplying by 2² for input referral, gives a flicker
  lower bound of **4.5874 × 10⁻¹⁰ V²** outside those four over [1 Hz, 20 kHz].
  #143 can compare resizing with a `pfet_01v8` input pair as a potential way
  to lower flicker at equal area, and evaluate chopping or correlated double
  sampling (CDS) with a new noise and settling run. The archived bench resets
  to `vcm` in φ1 and includes no chopping or CDS benefit.
- **Amplifier thermal-only verdict is unresolved (conditional upper bound
  +2.43 dB at the `6ce52dc` anchor).** §5.3 leaves
  9.0 × 10⁻¹⁰ − 4.5 × 10⁻¹⁰ = 4.5 × 10⁻¹⁰ V² implicitly for amplifier
  thermal noise. At the `6ce52dc` anchor (`tt/1.800V/27C`, 1 Hz edge),
  the cross-run estimate of all-device baseband thermal + shot is
  2.368 × 10⁻¹¹ V², while the folded above-band term
  (`[20 kHz, 100 GHz]` divided by OSR = 128) is
  7.640 × 10⁻¹⁰ V² with **no recorded mechanism or device split** (the
  phase-2 `ampq` probe sums OTA devices and `phi2` switches together).
  Assigning 100 % of that folded term to OTA thermal + shot gives an
  **upper bound** of 7.876 × 10⁻¹⁰ V² (+2.43 dB over the amplifier line).
  Including that corner's phase-1 kT/C (1.1496 × 10⁻¹⁰ V²) gives
  9.0260 × 10⁻¹⁰ V², 0.013 dB above the thermal half under this assumption.
  In both #140 and #456, `leaves_out` entry 6 explains that the static-phase
  integral runs over the circuit bandwidth to 100 GHz without applying the
  97.66 ns integration aperture. Partitioning the folded variance by device
  alone cannot establish a thermal miss. #143 must isolate OTA thermal + shot
  and φ2 switch thermal noise at the assembled bias point. Use the connected
  converter transfer above with the finite aperture, folding and decimation.
  Combine paths from each source before computing its input-referred power,
  then sum independent source powers and compare with the 4.5 × 10⁻¹⁰ V²
  amplifier thermal line.
  **Aperture.** 97.66 ns is the *nominal* φ2 interval, the half-period of
  the 5.12 MHz input clock. It is not the grading aperture. The loaded φ2
  pulse differs from it, and no loaded pulse width is recorded here: the
  committed deck `sim/modulator-load-check/modulator_load.cir` measures the
  fourth rise and the fourth fall of φ2 (`t_phi2_rise`, `t_phi2_fall`), which
  are not edges of one high pulse, so they give no paired-edge width. The effective noise aperture also
  depends on switch conduction. #143 uses the sampled transfer from the
  loaded φ2 waveform at each corner, or states a bound on the error of using
  97.66 ns.
  **Where φ2 switch noise is paid.** The phase-1 kT/C probe holds φ2 low,
  which selects a circuit state; it sums voltages on four capacitors with the
  whole integrator present, and the archive has no φ1 device split. Its 45
  passes are therefore recorded as total φ1 probe power within the sampling
  allocation, not as sampling-switch power alone. That observation is kept
  separate from the rule below. The two integrate-phase probes
  (`ampq`) include the φ2 switches, and the archive assigns them to the
  amplifier half. Their sampled thermal contribution, across both stages,
  is therefore charged to the **amplifier thermal + shot** line
  (4.5 × 10⁻¹⁰ V²), not to the sampling-switch kT/C line. Grade that line
  with the φ2 switch contribution counted exactly once, and do not add it
  again to the kT/C line. The existing totals are unchanged.

## Alternatives considered

- **Sizing the line to the historical first-stage OTA.** In the anchor
  device-split run, subtract `blocks.inband_nqci.thermal_and_shot_V2`
  (all devices) from `ota_input_referred_transfer.inband.ota_var_nqci_V2`
  and multiply by 2² for input referral. Even this lower bound on OTA
  flicker over [1 Hz, 20 kHz], 1.1230 × 10⁻⁸ V², would consume the whole
  non-thermal half 12.5 times over.
- **Taking the flicker line out of the thermal half.** Rejected: it would
  shrink the thermal allocation below its ratified 9.0 × 10⁻¹⁰ V² without
  evidence that the amplifier's thermal share has headroom — at the
  `6ce52dc` anchor the conditional thermal + shot upper bound already
  reaches 7.876 × 10⁻¹⁰ V² (+2.43 dB over the implicit 4.5 × 10⁻¹⁰ V²
  line), and the thermal-only verdict is unresolved.
- **Raising the total or lowering the 80 dB target.** Rejected: a
  relaxation. If future evidence after redesign says the target is
  unreachable, that is an operator decision, not this record.
- **Grading from 20 Hz.** This would exclude part of the component grading
  band. The archive leaves the flicker power between 1.2207 Hz and 20 Hz
  unquantified.

## Spec lines affected

- `spec/modulator-adc.md` §5.3: one added bullet pointing to this record
  for the split of the non-thermal half. §1.2 gives the reference estimator's
  unweighted bin exclusions and reporting convention for row 2.
- `spec/README.md`: index entry.
- No ratified decision record is edited; DR-001, DR-002, DR-005, DR-007 and DR-010
  are cited only.

## Scope

Target column only. §5.3 defines the non-thermal half (9.0 × 10⁻¹⁰ V²)
for the 80 dB target column alone, so the allocations for the fallback
(70 dB, OSR 256) and stretch (90 dB) operating points are **outside this
decision**. Their `fout` differs (40 / 200 kSps), so the bin-bandwidth edge
does not fall out for free, and no flicker evidence exists at those
points. A separate allocation and supporting evidence are needed before
claiming flicker-budget closure for either column.

## Consequences

- Use the #456 phase-1 and phase-2 results as the baseline for the changed
  switches and existing OTA. The first-stage composite misses at all 45 corners.
- After redesign, #143 grades both OTAs' combined input-referred flicker
  against 1.43 × 10⁻¹⁰ V² over [1.2207 Hz, 20 kHz] and their combined
  thermal + shot, with the φ2 switch contribution counted once, against
  4.5 × 10⁻¹⁰ V² across the 45-corner grid. For both grades, propagate
  physical sources through the assembled, clocked converter and decimator,
  retaining shared-bias cross terms and folding. The thermal verdict also
  requires the device split and the loaded φ2 aperture (or a stated error
  bound on the nominal 97.66 ns) above.
  For #143, consider remedies beyond resizing the four named devices.
  The device-split run gives total flicker `F = 2² × blocks.inband_nqci.flicker_V2`
  (1.1231 × 10⁻⁸ V²) and the lower bound `L` outside the four derived above.
  For an area-only change with device types, bias, transfer and all other
  contributors held fixed, dividing the four devices' flicker by 79 leaves
  at least `L + (F − L) / 79`, about 5.95 × 10⁻¹⁰ V² of all-device flicker
  in the historical bench over [1 Hz, 20 kHz].
- Before citing §5.3 as evidence that the 80 dB budget closes, propagate
  jitter, settling, charge injection and the other residual errors to
  input-referred in-band V². Compare with the headroom after the RTL
  aggregate, flicker allocation and reserve (1.23 × 10⁻¹⁰ V² at N = 2¹⁸).
  Only independent noise-like terms (for example jitter and leakage noise)
  may be combined by adding their powers. Settling and charge injection
  both change the same loop coefficients, so their distortion can share an
  FFT bin with each other or with the ideal-loop/RTL baseline, and power
  addition can understate the result: two identical in-phase third-harmonic
  errors of 6.00 × 10⁻¹¹ V² each add to 1.20 × 10⁻¹⁰ V² by power but
  measure 2.40 × 10⁻¹⁰ V² together (N = 65,536, 0.6 V peak tone in bin 1639,
  errors in bin 4917, `sim/bmodel/sndr.py:sndr_db`). Grade the coherent
  terms with a joint run of the same error set through the same decimator,
  compared against the ideal-loop baseline at matched input, or with a
  bound that includes the cross terms.
