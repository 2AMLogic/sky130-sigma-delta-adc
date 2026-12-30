# ota_fd — sizing trace

Fully-differential folded-cascode OTA with continuous-time CMFB (resistive
common-mode sense), 1.8 V core devices only. Schematic `ota_fd.sch`, symbol `ota_fd.sym`, netlist
`ota_fd.spice` (`klt netlist --block`; `--check` gates drift). Ports:
`vdda vssa inp inn outp outn vcm ibias`.

**Labelling.** *spec* = a ratified row/section; *DR-n* = a decision record;
*hand-calc* = arithmetic here, not simulated. The historical OTA smoke and full-grid settling benches below
drive one OTA at 5 µA. The assembled block drives two OTAs from that same
total current. At tt, 1.800 V and 27 °C, the isolated OTA step fixture leaves
2.236% of the step at 2.5 µA and 2.592e-7 at 5 µA, simulated. Loaded into the
integrator cell at 2.5 µA per OTA, the first stage misses 1e-4 at all 45
DR-002 corners (2.85e-4 to 3.14e-2) and the second at all 45 under its load
bound (3.54e-2 to 2.75e-1): the assembled operating point does not close
with this sizing. [Bias screen](../../sim/integrator-noise/screen-i143.json) ·
[Loaded grid](../../sim/integrator-settling/record-i532-2p5uA-cbffe78.json) ·
[DR-005 corrigendum 01](../../spec/decisions/DR-005-corrigendum-01.md)

**Since [DR-005 corrigendum 02](../../spec/decisions/DR-005-corrigendum-02.md)
the assembled block runs each OTA at 5 µA**; the 2.5 µA results above are the
previous operating point. Devices are unchanged. Loaded into the integrator
cell at 5 µA, the second stage passes 45/45 at its assembled load (comparator
plus 0.12 pF, worst 6.38e-5,
[corrigendum 03](../../spec/decisions/DR-005-corrigendum-03.md); 13/45 under the
earlier 1.1 pF bound); the first stage passes 45/45 (worst 5.17e-5,
[record](../../sim/integrator-settling/record-i539-5uA-int1-6857c4ca.json)). Seven-anchor
transient `P_ana` is 0.680–0.936 mW (simulated).

`sky130-opamp` numbers are sanity bounds only (DR-003).

## Boundary inputs (DR-005)

| Input | Value | Source |
|---|---|---|
| `VCM` (inputs, `vcm` pin) | 0.9 V | DR-005 |
| Modulator `ibias` | 10 µA total, ±10% source accuracy | DR-005 corrigendum 02 |
| Current into each `MB1` | 5 µA nominal in the assembled block | two matched bias diodes |
| Supply `vdda` | 1.8 V (+/-10 %) | spec row 12 |

## Requirement trace to the 97.7 ns phase (hand-calc, not simulated)

- Phase: `1 / (2 * 5.12 MHz)` = 97.66 ns (spec row 5).
- `Cs` = 1 pF planning value (spec §5.3); model coefficient C1 = C2 = 0.5
  (`sim/bmodel/model.py:41-42`) gives `Ci` = `Cs` / 0.5 = 2 pF.
- Input parasitic at the summing node: `M1` gate, 2/3 * W * L * Cox with
  Cox ~ 8.4 fF/um2 (hand-calc) = 22 fF, plus overlap ~ 10 fF: `Cp` ~ 0.035 pF.
