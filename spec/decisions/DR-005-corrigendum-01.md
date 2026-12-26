# DR-005 corrigendum 01 — nominal assembled OTA bias

Proposed for ratification on merge of the issue #532 change.

## Decision

Keep one 5 µA nominal DC current input at the modulator boundary. The two
identical `XMB1` diodes share that net, giving 2.5 µA nominally to each OTA
in the matched transistor simulation. DR-005's ±10% source accuracy applies
to the total. The per-device split under mismatch is uncharacterized.
Size and grade the assembled integrators at 2.5 µA per OTA. The 97.66 ns
aperture and 1e-4 settling target apply at this operating point.
[Modulator wiring](../../design/modulator/modulator.spice) ·
[OTA bias diode](../../design/ota/ota_fd.spice) ·
[Transient source](../../sim/modulator-tran/modulator_tran_long.cir)

## Settling and power evidence

At tt, 1.800 V and 27 °C, both full-cell fixtures exercise a nominal 0.9 V
differential output step. The table gives the simulated fraction of the
settled step remaining at the 97.66 ns aperture on each integrator revision.

| Per-OTA bias | Integrator netlist (SHA-256 prefix) | First stage, 0.1 pF per side | Second stage, 1.1 pF per side |
|---|---|---:|---:|
| 2.5 µA | Merged #147 and #129 (`6857c4ca`) | 9.075e-4 | 5.165e-2 |
| 5 µA | Historical #147 cell (`dee9bbd2`) | 8.580e-6 | 1.106e-4 |

The first load represents parasitics during integration. The second includes
a 1 pF allowance for the following stage. Its extracted load is still open.
At 5 µA per OTA the #147 cell met the target at 45/45 first-stage corners
and 12/45 second-stage corners. All 33 second-stage misses belong to that
historical sweep. Settling on the merged cell at 5 µA per OTA remains open.
[Nominal 2.5 µA probe](../../sim/integrator-settling/probe-i532-2p5uA-tt-cbffe78.json) ·
[Historical 5 µA grid](../../sim/integrator-settling/record-i147.json)

**Over the full DR-002 grid at 2.5 µA per OTA, neither stage meets the target
at any corner: the first stage 0/45 (`err_phase` 2.85e-4 to 3.14e-2), the
second 0/45 under its load bound (3.54e-2 to 2.75e-1), worst at
`fs`/1.620 V/−40 C for both.** Time to 1e-4 exceeds the 97.66 ns phase at all
90 points (104 to 154 ns and 164 to 259 ns). Both reference-validity gates
hold everywhere, so each is a real residual. `fs` is the outlier process.
Simulated on the batch fleet on the `cbffe78` cell, 2026-12-26.
[45-corner grid](../../sim/integrator-settling/record-i532-2p5uA-cbffe78.json) ·
[Per-corner results](../../sim/integrator-settling/README.md)

At the shared 5 µA boundary, the long assembled transient gives 0.478 mW
of row-13 analog power at tt and 0.408–0.587 mW across its seven anchors.
This includes VDDA and reference-source power. The #143 noise fixture gives
0.388–0.657 mW from VDDA alone across the 45 corners. The standalone tt OTA
draws 86.2 µA at 2.5 µA bias and 172.4 µA at 5 µA bias. For two OTAs the
implied increase is 0.310 mW at 1.8 V, an estimate for the alternative
10 µA boundary. That operating point has no assembled power or noise grade
here. At the selected bias the #143 noise grade applies directly.
[Long transient](../../sim/modulator-tran/record-long.json) ·
[Noise grid](../../sim/modulator-noise/record-i143.json) ·
[OTA bias comparison](../../sim/integrator-noise/screen-i143.json)

## Consequence for model B

The paired nominal DR-001 comparison uses the long transient's own 4096
clocks at −6 dBFS and 15 kHz. Its four-term Blackman–Harris window has
1250 Hz bins. Substituting the two stage transfers brings the seed-1 span
of each integrator within 10% of T. The SNDR leg is indeterminate in both
runs, with 11/20 seeds inside 3 dB before and 10/20 after.
[Paired nominal comparison](../../sim/bmodel/xcheck-settling-i532-2p5uA-tt-cbffe78.json)

**The fixed stage gains leave all seven DR-001 SNDR verdicts unchanged.**
At each anchor, model B applies two constant gains on every clock. Each comes
from the signed transfer of one 0.9 V step at 97.66 ns, with the 1.1 pF
per-side load bound for stage 2. Against the same transistor-level samples
and estimator, the five robust failures persist (both `ff`/1.980 V anchors,
`fs`/1.800 V/27 °C and both `ss`/1.620 V anchors). The `sf`/1.800 V/27 °C
and tt results stay indeterminate. The largest SNDR shifts are 0.31 dB at
seed 1 and 1.41 dB at an ensemble bound, against misses of 6.6 to 25 dB.
The integrator-span check passes at 3 of 7 anchors before and 4 after.

In the nominal long transient, absolute differences between successive
stage-2 output samples range from 0.000946 to 0.941492 V. The fixed gains
cannot represent settling that varies with step amplitude or integrator
state. Its contribution to the SNDR misses remains open. Both stages still
miss the 1e-4 settling target at every corner at the selected bias and loads.
[Nominal stage samples](../../sim/modulator-tran/samples-long/tt-1.800V-27C.json) ·
[Seven-anchor comparison](../../sim/bmodel/xcheck-settling-i532-2p5uA-cbffe78.json)
