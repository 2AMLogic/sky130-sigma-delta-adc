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

Simulated on the `cbffe78` cell at tt, 1.800 V and 27 °C. Both full-cell
fixtures receive a 0.9 V differential output step. The table gives the
fraction of the settled step remaining at the aperture.

| Per-OTA bias | First stage, 0.1 pF per side | Second stage, 1.1 pF per side |
|---|---:|---:|
| 2.5 µA | 9.075e-4 | 5.165e-2 |
| 5 µA | 8.580e-6 | 1.106e-4 |

The first load represents parasitics during integration. The second includes
a 1 pF allowance for the following stage. Its extracted load is still open.
In the standalone 5 µA sweep the first stage met the target at 45/45 corners
and the second at 12/45. Doubling the block bias would still leave 33 misses
under the second-stage load assumption. [Nominal 2.5 µA probe](../../sim/integrator-settling/probe-i532-2p5uA-tt-cbffe78.json) ·
[5 µA grid on the same cell](../../sim/integrator-settling/record-i147.json)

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
runs, with 11/20 seeds inside 3 dB before and 10/20 after. Each transfer
represents one large step. Its amplitude dependence during slew remains
uncharacterized. The nominal comparison leaves attribution of the five
robust anchor misses open pending the assembled-bias grid.
[Paired comparison](../../sim/bmodel/xcheck-settling-i532-2p5uA-tt-cbffe78.json)