- Feedback factor in the integrate phase. **This trace was first written
  against one `Cs` on the summing node, `beta = Ci / (Ci + Cs + Cp)`
  = 2 / 3.035 = 0.66. That is not the load the integrator cell presents**: in
  the integrate phase both the input and the DAC sampling cap sit on the
  summing node (`design/integrator/SIZING.md`), so the real feedback factor is

      beta = Ci / (Ci + 2 Cs + Cp) = 2 / 4.035 = 0.496

  Restated against beta = 0.496 (issue #92):
- Effective load per side: the series `Ci * (2 Cs + Cp) / (Ci + 2 Cs + Cp)`
  = 1.009 pF plus ~0.1 pF output parasitics, plus the next stage's `Cs` (1 pF)
  only when the stage phasing puts it there: `CL,eff` ~ **2.11 pF** with it
  (case A) and ~**1.11 pF** without (case B). The 1.8 pF above was the beta =
  0.66 equivalent of case A.
- Settling target: 0.01 % (the starting level DR-005 uses for the reference
  node) needs ln(1e4) = 9.2 time constants, so `tau <= 97.7 / 9.2` = 10.6 ns.
  `tau = CL,eff / (beta * gm)` gives
  `gm >= 2.11 pF / (0.496 * 10.6 ns)` = **402 uS** (case A) and
  `gm >= 1.11 pF / (0.496 * 10.6 ns)` = **211 uS** (case B), against the
  **257 uS** the beta = 0.66 trace asked for. The beta correction raises the
  case-A requirement by 1.6x. At the standalone
  5 µA point, 631 µS meets both requirements. At the assembled bias, 366.6 µS
  meets only case B in this linear estimate. (`design/integrator/SIZING.md` quotes 449 / 236 uS for
  the same two cases: that table charges the switch time constant to the OTA
  budget first, leaving `tau <= 9.45 ns`. Same calculation, different split.)
- **`ota_fd` itself is unchanged by issue #92.** The 1.620 V non-settling the
  integrator cell showed was traced to the cell's `vcm`/summing-node switches,
  not to the OTA: with those switches made ideal, the same `ota_fd` settles to
  2.85e-6 at `sf`/1.620 V/-40 C and 9.86e-7 at `ss`/1.620 V/-40 C in the
  integrator bench (simulated, one corner each; bench
  `sim/integrator-settling/run_variants.py`, results in `variants-i92.json`).
  `ota_fd.spice` is byte-for-byte the netlist `sim/ota-settling/record-i51-rcm2M-cff100f.json` passed 45/45 on,
  `sha256` `7f4724e9631c05760bc98d161100c41b06928b98e0526c027e6a9271d70f7977`, so **that standalone 5 µA record still stands and `sim/ota-settling` was not
  re-run** -- there is nothing in this block for it to re-measure.
  `sim/integrator-settling/record-i92.json` carries the same digest in its
  `ota_netlist_sha256` field.
- Initial choice (before the settling record): `Iin` = 18-20 uA per input
  device at gm/Id ~ 15 gives gm ~ 270-300 uS (hand-calc from a single-device
  gm/Id probe); at 300 uS: tau = 9 ns, 10.8 tau in 97.7 ns, linear settling
  error ~ 2e-5. That linear-only estimate omitted slew; the settling record
  (below) is what sized the final currents. At 5 µA bias, `Iin` = ~36 uA
  (smoke OP) per input device, `gm(M1)` ~ 631 uS.
- **Standalone step settling at 5 µA passes at all 45 simulated corners.**
  `sim/ota-settling/record-i51-rcm2M-cff100f.json` (transistor-level,
  ngspice, DR-002 full grid as one `klt sim` request on the batch fleet, job
  `klt-sim-3d1c5abb801b`; see its `notes` for the fleet caveats): with the
  0.45 V per-side worst-case step in the closed-loop integrate configuration
  above, the residual error 97.66 ns after the step is at most 6.8e-5
  (`sf`, 1.62 V, 125 C; target 1e-4) and 8.8e-9 at best; the output reaches
  within 0.2 to 1.0 % of the ideal final step (`step_err_vs_ideal`, finite DC
  gain). The failing record it replaces as the open item is kept:
  `sim/ota-settling/record.json` (0.5 to 1.3 of the step left at every corner).
  What changed, and why (causes were first seen in single-corner probes):
  1. *CM sense made linear.* The square-law `MCS1`/`MCS2` pair turned a large
     differential swing into a common-mode error and the CM ran away. `MCS`
     (2x one old sense device) now senses `cmx`, the average of `outp`/`outn`
     through `Rcm1`/`Rcm2`.
  2. *Slew.* In a folded cascode each side slews at about `Itail / 2 / CL,eff`
     (up-going side limited by `Ip - Ibottom`, down-going by `Ibottom - (Ip - Itail)`;
     the two sum to `Itail`). The old 40 uA tail and 20 uA branches gave
     ~10 V/us per side against ~0.78 V of travel (0.45 V ideal plus the
     step's capacitive feedthrough, which sends the outputs ~0.65 V the wrong
     way first). The tail is now 80 uA (`MT` x16, `M1`/`M2` W 16), top sources
     80 uA (`MP` x8), bottom sinks 40 uA (`MN` x8) with cascodes at 40 uA, so
     each side slews at ~20 V/us and the step is linear by ~60 ns.
  3. *CM-loop compensation.* See "CMFB sense and stability" below.
  The small-step case still settles as before; the sizing intent
  (gm >= 257 uS, `beta` = 0.66) is met with margin: the smoke check reports
  `gm(M1)` ~ 631 uS (bias-point number, not a GBW claim).

## Swing vs spec §5.4 (hand-calc from the smoke-check bias point; measured by `sim/ota-swing`, see below)

At the smoke operating point the output cascodes have Vds margins
(Vds - Vdsat) of about 0.57 V (PMOS) and 0.64 V (NMOS), so each output sits
inside roughly 0.26 V to 1.47 V: about +/-0.57 V around 0.9 V per side,
~2.3 V peak-to-peak differential of static headroom. That comfortably exceeds
the ~1.39 Vpp `sky130-opamp` figure §5.4 compares against, but it is headroom
read from one bias point. **The measured record disagrees with it away from
nominal corners**: `sim/ota-swing/record.json` (issue #331, DR-002 anchor set,
closed-loop integrate-phase configuration, both integrator loads) puts the 3 dB
gain-compression point at 2.3-2.6 Vpp differential at the ff/125 C, fs, tt and sf
anchors (ff/-40 C has none: the gain has not fallen 3 dB by 2.8 Vpp)
but at only 1.75 Vpp (`ss`/1.62 V/-40 C) and 1.26 Vpp (`ss`/1.62 V/125 C),
where the gain at the swings the c0p3 modulator actually records (2.27-2.53
Vpp) has collapsed by 15-20 dB. The ~2.3 Vpp hand figure holds only near
nominal; step 3 of the operator ruling on #148 applies (the simulated result
does not back the per-node section 5.4 clarification, reported there, no
decision record written).

