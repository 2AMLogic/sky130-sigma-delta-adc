# DR-022. Half-rate chopping of the first integrator OTA

Proposed for issue #533. The circuit under evaluation is `modulator_chop`. The production reference is `modulator` at `687548c`. Both use 10 µA of shared bias. This decision selects the circuit for verification. Qualification against DR-009 is open.

## Choice of technique

Use a differential input commutator and a second commutator at the output cascode drains. In one orientation both connections are straight. In the other both cross, preserving the signal polarity while reversing the contribution of offset generated inside the OTA. This encloses the input pair, NMOS sinks and PMOS sources. The first stage accounts for nearly the entire baseline flicker excess. Its converter-input allocation, shared with stage two, is 1.43 × 10⁻¹⁰ V². The nominal baseline is 1.133 × 10⁻⁸ V². [DR-009](DR-009-flicker-allocation.md) · [Baseline corner record](../../sim/modulator-noise/record-i539-ib10u.json)

The reference white-noise estimate already exceeds the allocation at nominal. Auto-zeroing would need another sampling capacitor, an acquisition interval and subtraction of an offset sample. Two independent samples of equal white variance give twice that variance after subtraction, a 3.01 dB cost at equal signal gain. Correlation changes this estimate and would need measuring in a CDS circuit. The chosen chopper avoids a second offset sample. Its real transmission gates contribute noise and move noise around clock harmonics. The allowed increase is 0.1 dB. CDS remains the alternative if the sampled white-noise or ripple tests reject chopping.

Derive two polarities at 2.56 MHz from the existing 5.12 MHz clock. A master latch acquires the complement in φ2. A delayed slave transfer in φ1 leaves the output connection stable throughout integration. The interlocked controls allow the previous connection to turn off before enabling the next. The two half-cycles carry opposite signs to the sampling aperture. At exact Nyquist the existing fourth-order CIC has a zero. Any imbalance that aliases to DC passes through that filter, so the DC component must be measured separately. [Decimator model](../../verification/decimator/model.py)

## Device and timing choices

The first input pair is 48/0.5 µm per device. Increasing width at the same length also reduces the high-frequency flicker available to fold. Each commutator uses four complementary transmission gates, with low-threshold NMOS 4/0.15 µm and PMOS 8/0.35 µm. The OTA's common-mode sense network stays on the external held outputs. The second integrator, both feedback coefficients, the comparator and the external clock interface use the reference circuit.

At 0.9 V the committed 10 mV switch probe measured 548 Ω for this gate geometry at tt/1.8 V/27 °C, inside the issue's nominal 840 Ω estimate. At ss/1.62 V/−40 °C it measured 2.81 kΩ. A resistance estimate alone cannot qualify white noise across corners. [Switch probes](../../sim/switch-probe/probe-i129.json)

Commutating as soon as φ1 rose reduced fitted charge retention to 0.953 per cycle in a driven nominal design probe. Moving the switch connections to the internal branches gave 0.948. Stage two is acquiring its sample at this edge. The selected circuit waits for this transient to settle using a 10.8 × 10.8 µm MIM capacitor discharged by an ibias-referenced 2/0.5 µm NMOS. Its control crossed half supply about 45 ns after the loaded φ2 falling edge in the nominal probe. The fitted retention recovered to 0.99844 versus 0.99839 for the reference. These are short-window fits of the voltage across the two first-stage feedback capacitors with the real clock, DAC, comparator and second-stage load. [Driven comparison](../../sim/modulator-noise/probe-i533-clocked-signal.json)

## Nominal evidence

All values below are transistor-level simulations at tt/1.800 V/27 °C. The integrating-phase single-OTA fixtures use 5 µA. The assembled fixtures use 10 µA shared.

