# DR-022. Half-rate chopping of the first integrator OTA

Proposed for issue #533. The circuit under evaluation is `modulator_chop` with buffered divider output (`f6552bee…`). The production reference is `modulator` (`d07a9014…`), identical at `687548c` and at the post-#586 base `1efeaed`. Both use 10 µA of shared bias. This decision selects the circuit for verification. Qualification against DR-009 is open.

## Choice of technique

Use a differential input commutator and a second commutator at the output cascode drains. In one orientation both connections are straight. In the other both cross, preserving the signal polarity while reversing the contribution of offset generated inside the OTA. This encloses the input pair, NMOS sinks and PMOS sources. The first stage accounts for nearly the entire baseline flicker excess. Its converter-input allocation, shared with stage two, is 1.43 × 10⁻¹⁰ V². The nominal baseline is 1.133 × 10⁻⁸ V². [DR-009](DR-009-flicker-allocation.md) · [Baseline corner record](../../sim/modulator-noise/record-i539-ib10u.json)

The reference white-noise estimate already exceeds the allocation at nominal. Auto-zeroing would need another sampling capacitor, an acquisition interval and subtraction of an offset sample. Two independent samples of equal white variance give twice that variance after subtraction, a 3.01 dB cost at equal signal gain. Correlation changes this estimate and would need measuring in a CDS circuit. The chosen chopper avoids a second offset sample. Its real transmission gates contribute noise and move noise around clock harmonics. The allowed increase is 0.1 dB. CDS remains the alternative if the sampled white-noise or ripple tests reject chopping.

Derive two polarities at 2.56 MHz from the existing 5.12 MHz clock. A master latch acquires the complement in φ2. A delayed slave transfer in φ1 leaves the output connection stable throughout integration. The interlocked controls allow the previous connection to turn off before enabling the next. The two half-cycles carry opposite signs to the sampling aperture. At exact Nyquist the existing fourth-order CIC has a zero. Any imbalance that aliases to DC passes through that filter, so the DC component must be measured separately. [Decimator model](../../verification/decimator/model.py)

The digital ripple reduction can be checked independently. Feed the bit-exact decimator 8,192 alternating bits starting with either 0 or 1. In both cases every output from the 12th through the 128th is zero. Across the whole interval within 20 kHz of Nyquist, the analytic CIC magnitude is at most `[sin(16πB/fs) / (16 cos(πB/fs))]⁴`, where `B = 20 kHz`. Multiplying by the FIR coefficient absolute sum `375380 / 262144` gives a chain magnitude at most 3.167 × 10⁻⁸ (−149.98 dB) before output rounding. This bound applies to a component already present at the bitstream input. An analog disturbance that the chopper has translated to DC follows the filter's unity DC gain. [Bit-exact model and response](../../verification/decimator/model.py) · [RTL coefficients](../../rtl/decimator_coef.v)

## Device and timing choices

The first input pair is 48/0.5 µm per device. Increasing width at the same length also reduces the high-frequency flicker available to fold. Each commutator uses four complementary transmission gates, with low-threshold NMOS 4/0.15 µm and PMOS 8/0.35 µm. The OTA's common-mode sense network stays on the external held outputs. The second integrator, both feedback coefficients, the comparator and the external clock interface use the reference circuit.

At 0.9 V the committed 10 mV switch probe gave 548 Ω for this gate geometry at tt/1.8 V/27 °C, inside the issue's nominal 840 Ω estimate. At ss/1.62 V/−40 °C the same probe gave 2.81 kΩ. A resistance estimate alone cannot qualify white noise across corners. [Switch probes](../../sim/switch-probe/probe-i129.json)

Commutating as soon as φ1 rose reduced fitted charge retention to 0.953 per cycle in a driven nominal design probe. Moving the switch connections to the internal branches gave 0.948. Stage two is acquiring its sample at this edge. The selected circuit waits for this transient to settle using a 10.8 × 10.8 µm MIM capacitor discharged by an ibias-referenced 2/0.5 µm NMOS. Its control crossed half supply about 45 ns after the loaded φ2 falling edge in the nominal probe. The fitted retention recovered to 0.99844 versus 0.99839 for the reference. These are short-window fits of the voltage across the two first-stage feedback capacitors with the real clock, DAC, comparator and second-stage load. [Driven comparison](../../sim/modulator-noise/probe-i533-clocked-signal.json)