## Assembled bias and power

The assembled bias is now 5 µA per OTA (DR-005 corrigendum 02). Simulated
`P_ana` including the reference sources is 0.787 mW at tt and 0.680–0.936 mW
over the seven DR-002 anchors, against the 1 mW of row 13.
[DR-005 corrigendum 02](../../spec/decisions/DR-005-corrigendum-02.md)

**Assembled noise and supply draw at 10 µA, 45 corners (simulated):** 1/f
fails at 45/45 (−17.5 to −20.4 dB); thermal + shot is unresolved at 45/45
(point estimate over its line at 29). VDDA draw alone is 0.660–1.008 mW, over
the 1 mW of row 13 at `fs`/1.980 V/125 C. The seven-anchor transient `P_ana`
is 0.680–0.936 mW (worst `ff`/1.980 V/125 C); all 7 anchors fail the row 11
swing limit and none is cross-checked against model B.
[Noise record](../../sim/modulator-noise/record-i539-ib10u.json) ·
[transient record](../../sim/modulator-tran/record-long-ib10u.json) ·
[cross-check](../../sim/bmodel/xcheck-record-long-ib10u.json)

At tt, 1.800 V and 27 °C the simulated input-pair device `gm` is 366.6 µS
at the assembled 2.5 µA bias and 631.1 µS at the standalone 5 µA point.
VDDA draw per OTA, including the bias, is 86.2 µA (155 µW) and 172.4 µA
(310 µW), respectively. The assembled long transient gives 0.478 mW at tt
including the reference sources, against the 1 mW row-13 target.
[Bias sweep](../../sim/integrator-noise/screen-i143.json) ·
[Assembled power and load comparison](../../spec/decisions/DR-005-corrigendum-01.md)

The earlier 100 µA (181 µW) sizing missed settling. Doubling the tail and
branch currents produced the 172 µA standalone design point. The CMFB and
bias legs account for about 25 µA of that total. The standalone smoke bench
accepts 100–250 µA at its 5 µA input. [Smoke bench](../../sim/ota-op-smoke/run_op.py)

## Device sizes

Dimensions are in µm. Widths are per finger, with `nf` = 1. The currents below
use mirror ratios at the standalone 5 µA point. “OP” gives the simulated
smoke-check value.