| Check | Reference | First-stage chopper |
|---|---:|---:|
| First-integrator residual at 97.66 ns, 0.1 pF per side | 2.88 × 10⁻⁶ | 4.56 × 10⁻⁵ straight, 7.86 × 10⁻⁶ crossed |
| Static stage-one flicker across Ci from 2.56 MHz to 100 GHz | 4.087 × 10⁻⁹ V² | 2.308 × 10⁻⁹ V² in both orientations, −2.48 dB |
| Static stage-one thermal + shot across Ci from 1 Hz to 20 kHz | 5.940 × 10⁻¹² V² | 4.839 × 10⁻¹² V², −0.89 dB |
| Static stage-one thermal + shot across Ci from 2.56 MHz to 100 GHz | 1.694 × 10⁻⁸ V² | 1.636 × 10⁻⁸ V², −0.15 dB |
| Held-phase OTA gain | 56.74 dB | 58.62 dB in both orientations |
| Standalone quiescent VDDA current including bias | 172.39 µA | 173.83 µA in both orientations |
| Assembled VDDA + reference power, 40 complete clocks of the 15 kHz stimulus | 0.78572 mW | 0.80117 mW, +15.45 µW |

Both settling steps passed the 10⁻⁴ limit and both reference-validity gates. In each test the measured select differential exceeded 0.99 of the rail throughout φ2. The held-noise calculation includes switch devices. Its upper-frequency integral measures available source noise before aperture sampling. Under half-rate modulation the neighborhoods of odd multiples of 2.56 MHz can land at DC, including frequencies just below the first Nyquist edge. The switched aperture and shared-bias cross term are needed to refer these powers to the converter input. [Settling](../../sim/integrator-settling/probe-i533-chopped-tt.json) · [Straight spectrum](../../sim/modulator-noise/probe-i533-held-straight-tt.json) · [Crossed spectrum](../../sim/modulator-noise/probe-i533-held-crossed-tt.json)

### Clocked offset measurements

At the falling 1.3 V crossing of φ2, a ±0.5 mV differential gate stimulus gave the following signed response. The third column compares the mean per-cycle increment across Ci with the identical OTA held straight. The last two columns describe the differential first-stage output sampled at the same instants. Each measurement uses both signs, 16 discarded clocks after applying the offset and 32 clocks of data. The signal and both DAC reference levels are at VCM during this diagnostic.

| Stimulated devices | Chopped mean increment | Reduction from fixed polarity | Mean sampled output | Nyquist peak |
|---|---:|---:|---:|---:|
| XM1/XM2 | −0.273 µV/cycle | 65.1 dB | +216 µV | 779 µV |
| XMN1/XMN2 | −0.390 µV/cycle | 59.0 dB | +170 µV | 548 µV |
| XMP1/XMP2 | −0.378 µV/cycle | 63.9 dB | +298 µV | 933 µV |

These results resolve a polarity reversal in each source group. The nonzero mean held voltage includes charge already stored on Ci. This short window cannot separate startup charge, slowly decaying charge and rectified offset, or resolve a spectrum down to 1.2207 Hz. The folded-offset and full-band suppression criteria remain unresolved. [Input pair](../../sim/modulator-noise/probe-i533-offset-pair-tt.json) · [NMOS sinks](../../sim/modulator-noise/probe-i533-offset-sinks-tt.json) · [PMOS sources](../../sim/modulator-noise/probe-i533-offset-sources-tt.json)

## Qualification and layout

The 45-corner flicker and thermal allocations, each source group's 30 dB suppression over 1.2207 Hz–20 kHz, the 0.1 dB sampled white-noise allowance and folded offset remain open. The nominal settling point passes in both orientations. The other 44 settling points need the batch run. The nominal short-window power comparison covers part of a tone cycle. Row 13 uses complete transient anchor records. The reference already has unresolved thermal noise at all 45 corners and exceeds the row 11 swing limit at all seven long-record anchors. [Noise method](../../sim/modulator-noise/README.md) · [Transient baseline](../../sim/modulator-tran/record-long-ib10u.json)

Layout rework is required for the OTA geometry from #118, the integrator geometry from #119, the assembly under `layout/analog/` and the integration under `layout/top/`. The added input gates, switching drains, phase generation and MIM delay capacitor require placement, matching and clock routing. Extracted charge injection, parasitic loading, DRC and LVS belong to the revised geometry. The comparison circuit is kept in its own assembly while those checks and the schematic-level budgets are open.
