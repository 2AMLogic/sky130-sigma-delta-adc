#!/usr/bin/env python3
"""Regenerate the decks and requests of the assembled noise bench (issue #143).

    python3 -I sim/modulator-noise/make_request.py

Everything the bench claims is derived here and written into the decks and the
requests, so a committed request is the bench: the record names its sha256.
See README.md for what the numbers mean.

Three variants, all on the assembled `design/modulator/modulator.spice`:

`q1`, `q2`  small-signal `.noise` of the static phi2 (integrate) state at the
            assembled bias, one output each: the accumulating increment of
            integrator 1 (`v(nqci1)`) and of integrator 2 (`v(nqci2)`), read
            across that stage's `Ci` exactly as `sim/integrator-noise`'s
            `ampq` reads the first stage.
`clk`       a short transient of the same circuit under its real clock, for
            the loaded phi2 pulse width (the noise aperture) and the assembled
            analog power.
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from settling_common import measurement as e, request  # noqa: E402

FS_HZ = 5.12e6                 # spec row 5
TPER = 1.0 / FS_HZ             # 195.3125 ns
FOUT_HZ = 80e3                 # spec row 6
BW_HZ = 2.0e4                  # spec row 1
OSR = 128                      # spec row 4
F0_HZ = FOUT_HZ / 2.0 ** 16    # DR-009 grading-band lower edge, 1.2207 Hz
NYQ_HZ = FS_HZ / 2.0

F_LO, F_HI = 1.0, 1e11         # swept band, as sim/integrator-noise
F_TRUNC = (1e9, 1e10)
PTS_PER_DECADE = 20
NATIVE_TOL, TRUNC_TOL = 1e-2, 1e-1

IBIAS_A = 5e-6                 # DR-005 corrigendum 01: the block's one bias current (historical bench)
IBIAS_NEW_A = 10e-6            # DR-005 corrigendum 02 (issue #539): 5 uA per OTA


def bias_suffix(ibias_a=IBIAS_A):
    """File-name suffix of a bias variant; the 5 uA bench keeps its committed names."""
    return "" if ibias_a == IBIAS_A else f"_ib{ibias_a * 1e6:g}u"

# Spot densities across the grading band. Integrator-2 noise is differentiated
# once by the loop (84 dB across the band), so its band integral alone cannot
# be propagated: the spectrum is read at these points and integrated against
# the loop weight (loop_model.py).
SPOT_HZ = (F0_HZ, 3.16, 10.0, 31.6, 100.0, 316.0, 1e3, 3.16e3, 1e4, BW_HZ)

# Leaves asked for by name, per band: every flicker leaf in the two bands that
# matter and the leading thermal leaves above Nyquist. A leaf reduced to
# exactly zero is not listed, so the flicker lists are complete.
TOP_FLICKER, TOP_THERMAL = 120, 160

# Transient (loaded phi2 pulse and power). The clock starts at 10 ns as in
# sim/modulator-load-check; the measurements look at cycles 3..5, after the
# clkgen's own start-up.
TCLK0 = 10e-9
TEDGE = 0.2e-9
PW_CLK = TPER / 2.0 - TEDGE
# The window starts mid-cycle with phi2 low (clk high), so the first edge
# read is a phi2 rise, and spans two whole clock periods: two phi2 pulses.
T_MEAS0 = TCLK0 + 3.5 * TPER     # 693.6 ns
T_TRAN_END = TCLK0 + 6.5 * TPER  # 1280.9 ns: three clk rising edges in the window
T_STEP = 0.1e-9
PHI2_HALF = {"frac_of": "vdda", "fraction": 0.5}     # the conventional pulse width
PHI2_COND_V = 1.3                                   # vcm + ~Vth of the lvt NMOS phi2 switches
CYCLES_MEASURED = 2

DECK_BODY = """* Assembled modulator noise bench (issue #143) -- circuit body for `klt sim`
* (no .lib/.control/.end: klt sim owns those; corner = process/temp/Vdda).
* Generated from this template by make_request.py -- edit the template, not the deck.
*
* Circuit under test: design/modulator/modulator.spice (clkgen + 2x integrator
* + comparator + latch) with design/ota/ota_fd.spice and
* design/modulator/comparator/comparator.spice, the include list
* design/modulator/README.md "Consuming the netlists" prescribes.
*
* Boundary (DR-005, all ideal and noiseless): VCM 0.9 V, VREFP/VREFN 1.5/0.3 V,
* and the ONE ibias current of the block, @IBIAS_UA@ uA into the node both OTAs' XMB1
* diodes share. @BIASNOTE@
*
* @VARIANTNOTE@
"""

BIAS_SOURCES = """Vdda vdda 0 1.8
Vvcm vcm 0 0.9
Vrefp vrefp 0 1.5
Vrefn vrefn 0 0.3
Ibias vdda ibias @IBIAS_UA@u
Xmod vdda 0 vinp vinn vrefp vrefn vcm ibias clk bs modulator
"""

NOISE_PROBES = """* ---- probes: ideal linear VCVSs, noiseless and non-loading ----
* nqci1 / nqci2: the differential voltage across each stage's two Ci,
* (voutp - sump) - (voutn - sumn). Ci times this voltage is the charge on Ci,
* i.e. the integrator's state, so it is the per-cycle increment that the next
* phi1 reset leaves behind -- the accumulating read of sim/integrator-noise.
Eq1p nq1p 0 xmod.o1p xmod.xi1.sump 1
Eq1 nqci1 nq1p xmod.xi1.sumn xmod.o1n 1
Eq2p nq2p 0 xmod.o2p xmod.xi2.sump 1
Eq2 nqci2 nq2p xmod.xi2.sumn xmod.o2n 1
"""

NOISE_STATE = """* AC 1 on Vinp: ngspice's `noise` command aborts ('ac input not found')
* without an AC value on the named input source. Only `onoise` is read; in the
* phi2 state vinp has no path to either output, so the `inoise` spectrum
* referred back to it is meaningless here and unused.
* Stimulus bias as sim/integrator-noise: vin diff = +0.6 V (1.2 / 0.6 V). In
* phi2 the reference sampling switches are open, so the DAC state the latch
* holds is not connected to the integrating nodes and does not enter here.
Vinp vinp 0 1.2 AC 1
Vinn vinn 0 0.6
* static clock state: clk low makes the real clkgen hold phi1 low and phi2
* high (both integrators in their integrate phase), the state a small-signal
* `.noise` run needs. clkgen's delay lines sit at their DC operating points.
Vclk clk 0 0
* Bench-only DC stabilization, as sim/integrator-noise: in phi2 the summing
* nodes see only capacitors and gates. Lf = 1e12 H is a short at DC (each OTA
* biases in unity feedback with its output at the CMFB common mode) and
* 6.3e12 ohm at 1 Hz, open everywhere the noise is integrated.
Lf1p xmod.xi1.sump xmod.o1p 1e12
Lf1n xmod.xi1.sumn xmod.o1n 1e12
Lf2p xmod.xi2.sump xmod.o2p 1e12
Lf2n xmod.xi2.sumn xmod.o2n 1e12
*
* Starting guess for the DC operating point: the two OTAs' internal nodes at
* their tt / 1.800 V / 27 C integrate-phase values, the integrating nodes at
* VCM, and the latch and comparator in their held state. These are initial
* guesses only (a nodeset has no effect on a converged solution). Without them
* the DC solve of the assembled cell lands in a second, railed common-mode
* solution of the CMFB loop at some corners and fails altogether at others;
* gmin must stay at its default, because a larger one shunts the capacitive
* feedback at the band's lower edge and manufactures 1/f^2 noise.
@NODESETS@
"""

# The tt / 1.800 V / 27 C integrate-phase operating point, printed by a local
# `op` of this deck with the OTAs left to find it alone at that corner.
OTA_OP_V = {"cmx": 0.8998, "cr": 0.7758, "cs": 0.7919, "ct": 0.2218, "fa": 1.6592,
            "fb": 1.6592, "nz": 0.7758, "sa": 0.1211, "sb": 0.1211, "tail": 0.2195,
            "vbpd": 0.7855, "vcn": 0.8027, "vcp": 0.6089}
HELD_OP_V = {"ibias": 0.669, "xmod.q": 1.8, "xmod.qb": 1.8, "xmod.outp": 1.8, "xmod.outn": 1.8,
             "xmod.xcmp.clkt": 0.0, "xmod.xcmp.outp1": 1.0, "xmod.xcmp.outn1": 1.0,
             "xmod.xcmp.tail2": 0.79, "xmod.xcmp.tailp": 0.18,
             "xmod.phi1": 0.0, "xmod.phi1b": 1.8, "xmod.phi1e": 0.0, "xmod.phi2": 1.8}


def nodesets():
    """The `.nodeset` lines of the noise decks, one node group per line."""
    lines = []
    for xi, outs in (("xi1", ("o1p", "o1n")), ("xi2", ("o2p", "o2n"))):
        lines.append(".nodeset " + " ".join(f"v(xmod.{xi}.xota.{k})={v:g}" for k, v in OTA_OP_V.items()))
        lines.append(".nodeset " + " ".join(
            f"v(xmod.{xi}.{n})=0.9" for n in ("sump", "sumn", *outs)))
    lines.append(".nodeset " + " ".join(f"v({k})={v:g}" for k, v in HELD_OP_V.items()))
    return "\n".join(lines) + "\n"

CLOCKED = """* Real clock at 5.12 MHz, 0.2 ns edges, first rising 50 % crossing at 10.1 ns
* (sim/modulator-load-check's stimulus). Vclk0 is a unit step train and Eclk
* scales it by the corner's own vdda, so the clock swings rail to rail on
* every corner without a corners.supply_waveforms entry.
Vclk0 clk0 0 PULSE(0 1 {tclk0} {tedge} {tedge} {pw} {tper})
Eclk clk 0 VALUE={{v(clk0)*v(vdda)}}
Vinp vinp 0 0.93
Vinn vinn 0 0.87
* Instantaneous power drawn from the vdda rail, carried on a voltage node
* (the sim/modulator-tran convention). SPICE reports a source's current as
* positive into its positive terminal.
Bpvdda pvdda 0 V='-v(vdda)*i(vdda)'
Bpana pana 0 V='v(pvdda)'
"""


# Reference-validity gates (not spec rows): a corner whose static operating
# point is not the integrate phase's own shows it as noise far from the
# anchor's. At tt/1.800 V/27 C the grade-band rms is 5.3e-5 V, the flicker
# density at 20 kHz 1.7e-7 V/rtHz and the thermal 2.1e-8; a wrong operating
# point put the first at 3.4e-3 V before these limits existed.
GRADE_RMS_MAX_V = 2.0e-4
FL_20K_DENSITY_V_PER_RTHZ = (3.0e-8, 2.0e-6)
TH_20K_DENSITY_V_PER_RTHZ = (5.0e-9, 1.0e-7)


def nz(name, lo, hi, mechanism=None, top_n=None, limits=None):
    """A klt native noise measurement (klayout_tools/sim_noise.py)."""
    body = {"quantity": "onoise", "band_hz": [lo, hi]}
    if mechanism:
        body["mechanism"] = mechanism
    if top_n:
        body["top_n"] = top_n
    m = {"name": name, "noise": body, "unit": "V"}
    if limits:
        m["limits"] = limits
    return m


def spot(name, hz, mechanism=None, limits=None):
    body = {"quantity": "onoise", "at_hz": hz}
    if mechanism:
        body["mechanism"] = mechanism
    m = {"name": name, "noise": body}
    if limits:
        m["limits"] = limits
    return m


def noise_measurements():
    m = [
        nz("nz_tot", F_LO, F_HI),
        nz("nz_bb", F_LO, BW_HZ),
        nz("nz_audio", 20.0, BW_HZ),
        nz("nz_grade", F0_HZ, BW_HZ, limits={"max": GRADE_RMS_MAX_V}),
        nz("nz_sub", BW_HZ, NYQ_HZ),
        nz("nz_fold", NYQ_HZ, F_HI),
        nz("nz_rms_trunc1", F_LO, F_TRUNC[0]),
        nz("nz_rms_trunc2", F_LO, F_TRUNC[1]),
        e("trunc_vs_total_rms_rel", "abs(1 - nz_rms_trunc2/nz_tot)", None, {"max": TRUNC_TOL}),
        spot("nz_dens_100meg", 1e8),
        spot("nz_dens_top", F_TRUNC[1]),
        e("nz_total_native", "onoise_total", "V"),
        e("total_vs_native_rel", "abs(nz_tot/nz_total_native - 1)", None, {"max": NATIVE_TOL}),
        # the DR-009 mechanisms, each in the bands the grade folds
        nz("fl_grade", F0_HZ, BW_HZ, "flicker", TOP_FLICKER),
        nz("fl_bb", F_LO, BW_HZ, "flicker"),
        nz("fl_sub", BW_HZ, NYQ_HZ, "flicker"),
        nz("fl_fold", NYQ_HZ, F_HI, "flicker", TOP_FLICKER),
        nz("th_bb", F_LO, BW_HZ, "thermal"),
        nz("th_sub", BW_HZ, NYQ_HZ, "thermal"),
        nz("th_fold", NYQ_HZ, F_HI, "thermal", TOP_THERMAL),
    ]
    for i, hz in enumerate(SPOT_HZ, 1):
        gate = {"min": FL_20K_DENSITY_V_PER_RTHZ[0], "max": FL_20K_DENSITY_V_PER_RTHZ[1]} \
            if hz == BW_HZ else None
        m.append(spot(f"fl_d{i:02d}", hz, "flicker", gate))
    for i, hz in enumerate(SPOT_HZ, 1):
        gate = {"min": TH_20K_DENSITY_V_PER_RTHZ[0], "max": TH_20K_DENSITY_V_PER_RTHZ[1]} \
            if hz == BW_HZ else None
        m.append(spot(f"th_d{i:02d}", hz, "thermal", gate))
    return m


def crossing(name, level, edge):
    return {"name": name, "unit": "s",
            "crossings": {"signal": "v(xmod.phi2)", "level": level, "edge": edge,
                          "from": T_MEAS0, "to": T_TRAN_END, "max": 20}}


def transient_measurements():
    return [
        crossing("x_phi2_half_rise", PHI2_HALF, "rise"),
        crossing("x_phi2_half_fall", PHI2_HALF, "fall"),
        crossing("x_phi2_cond_rise", PHI2_COND_V, "rise"),
        crossing("x_phi2_cond_fall", PHI2_COND_V, "fall"),
        {"name": "p_ana", "unit": "W",
         "cycle_mean": {"signal": "v(pana)", "align": "v(clk)-0.5*v(vdda)", "level": 0.0,
                        "edge": "rise", "from": T_MEAS0, "cycles": CYCLES_MEASURED}},
        e("vdda_v", "v(vdda)[0]", "V"),
    ]


VARIANTS = {
    "q1": {"kind": "noise", "output": "v(nqci1)",
           "note": ("static phi2 integrate state, read across integrator 1's Ci: the first "
                    "stage's accumulating per-cycle increment")},
    "q2": {"kind": "noise", "output": "v(nqci2)",
           "note": ("static phi2 integrate state, read across integrator 2's Ci: the second "
                    "stage's accumulating per-cycle increment")},
    "clk": {"kind": "tran", "output": None,
            "note": ("the same circuit under its real clock: the loaded phi2 pulse width "
                     "(the noise aperture) and the assembled analog power")},
}


BIAS_NOTES = {
    IBIAS_A: ("That is the assembled bias: about 2.5 uA per OTA, half of what\n"
              "* the standalone benches feed one OTA (#143 grades at this point, DR-009)."),
    IBIAS_NEW_A: ("That is the assembled bias of DR-005 corrigendum 02: about 5 uA\n"
                  "* per OTA, what the standalone benches feed one OTA (#539)."),
}


def deck_text(v, ibias_a=IBIAS_A):
    d = VARIANTS[v]
    head = (DECK_BODY.replace("@VARIANTNOTE@", d["note"])
            .replace("@IBIAS_UA@", f"{ibias_a * 1e6:g}").replace("@BIASNOTE@", BIAS_NOTES[ibias_a]))
    bias = BIAS_SOURCES.replace("@IBIAS_UA@", f"{ibias_a * 1e6:g}")
    inc = ('.include "../../design/ota/ota_fd.spice"\n'
           '.include "../../design/modulator/comparator/comparator.spice"\n'
           '.include "../../design/modulator/modulator.spice"\n')
    if d["kind"] == "noise":
        return head + inc + bias + NOISE_STATE.replace("@NODESETS@", nodesets()) + NOISE_PROBES
    clk = CLOCKED.format(tclk0=f"{TCLK0:g}", tedge=f"{TEDGE:g}", pw=f"{PW_CLK:.9g}", tper=f"{TPER:.9g}")
    return head + ".options gmin=1e-9\n" + inc + bias + clk


def variant_request(v, ibias_a=IBIAS_A):
    deck = f"modulator_noise_{v}{bias_suffix(ibias_a)}.cir"
    if VARIANTS[v]["kind"] == "noise":
        return request(deck, noise_measurements(),
                       analysis={"kind": "noise",
                                 "args": (f"{VARIANTS[v]['output']} Vinp dec {PTS_PER_DECADE} "
                                          f"{F_LO:g} {F_HI:g} 1")},
                       timeout_s=900, poll_timeout_s=7200,
                       options={"ngspice_init": ["set numdgt=12"]})
    return request(deck, transient_measurements(),
                   analysis={"kind": "tran", "args": f"{T_STEP:g} {T_TRAN_END:.9g} 0 {T_STEP:g}"},
                   timeout_s=900, poll_timeout_s=7200, options={"ngspice_init": ["set numdgt=12"]})


if __name__ == "__main__":
    for ibias_a in (IBIAS_A, IBIAS_NEW_A):
        x = bias_suffix(ibias_a)
        for v in VARIANTS:
            (HERE / f"modulator_noise_{v}{x}.cir").write_text(deck_text(v, ibias_a))
            (HERE / f"request_{v}{x}.json").write_text(
                json.dumps(variant_request(v, ibias_a), indent=2) + "\n")
    print(f"wrote {2 * len(VARIANTS)} decks and requests")