| Device | W / L x mult | Role | Source of size |
|---|---|---|---|
| `MB1` | 2 / 0.5 x 1 | bias diode, 5 uA | unit device; ibias DR-005; density from gm/Id probe (hand-calc) |
| `MT` | 2 / 0.5 x 16 | input tail, 16 x 5 = 80 uA (OP 72) | mirror ratio of `MB1`; tail sets slew, `Itail/2/CL,eff` per side (settling record) |
| `M1`, `M2` | 16 / 0.5 x 1 | input pair, ~40 uA each (OP 36) | doubled with the tail to keep gm/Id (gm(M1) OP 631 uS, trace needs >= 257 uS); L = 0.5 for gm/Id and Cp. Cp is hand-calc'd as 35 fF for W = 8; W = 16 puts it near 70 fF (not re-run in the bench, which keeps 35 fF) |
| `MN1`, `MN2` | 2 / 0.5 x 8 | bottom sinks, 40 uA (OP 35.6) | 8 x `MB1`; branch current sets the slew (settling record) |
| `MNC1`, `MNC2` | 7 / 0.5 x 2 | NMOS cascodes, 40 uA | scaled with the branch current, same bias leg C (OP margin 0.64 V) |
| `MP1`, `MP2` | 10 / 0.5 x 8 | top sources, 80 uA, gate = `cr` (OP 71.8) | `Ip` = `Itail` for full steering; 16 x `MCPS`, so the CMFB mirror still lands near the needed Vsg (OP `cr` ~ 0.73 V) |
| `MPC1`, `MPC2` | 10 / 0.5 x 4 | PMOS cascodes, 40 uA | PMOS density from a pfet probe (hand-calc), scaled with the branch (OP margin 0.57 V) |
| `MBP1`, `MBN1` | 5 / 0.5, 2 / 0.5 | bias leg B: PMOS diode `vbpd`, 5 uA | 1 x `MB1` current (hand-calc) |
| `MBP2`, `MBCN` | 5 / 0.5; 0.42 / 1.0 | leg C: `vcn` from a narrow diode | W/L ~ 1/4 of the cascode, so Vds(`MN`) ~ Vdsat + margin (hand-calc; tuned against OP margins) |
| `MBCP`, `MBN2` | 0.42 / 0.6; 2 / 0.5 | leg D: `vcp` from a narrow PMOS diode | same rule for the PMOS side (hand-calc; tuned against OP margins) |
| `MCS` | 2 / 0.5 x 2 | CMFB sense, gate `cmx` | one device equal to `MCR`, balance at `cmx` = `vcm`; replaces the old `MCS1`/`MCS2` pair (see below) |
| `Rcm1`, `Rcm2` | `res_xhigh_po_0p35` L = 350 | `outp`/`outn` to `cmx`, ~2 Mohm each | CM average onto a gate-only node (no DC current); L from a one-point resistance probe, 5.7 kohm/um (hand-calc) |
| `Cff1`, `Cff2` | `cap_mim_m3_1` 7.07 x 7.07 | across each `Rcm`, ~100 fF | keeps the sense wideband so `Rcm` x gate cap is not a pole inside the CM loop (see below) |
| `MCR` | 2 / 0.5 x 2 | CMFB reference, gate `vcm` | 2 x one sense device, balance at output CM = `vcm` (hand-calc) |
| `MCT` | 2 / 0.5 x 2 | CMFB tail, 10 uA | 2 x `MB1` (hand-calc) |
| `MCPS`, `MCPR` | 5 / 0.5 x 1 | CMFB mirror load | 1:1 mirror (hand-calc) |
| `Rz` | `res_high_po_0p35` L = 4.5 | in series with `Ccm`, ~5.5 kohm | LHP zero for CM-loop phase margin (AC probe sweep, below; resistance from a one-point probe) |
| `Ccm` | `cap_mim_m3_1` 44.2 x 44.2 | `cr` to `vdda` via `Rz`, ~3.9 pF | CM-loop compensation. 0.5 pF (the old value) and 1-2 pF were unstable or ringing in transient probes; ~4 pF is ~7.7 x the old cell area (~1950 um2 at ~2 fF/um2, hand-calc) |

## CMFB sense and stability (simulated probes; hand-calc where stated)

*Why not widen the old sense pair.* `MCS1`/`MCS2` (gates on `outp`/`outn`)
sensed `outp + outn` through a square law; a differential swing therefore
looked like a common-mode shift. Resizing cannot remove that (the error does
not depend on W/L), so the sense was made linear: `Rcm1`/`Rcm2` average the
outputs onto `cmx`, which drives one sense device equal to `MCR`.

*Gain budget (single-corner AC probe, not a recorded result).* The resistors
load each output for the differential signal, since `cmx` is a virtual
ground there. Open-loop differential gain at 100 Hz into 1.8 pF per side:

| Case | A0 (dB) | GBW (MHz) |
|---|---|---|
| old sizing, gate sense (probe) | 62.4 | 25 |
| `Rcm` = 200 kohm each (probe) | 40.9 | 52 |
| `Rcm` = 1 Mohm each (probe) | 52.8 | 52 |
| **final, `Rcm` = 2 Mohm, tt / 27 C / 1.8 V** (probe) | **56.7** | 49 |
| final, ss / 125 C / 1.62 V (probe) | 54.8 | 39 |