## Buffered divider at nominal

The initial divider lost the master's stored high level when its delayed slave transmission gate began conducting. The revised circuit drives the slave from a separate inverter on the master's complementary node `mb`. Its PMOS is 4/0.15 µm and its NMOS is 2/0.15 µm. Its output `mdrive` has no conductive path back into the master's feedback node `m`. The latch timing and the 10.8 µm delay capacitor retain their original values.

With the full 15 kHz, −6 dBFS stimulus and 1 ns maximum time step, the unbuffered circuit missed three of the first 228 complete φ1 intervals. The buffered circuit produced 114 straight and 114 crossed enables, alternating in all 228 intervals. At the loaded noise aperture, the buffered φ2 width averaged 96.365 ns at 1.3 V, against 96.367 ns in the reference. The two enables were at least 0.994 of a rail apart during conduction. [Instrumented comparison](../../sim/modulator-tran/probe-i533-divider-transfer-tt.json) · [Loaded aperture](../../sim/modulator-noise/probe-i533-buffered-clock-tt.json)

At 5 µA and the specified 0.1 pF stage-one load, the residual at 97.66 ns was 4.813 × 10⁻⁵ straight and 7.345 × 10⁻⁶ crossed, against 2.880 × 10⁻⁶ for the production reference. Both candidate polarities passed the 10⁻⁴ gate. The standalone OTA at 1.1 pF gave residuals of 2.122 × 10⁻⁶ and 2.128 × 10⁻⁶, against 2.141 × 10⁻⁷. Both DC fixtures found 23 of 23 continuously biased devices in saturation. The AC gain was 58.619 dB in both orientations. The swing fixture again refused its compression curve because its drawn-ratio gain differed from AC by 0.575 dB. [Stage-one settling](../../sim/integrator-settling/probe-i533-buffered-tt.json) · [Standalone settling](../../sim/ota-settling/probe-i533-buffered-straight.json) · [Operating point](../../sim/ota-op-smoke/probe-i533-buffered-straight.json) · [Gain](../../sim/ota-gain/probe-i533-buffered-straight.json) · [Swing diagnostic](../../sim/ota-swing/diagnostic-probe-i533-buffered-straight.json)

The native 1,024-clock run then verified every buffered transition after the 64-clock startup. There were 512 positive and 512 negative enables, one per φ1 interval, 43.54–44.69 ns after the rising edge. Both reference and candidate produced 608 bitstream transitions. The table compares identical three-cycle, 15 kHz, −6 dBFS windows at 10 µA shared bias.

| Assembled check | Production | Buffered chopper | Nominal verdict |
|---|---:|---:|---|
| VDDA plus reference power | 0.78759 mW | 0.80290 mW | Row 13 passes with 197.1 µW headroom. The increase is 15.30 µW. |
| First integrator swing | 3.183 Vpp | 3.247 Vpp | Both exceed the 1.39 Vpp row 11 limit. |
| Second integrator swing | 1.978 Vpp | 2.045 Vpp | Both exceed the 1.39 Vpp row 11 limit. |

The failed native verdict for each record is due to the two swing readings. Both records passed sample completeness and power-route consistency, and the buffered record passed its additional polarity gate. [Buffered record and samples](../../sim/modulator-tran/record-short-i533-buffered-tt.json) · [Matched production record and samples](../../sim/modulator-tran/record-short-i533-reference-tt.json)

Over the first driven 40-clock comparison, VDDA plus reference power rose from 0.78572 to 0.80128 mW, an increase of 15.56 µW. The fitted first-stage retention was 0.99839 in the reference and 0.99843 in the buffered circuit. The fitted input coefficient changed from 0.498699 to 0.498713. In the loaded noise fixture the two-clock VDDA-only average rose from 0.76829 to 0.78377 mW. [Driven comparison](../../sim/modulator-noise/probe-i533-buffered-signal.json) · [Loaded clock](../../sim/modulator-noise/probe-i533-buffered-clock-tt.json)

The nominal comparator made seven alternating-sign decisions in both circuits. Its worst decision time increased from 0.868% to 0.906% of φ1. The trip sweep shifted its estimated offset from −105 to +70 µV and increased hysteresis from 0.463 to 0.908 mV. Both native fixtures passed. [Decision time](../../sim/comparator-decision/probe-i533-buffered-loop.json) · [Trip sweep](../../sim/comparator-decision/probe-i533-buffered-trip.json)