So the resistive sense costs ~6 dB of DC gain against the old sizing (the
higher branch currents and the cascode output resistance give back part of
it). 200 kohm would have cost ~21 dB and a 1.4 % static step error; 2 Mohm
was chosen as the largest value that still gives CM-loop phase margin (next
paragraph) with a practical resistor length. The modulator behavioural model
carries `dc_gain` (`sim/bmodel/model.py`); whether ~55 dB is enough against
the 80 dB target is a T-tier check, **not decided here**.

*CM-loop stability (AC probe with the loop broken at `cr`, not a recorded
result).* The loop has ~105 dB of DC gain (output node and `cr` node both near
integrators), so it needs a zero. The probe sweep, fs / -40 C / 1.98 V (the
tightest corner) unless noted:

| Change | Phase margin |
|---|---|
| `Ccm` 0.5 pF, no `Rz`, `Rcm` = 200 kohm (tt) | negative (transient oscillates) |
| `Ccm` 3.9 pF, `Rz` 5.5 kohm, `Rcm` = 200 kohm | ~30 deg |
| same with `Rz` ~ 8.6 kohm | ~2 deg (HF loop gain stays above 0 dB) |
| `Rcm` = 1 Mohm, no `Cff` | negative (sense pole `Rcm` x gate cap) |
| `Rcm` = 1 Mohm + `Cff` 100 fF | ~56 deg |
| **final: `Rcm` = 2 Mohm, `Cff` 100 fF, `Ccm` 3.9 pF, `Rz` 5.5 kohm** | **~56 to 61 deg** (tt, ss/125 C/1.62 V, fs/-40 C/1.98 V, ff/-40 C/1.98 V; fu 20 to 30 MHz) |

The first full-grid attempt (`Rcm` = 200 kohm, no `Cff`; 41 of 45 points
passed, the four failures were -40 C corners at 1.2e-4 to 1.8e-4 from CM
ringing) is why `Cff` and the larger `Rcm` exist. That intermediate run is not
kept as a record: it was a different netlist from the one committed here.
CMFB stability as a recorded multi-corner result (loop-gain sweep, step into
the CM) is still owed.

## Smoke-check result (what it does and does not say)

`python3 -I sim/ota-op-smoke/run_op.py` (record in `sim/ota-op-smoke/record.json`,
regenerated for the current netlist): output common mode 0.8998 V at `VCM` =
0.9 V with zero differential input (the CMFB loop finds the DR-005 common
mode), all 23 transistors in saturation (smallest Vds - Vdsat margin 64 mV,
on `MN1`/`MN2`; 82 mV on `MP1`/`MP2`), `I(vdda)` 172.4 uA. That is the whole
claim: a sane bias point at one corner.

## Not simulated (owed)

Recorded open-loop gain and GBW (the table above is probe-only), phase margin
of the amplifier, CMFB loop stability and gain as a recorded multi-corner
result, PSRR, CMRR, input offset, noise (amplifier share of the §5.3 thermal
budget; the nominal-grid swing record above leaves Monte Carlo swing
uncovered), corner power, Monte Carlo, layout
and parasitics (including the resistor and capacitor parasitics of `Rcm`,
`Cff`, `Rz`, `Ccm`). The step-settling bench uses ideal switches, ideal
Cs/Ci and a fixed 35 fF summing-node parasitic; it does not include the
larger `M1`/`M2` gate capacitance or a behavioural-model cross-check.

## First-stage chopper candidate (#533)

`ota_chop` uses a 48/0.5 µm input pair and complementary low-threshold
4/0.15 µm NMOS and 8/0.35 µm PMOS switches at the inputs and output drains.
The input-pair gate area grows by 32 µm² across the two devices. At 0.9 V
the selected switch measured 548 Ω at nominal in the #129 DC test. The
additional 10.8 × 10.8 µm MIM capacitor delays commutation into φ1 to
preserve the stored differential charge. Its discharge leg takes its gate
bias from the shared mirror. An additional 4/0.15 µm PMOS and 2/0.15 µm
NMOS form an inverter between the master storage latch and the slave
transmission gate. It prevents the slave from overwriting the master when
the delayed phase asserts. The held nominal operating point draws
173.83 µA from VDDA versus 172.39 µA in the reference OTA. In the matched 1,024-clock nominal run, the assembled VDDA plus reference power rose from 0.78759 to 0.80290 mW (+15.30 µW), leaving 197.1 µW under row 13. [Buffered power record](../../sim/modulator-tran/record-short-i533-buffered-tt.json) · [Production control](../../sim/modulator-tran/record-short-i533-reference-tt.json) [Technique and budget evidence](../../spec/decisions/DR-022-first-integrator-chopper.md)