In the zero-input charge-injection fixture with nulled references, the mean differential step rose from 19.4 to 91.3 pV per clock. With the live DAC the signed increments still alternated near 0.598 V. The per-clock mean over two clocks improved from −447 to −361 µV. The corresponding mean common-mode step rose from 0.71 to 29.85 µV. The differential hold drift, scaled from the 28 ns observation to a full period, changed from −1.57 to −7.04 µV per clock. At both 0.2 V and 0.6 V, all five samples just before opening the bottom-plate switch equaled the applied differential voltage to the reported precision. [0.2 V sampling](../../sim/integrator-ci/probe-i533-buffered-i106_post_v0p2.json) · [0.6 V sampling](../../sim/integrator-ci/probe-i533-buffered-i106_post_v0p6.json) · [Nulled references](../../sim/integrator-ci/probe-i533-buffered-post_v0.json) · [Live DAC](../../sim/integrator-ci/probe-i533-buffered-post_dac.json)

In both orientations, the simulated total first-stage flicker above 2.56 MHz dropped from 4.087 × 10⁻⁹ to 2.308 × 10⁻⁹ V² across Ci (−2.482 dB). Thermal and shot noise dropped 0.890 dB in baseband and 0.151 dB above 2.56 MHz. A separate 500 Hz-spaced sweep around the first image gave 9.602 × 10⁻¹² V² flicker and 9.647 × 10⁻¹² V² thermal across Ci in its two grading sidebands. [Straight spectrum](../../sim/modulator-noise/probe-i533-buffered-held-straight.json) · [Crossed spectrum](../../sim/modulator-noise/probe-i533-buffered-held-crossed.json) · [Straight image](../../sim/modulator-noise/probe-i533-buffered-image1-straight.json) · [Crossed image](../../sim/modulator-noise/probe-i533-buffered-image1-crossed.json)

To measure folding at the first image, two quadratures of a 2.56 MHz differential gate tone were each run with both signs. The measured DC increment across Ci per volt of gate drive was 0.992 V/V on the input pair, 0.774 V/V on the NMOS sinks and 1.305 V/V on the PMOS sources. These gains confirm a path to DC at the loaded aperture. A total noise power also requires the device noise densities and transfers around the other images. [Input pair](../../sim/modulator-noise/probe-i533-buffered-image-pair-tt.json) · [NMOS sinks](../../sim/modulator-noise/probe-i533-buffered-image-sinks-tt.json) · [PMOS sources](../../sim/modulator-noise/probe-i533-buffered-image-sources-tt.json)

On the buffered circuit, the signed one-clock gate pulse completed from both initial polarities for all three groups. The table gives the minimum reduction in baseband increment relative to the fixed-polarity control, evaluated at 257 frequencies over 1.2207 Hz–20 kHz. These are finite sampled responses to a held input. The remaining tail and the within-clock response to continuous noise still limit the physical grade.

| Perturbed devices | 16 taps | 32 taps |
|---|---:|---:|
| Input pair | 90.49 dB | 67.96 dB |
| NMOS sinks | 60.06 dB | 59.53 dB |
| PMOS sources | 71.31 dB | 65.91 dB |

[Input response](../../sim/modulator-noise/probe-i533-buffered-impulse-pair.json) · [Sink response](../../sim/modulator-noise/probe-i533-buffered-impulse-sinks.json) · [Source response](../../sim/modulator-noise/probe-i533-buffered-impulse-sources.json)

A continuous 20 kHz gate tone tested the upper band edge independently of the held-input calculation. Each column uses both stimulus signs, a 0.5 mV differential peak and one coherent 256-clock window. The values are the 20 kHz peak of the per-clock voltage increment across Ci at the loaded φ2 aperture.

| Perturbed devices | Fixed polarity | Clocked | Reduction |
|---|---:|---:|---:|
| Input pair | [511.25 µV](../../sim/modulator-noise/probe-i533-buffered-20k-fixed-pair.json) | [0.08146 µV](../../sim/modulator-noise/probe-i533-buffered-20k-clocked-pair.json) | 75.95 dB |
| NMOS sinks | [359.86 µV](../../sim/modulator-noise/probe-i533-buffered-20k-fixed-sinks.json) | [0.04299 µV](../../sim/modulator-noise/probe-i533-buffered-20k-clocked-sinks.json) | 78.46 dB |
| PMOS sources | [612.43 µV](../../sim/modulator-noise/probe-i533-buffered-20k-fixed-sources.json) | [0.08663 µV](../../sim/modulator-noise/probe-i533-buffered-20k-clocked-sources.json) | 76.99 dB |

With the buffered divider initialized both ways, a signed ±0.5 mV DC gate disturbance gave the following components of the sampled first-stage output. These runs discard 16 clocks after injection and average the next 32. All traces alternated through the actual loaded φ2 apertures.

| Group | Mean reversing with startup | Mean persisting across starts | Nyquist peak, straight start |
|---|---:|---:|---:|
| Input pair | +214.85 µV | −4.20 µV | 778.7 µV |
| NMOS sinks | +172.51 µV | −4.64 µV | 547.8 µV |
| PMOS sources | +297.19 µV | −2.74 µV | 932.8 µV |

The start-independent signed increments across Ci were −0.213, −0.160 and +0.007 µV per clock. This finite window separates the startup-sensitive component but leaves the asymptotic rectified offset unresolved. [Input pair](../../sim/modulator-noise/probe-i533-buffered-offset-startup-pair.json) · [NMOS sinks](../../sim/modulator-noise/probe-i533-buffered-offset-startup-sinks.json) · [PMOS sources](../../sim/modulator-noise/probe-i533-buffered-offset-startup-sources.json)

The full six-spectrum image calculation was repeated on both stage outputs of the buffered assembly. Its ideal commutation estimate for both OTAs together is 9.841 × 10⁻¹¹ V² of input-referred flicker against the 1.43 × 10⁻¹⁰ V² allocation (+1.62 dB). The matched production estimate is 1.132 × 10⁻⁸ V² (−18.98 dB). With residual baseband flicker corresponding to just 30 dB of attenuation on the three pairs, the candidate model becomes 1.044 × 10⁻¹⁰ V². The candidate thermal and shot estimate is 5.307 × 10⁻¹⁰ V² against a 4.50 × 10⁻¹⁰ V² allocation (−0.72 dB). It falls 0.180 dB relative to the matched reference's 5.531 × 10⁻¹⁰ V².

Allowing arbitrary correlation of the modeled stage contributions gives candidate intervals of [6.66 × 10⁻¹¹, 1.30 × 10⁻¹⁰] V² for flicker and [5.00 × 10⁻¹⁰, 5.61 × 10⁻¹⁰] V² for thermal and shot noise. The shared XMB1 terms alone permit at most 1.48 × 10⁻²¹ and 7.40 × 10⁻²⁴ V² of coherent excess. The model assumes ideal sign reversal and integrates all interpolated stationary and shifted images through 100 GHz. It does not capture cyclostationary device noise or edge injection. The actual sampled-noise and ripple budgets remain unresolved. [Buffered converter-input model and all six source hashes](../../sim/modulator-noise/probe-i533-buffered-ideal-images-tt.json) · [Model and reproduction](../../sim/modulator-noise/README.md#converter-input-model-using-every-image-of-the-held-spectra)

## Initial chopper revision at nominal

The results in this section describe the initial chopper (`e178947d…`) and the production reference at tt/1.800 V/27 °C. The initial run decks and reducer are available at `316bb80`. The integrating-phase single-OTA fixtures use 5 µA. The assembled fixtures use 10 µA shared.

| Check | Reference | First-stage chopper |
|---|---:|---:|
| First-integrator residual at 97.66 ns, 0.1 pF per side | 2.88 × 10⁻⁶ | 4.56 × 10⁻⁵ straight, 7.86 × 10⁻⁶ crossed |
| Static stage-one flicker across Ci from 2.56 MHz to 100 GHz | 4.087 × 10⁻⁹ V² | 2.308 × 10⁻⁹ V² in both orientations, −2.48 dB |
| Static stage-one thermal + shot across Ci from 1 Hz to 20 kHz | 5.940 × 10⁻¹² V² | 4.839 × 10⁻¹² V², −0.89 dB |
| Static stage-one thermal + shot across Ci from 2.56 MHz to 100 GHz | 1.694 × 10⁻⁸ V² | 1.636 × 10⁻⁸ V², −0.15 dB |
| Standalone OTA residual at 97.66 ns, 1.1 pF per side | 2.14 × 10⁻⁷ | 2.12 × 10⁻⁶ straight, 2.13 × 10⁻⁶ crossed |
| Held-phase OTA gain | 56.74 dB | 58.62 dB in both orientations |
| Standalone quiescent VDDA current including bias | 172.39 µA | 173.83 µA in both orientations |
| Assembled VDDA + reference power, 40 complete clocks of the 15 kHz stimulus | 0.78572 mW | 0.80117 mW, +15.45 µW |

Both settling steps passed the 10⁻⁴ limit and both reference-validity gates. In each test the simulated select differential exceeded 0.99 of the rail throughout φ2. In the assembled noise bench the loaded φ2 conduction window at 1.3 V averaged 96.364 ns, compared with 96.367 ns in the reference. The two enable voltages stayed at least 0.9929 rail apart during conduction. There was exactly one polarity change between consecutive complete apertures. The bench's two-clock mean VDDA-only power rose from 0.76829 to 0.78477 mW. [Clock and VDDA](../../sim/modulator-noise/probe-i533-clock-aperture-tt.json)

The held-noise calculation includes switch devices. Its upper-frequency integral measures available source noise before aperture sampling. Under half-rate modulation the neighborhoods of odd multiples of 2.56 MHz can land at DC, including frequencies just below the first Nyquist edge. The switched aperture and shared-bias cross term are needed to refer these powers to the converter input. [Settling](../../sim/integrator-settling/probe-i533-chopped-tt.json) · [Straight spectrum](../../sim/modulator-noise/probe-i533-held-straight-tt.json) · [Crossed spectrum](../../sim/modulator-noise/probe-i533-held-crossed-tt.json)

### Clocked offset simulations

At the falling 1.3 V crossing of φ2, a ±0.5 mV differential gate stimulus gave the following signed response. The third column compares the mean per-cycle increment across Ci with the identical OTA held straight. The last two columns describe the differential first-stage output sampled at the same instants. Each run uses both signs, 16 discarded clocks after applying the offset and 32 clocks of data. The signal and both DAC reference levels are at VCM during this diagnostic.

| Stimulated devices | Chopped mean increment | Reduction from fixed polarity | Mean sampled output | Nyquist peak |
|---|---:|---:|---:|---:|
| XM1/XM2 | −0.273 µV/cycle | 65.1 dB | +216 µV | 779 µV |
| XMN1/XMN2 | −0.390 µV/cycle | 59.0 dB | +170 µV | 548 µV |
| XMP1/XMP2 | −0.378 µV/cycle | 63.9 dB | +298 µV | 933 µV |

These results resolve a polarity reversal in each source group. The nonzero mean held voltage includes charge already stored on Ci. This short window cannot separate startup charge, slowly decaying charge and rectified offset, or resolve a spectrum down to 1.2207 Hz. The folded-offset and full-band suppression criteria remain unresolved. [Input pair](../../sim/modulator-noise/probe-i533-offset-pair-tt.json) · [NMOS sinks](../../sim/modulator-noise/probe-i533-offset-sinks-tt.json) · [PMOS sources](../../sim/modulator-noise/probe-i533-offset-sources-tt.json)

A second experiment repeats the signed stimulus from opposite initial divider polarities. It checks that the first sampled apertures really have opposite signs. Across the 32-clock observation window, most of the mean held output changes sign with the start. The smaller start-independent component persists in the simulated output. Its steady-state limit requires either a longer observation or an independently validated settling model.

| Devices | Held output changing sign with start | Start-independent held output | Start-independent increment across Ci |
|---|---:|---:|---:|
| XM1/XM2 | +217.1 µV | −4.53 µV | −0.165 µV/cycle |
| XMN1/XMN2 | +173.3 µV | −6.28 µV | −0.169 µV/cycle |
| XMP1/XMP2 | +297.4 µV | +1.94 µV | +0.116 µV/cycle |

[Input pair starts](../../sim/modulator-noise/probe-i533-startup-pair-tt.json) · [NMOS sink starts](../../sim/modulator-noise/probe-i533-startup-sinks-tt.json) · [PMOS source starts](../../sim/modulator-noise/probe-i533-startup-sources-tt.json)

For a continuous 20 kHz differential gate tone, the coherent 256-clock comparison gave across-Ci increment reductions of 100.25 dB, 82.36 dB and 85.73 dB for the input pair, sinks and PMOS sources, respectively. The clocked peak increments were 4.96, 27.41 and 31.67 nV. The matched fixed-polarity values were 511.19, 359.76 and 612.36 µV. Nanovolt differences are sensitive to integration accuracy. This driven-frequency check uses nulled DAC levels and admits only traces with alternating aperture polarities. [Input pair](../../sim/modulator-noise/probe-i533-20k-pair.json) · [NMOS sinks](../../sim/modulator-noise/probe-i533-20k-sinks.json) · [PMOS sources](../../sim/modulator-noise/probe-i533-20k-sources.json)

In a separate check, a one-clock gate pulse in each orientation gives two sampled increment responses. Their half-sum estimates the baseband transfer for piecewise-constant inputs. With 32 taps, minimum attenuation across 257 frequencies was 62.77 dB for the input pair and 69.39 dB for the PMOS sources. Truncating to 16 taps gave 78.77 and 69.12 dB. The NMOS sink test rejected a trace with two successive identical chop polarities. These results expose both tail sensitivity and a clock failure. [Input pair](../../sim/modulator-noise/probe-i533-impulse-pair-tt.json) · [PMOS sources](../../sim/modulator-noise/probe-i533-impulse-sources-tt.json)

### Driven divider failure

The 1,024-clock nominal run at −6 dBFS completed all scalar and per-clock readings. The loaded φ1 clock rose 1,024 times. The initial candidate (`e178947d…`) enabled the straight orientation 508 times and the crossed orientation 507 times. Nine recorded intervals had no enable transition. Each followed a crossed enable, with the next straight enable delayed an entire conversion clock. The other transitions occurred 43.56–44.70 ns after φ1 rose. This violates the periodic sequence assumed by the image model under the driven condition. The native admission check rejected the record. The longer 4,096-clock simulation of this rejected revision was stopped before a record was available. The rejected run drew 0.80245 mW and reached 3.324 and 2.154 Vpp on the two integrators. Over the same 1,024 clocks the production circuit drew 0.78759 mW and reached 3.183 and 1.978 Vpp. Both circuits exceeded the pre-existing 1.39 Vpp row 11 limit. [Matched reference and samples](../../sim/modulator-tran/record-short-i533-reference-tt.json) [Failed intervals and run identity](../../sim/modulator-tran/diagnostic-short-i533-chop-tt.json)

An instrumented repeat of the first 228 complete clocks reproduced the missed transitions at absolute cycles 178 and 219, the first two misses in the native record after its 64 discarded clocks. At cycle 178, 40 ns after φ1 rose, master nodes `m` and `mh` were both 1.80 V. The slave storage node `sh` was −0.03 V. Eight nanoseconds later the transfer gate was on and all three nodes were at 0.02–0.03 V. The master had lost its bit through the bidirectional transmission gate. The shared bias remained 0.71 V and the delayed phase asserted. Shortening the delay capacitor to 9.5 × 9.5 µm still lost three transitions in this test. Holding slave feedback until the delayed phase still lost one. These two alternatives were screened at nominal.

### Checks against the original circuit

The nominal operating-point test verified all 23 continuously biased devices in saturation in both switch orientations. The independent AC gain simulation increased by 1.88 dB. A second estimate from the integrator's alternating DAC test increased from 56.50 to 58.37 dB. Both estimates use the bias applied by the assembled block. [Operating point](../../sim/ota-op-smoke/probe-i533-straight.json) · [AC gain](../../sim/ota-gain/probe-i533-straight.json) · [DAC steps](../../sim/integrator-ci/probe-i533-post_dac.json)

The nominal swing test refused the compression curve in both orientations. At 0.2 Vpp with a 2 pF feedback capacitor, gain inferred from the drawn capacitor ratio was 58.043 dB against 58.619 dB from AC. The difference of 0.575 dB exceeds the 0.5 dB admission limit. The reference circuit gave 56.574 dB against 56.743 dB and passed. Taking the ratio of the simulated OTA output and input directly in the candidate gave 58.615 dB at the same endpoints for both capacitor loads. That supports the AC result and identifies the drawn feedback ratio as a source of error. A qualified large-signal compression curve is still owed. [Straight diagnostic](../../sim/ota-swing/diagnostic-probe-i533-straight.json) · [Crossed diagnostic](../../sim/ota-swing/diagnostic-probe-i533-crossed.json) · [Reference swing](../../sim/ota-swing/record.json)

The comparator-decision fixtures compare both assembled netlists at 10 µA shared. Each made seven decisions that changed sign. The worst decision time increased from 0.868% to 0.872% of φ1. Hysteresis increased from 0.463 to 0.595 mV and the estimated trip offset moved from −105 to +55 µV. These are deterministic nominal simulations. [In-loop decision](../../sim/comparator-decision/probe-i533-loop.json) · [Trip sweep](../../sim/comparator-decision/probe-i533-trip.json)

In the first-integrator charge-injection fixture with zero signal and nulled DAC, the mean differential step changed from 19.4 to 81.9 pV per cycle. With the actual DAC, differential steps still alternated at about 0.598 V. The two-clock residual changed from −447 to −361 µV and the mean common-mode step increased from 0.71 to 29.8 µV. At 0.2 V input the sampled differential was 0.200000 V just before the switch opened in both circuits. The post-opening samples were 0.200845 V for both to six decimals. [Nulled DAC](../../sim/integrator-ci/probe-i533-post_v0.json) · [Live DAC](../../sim/integrator-ci/probe-i533-post_dac.json) · [Input sampling](../../sim/integrator-ci/probe-i533-i106_post_v0p2.json)

### Source power around the first folding image

A separate linear-frequency sweep at 500 Hz spacing resolves both sidebands around 2.56 MHz. These source frequencies can reach the converter grading band after half-rate commutation. The table sums the two sidebands, each 1.2207 Hz to 20 kHz from the carrier. It reports source power across the held first-stage Ci. The pole, aperture and waveform during commutation determine how much reaches the converter input.

| Held power across first-stage Ci | Original | Chopper, either orientation |
|---|---:|---:|
| All flicker sources | 1.8315 × 10⁻¹¹ V² | 9.6021 × 10⁻¹² V² |
| XM1/XM2 flicker | 1.0653 × 10⁻¹¹ V² | 3.9886 × 10⁻¹² V² |
| XMN1/XMN2 flicker | 7.4688 × 10⁻¹² V² | 5.4720 × 10⁻¹² V² |
| XMP1/XMP2 flicker | 1.7831 × 10⁻¹³ V² | 1.3063 × 10⁻¹³ V² |
| All thermal and shot sources | 1.1825 × 10⁻¹¹ V² | 9.6467 × 10⁻¹² V² |

Driving the assembled gate pairs at 2.56 MHz confirms a path into DC at the loaded aperture. The two input quadratures give 0.991 V/V for the input pair, 0.773 V/V for the sinks and 1.304 V/V for the PMOS sources. These are norms of the signed DC increments across Ci per volt of differential gate drive, obtained at ±0.5 mV. They establish that noise at the first image can fold into band. Absolute mechanism power still depends on each device's noise generator and the rest of the images. [Input-pair image](../../sim/modulator-noise/probe-i533-image-pair-tt.json) · [Sink image](../../sim/modulator-noise/probe-i533-image-sinks-tt.json) · [Source image](../../sim/modulator-noise/probe-i533-image-sources-tt.json)

The two orientations agree to the digits shown. The static second-stage grade-band flicker and above-Nyquist thermal readings also agree with the production second stage within 0.0001 dB at nominal. [Reference image](../../sim/modulator-noise/probe-i533-image1-spectrum-reference.json) · [Straight image](../../sim/modulator-noise/probe-i533-image1-spectrum-straight.json) · [Crossed image](../../sim/modulator-noise/probe-i533-image1-spectrum-crossed.json) · [Stage two straight](../../sim/modulator-noise/probe-i533-q2-straight-tt.json) · [Stage two crossed](../../sim/modulator-noise/probe-i533-q2-crossed-tt.json)

### Converter-input noise under ideal polarity reversal

A matched calculation uses all integer and half-integer sampling images of each stage's simulated noise density through 100 GHz. It includes switch noise, the loop transfer and the quantized decimator response. The candidate calculation assumes exact reversal of the enclosed source groups and matched switch banks active on alternating cycles. Actual edge injection, variation of the transfer during integration and mismatch can change the result. The original circuit goes through the same model. [Equations and reproduction](../../sim/modulator-noise/README.md#converter-input-model-using-every-image-of-the-held-spectra) · [Six-spectrum comparison](../../sim/modulator-noise/probe-i533-ideal-images-tt.json)

| Both stages, converter-input V² at nominal | DR-009 line | Reference estimate | Chopper estimate | Change | Chopper margin |
|---|---:|---:|---:|---:|---:|
| Flicker | 1.43 × 10⁻¹⁰ | 1.132 × 10⁻⁸ | 9.841 × 10⁻¹¹ | −20.61 dB | +1.62 dB |
| Thermal and shot | 4.50 × 10⁻¹⁰ | 5.531 × 10⁻¹⁰ | 5.307 × 10⁻¹⁰ | −0.180 dB | −0.72 dB |

Within this model, first-stage flicker from the images alone falls from 1.238 × 10⁻¹⁰ to 9.576 × 10⁻¹¹ V² at the converter input. The thermal image term changes from 5.289 × 10⁻¹⁰ to 5.291 × 10⁻¹⁰ V². Most of the total thermal improvement comes from the baseband term.

The three enclosed pairs would contribute 6.038 × 10⁻⁹ V² of baseband flicker if held stationary. Leaving 30 dB of attenuation across that term, with folded power fixed, raises the candidate model to 1.044 × 10⁻¹⁰ V². The thermal estimate improves relative to the reference while remaining above its absolute allocation.

Allowing arbitrary correlation between the two modeled stage contributions gives [6.66 × 10⁻¹¹, 1.30 × 10⁻¹⁰] V² of candidate flicker and [5.00 × 10⁻¹⁰, 5.61 × 10⁻¹⁰] V² of candidate thermal and shot noise. Restricting covariance to the two XMB1 diodes bounds the absolute cross terms by 7.90 × 10⁻²² and 4.07 × 10⁻²⁴ V², respectively. All contributing source densities were classified. Their sum closed against the native total at each frequency to within 3.6 × 10⁻¹⁵ relative. For the first image, interpolation of the broad spectra agrees with the separate 500 Hz-spaced sweeps within 0.003 dB for thermal and flicker in every orientation. Doubling the passband quadrature from 257 to 513 points changed each of the three first-stage estimates by less than 0.001 dB. These checks cover numerical reduction. The switched-device noise grade remains open.

## Qualification and layout

The 45-corner flicker and thermal allocations, each source group's 30 dB suppression over 1.2207 Hz–20 kHz, the 0.1 dB sampled white-noise allowance and folded offset remain open. The grid is tt, ss, ff, sf and fs at 1.62, 1.80 and 1.98 V and −40, 27 and 125 °C. The following classifications cover every grid point. The nominal source-power decrease and the matched image model support budgets 2 and 3. The loaded, periodically switched noise transfer still needs confirmation at the converter input.

| DR-002 point | 1 · 30 dB all sources over the band | 2 · smaller folded flicker | 3 · ≤0.1 dB added sampled white noise | 4 · ≤10⁻⁴ residual | 5 · folded offset |
|---|---|---|---|---|---|
| tt, 1.80 V, 27 °C | Unresolved | Unresolved | Unresolved | Pass, both polarities | Unresolved |
| Each of the other 44 points | Unresolved | Unresolved | Unresolved | Unresolved | Unresolved |

The matched 1,024-clock nominal record covers three complete tone cycles and passes row 13. The six other transient anchors and the buffered 4,096-clock window remain unqualified. The reference already has unresolved thermal noise at all 45 corners and exceeds the row 11 swing limit at all seven long-record anchors. [Noise method](../../sim/modulator-noise/README.md) · [Transient baseline](../../sim/modulator-tran/record-long-ib10u.json)

Layout rework is required for the OTA geometry from #118, the integrator geometry from #119, the assembly under `layout/analog/` and the integration under `layout/top/`. The added input gates, switching drains, phase generation and MIM delay capacitor require placement, matching and clock routing. Extracted charge injection, parasitic loading, DRC and LVS belong to the revised geometry. The comparison circuit is kept in its own assembly while those checks and the schematic-level budgets are open.
