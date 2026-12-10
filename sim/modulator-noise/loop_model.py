"""The sampled-data loop the assembled noise is propagated through (DR-009).

`sim/modulator-noise/` reads each integrator's per-cycle noise increment from
the assembled, biased netlist. What a per-cycle increment does at the output
is set by the loop it enters, and the loop is the one `sim/bmodel/model.py`
writes (delaying integrators, Boser-Wooley coefficients):

    x1[n+1] = p*x1[n] + k1*(u[n] - y[n]) + n1[n]
    x2[n+1] = p*x2[n] + k2*(x1[n] - y[n]) + n2[n]
    y[n]    = x2[n]                       (linearised: no quantiser)

so, with D(z) = (z-p)(z-p+k2) + k1*k2,

    X2 = [ k1*k2*U + k2*N1 + (z-p)*N2 ] / D(z)

- a first-stage increment N1 is referred to the converter input by 1/k1,
  exactly as the signal is, and reaches the output through the STF
  k1*k2/D(z): unity at DC, 0.9988 at 20 kHz for the drawn coefficients;
- a second-stage increment N2 is likewise referred to ITS input by 1/k2 and
  reaches the output through (z-p)/D(z), i.e. converter-input-referred through
  (z-p)/(k1*k2): a first-order high pass, 84 dB down at the grading edge.

Slow (1/f) source noise is not an i.i.d. per-cycle sequence: sampled at fs it
keeps its own spectrum below fs/2, so the in-band contribution is the
measured baseband spectrum integrated against the loop weight, NOT the band
integral divided by OSR. Only source power above fs/2 folds, and it lands
white at 1/OSR, shaped by the same weight. That is the "correlation between
successive charge increments" DR-009 asks to keep.

Pure Python (no numpy): the fixture tests run without it.
"""
import cmath
import math

FS_HZ = 5.12e6                  # spec row 5
FOUT_HZ = 8.0e4                 # spec row 6
BW_HZ = 2.0e4                   # spec row 1
OSR = 128                       # spec row 4
F0_HZ = FOUT_HZ / 2.0 ** 16     # DR-009 grading-band lower edge, 1.2207 Hz
NYQ_HZ = FS_HZ / 2.0

# The decimator's passband weight. Row 8 bounds its ripple to 0.1 dB over
# 0..BW and the row-11 cross-check puts its droop inside that; its exact
# response is not re-derived here, so the weight is taken at its largest
# passband value, unity, which can only over-state the in-band noise.
DECIMATOR_WEIGHT = 1.0


def _z(f):
    return cmath.exp(2j * math.pi * f / FS_HZ)


def _denominator(z, k1, k2, pole):
    return (z - pole) * (z - pole + k2) + k1 * k2


def stf(f, k1, k2, pole=1.0):
    """Signal transfer of the loop at baseband frequency `f` (complex)."""
    return k1 * k2 / _denominator(_z(f), k1, k2, pole)


def stage2_path(f, k1, k2, pole=1.0):
    """Converter-input-equivalent of a unit second-stage increment (complex)."""
    return (_z(f) - pole) / (k1 * k2)


def weight(f, stage, k1, k2, pole=1.0):
    """|loop gain|² from the referred increment of `stage` (1 or 2) to the output."""
    h = stf(f, k1, k2, pole) if stage == 1 else stage2_path(f, k1, k2, pole)
    return abs(h) ** 2 * DECIMATOR_WEIGHT


def _log_grid(lo, hi, per_decade):
    n = max(int(math.ceil(math.log10(hi / lo) * per_decade)), 1)
    return [lo * (hi / lo) ** (i / n) for i in range(n + 1)]


def white_shaped(var_above_nyquist, stage, k1, k2, pole=1.0, lo=F0_HZ, hi=BW_HZ,
                 per_decade=60):
    """In-band power of a white sampled increment of variance `var`.

    A band-limited white source sampled at fs has a flat one-sided density
    2*var/fs over [0, fs/2]; only the part above fs/2 is "extra" (folds), and
    that is the part `var` holds here.
    """
    fs = _log_grid(lo, hi, per_decade)
    ws = [weight(f, stage, k1, k2, pole) for f in fs]
    integral = sum((ws[i] + ws[i + 1]) / 2.0 * (fs[i + 1] - fs[i]) for i in range(len(fs) - 1))
    return 2.0 * var_above_nyquist / FS_HZ * integral


def _interp_log_log(points, f):
    """S(f) with S a power law between the measured points (log-log linear)."""
    n = len(points)
    if f <= points[0][0]:
        i = 0
    elif f >= points[-1][0]:
        i = n - 2
    else:
        i = max(j for j in range(n - 1) if points[j][0] <= f)
    (f1, s1), (f2, s2) = points[i], points[i + 1]
    return s1 * (f / f1) ** (math.log(s2 / s1) / math.log(f2 / f1))


def shaped(points, band_var, stage, k1, k2, pole=1.0, lo=F0_HZ, hi=BW_HZ, per_decade=60):
    """(in-band power, shape closure) of a baseband spectrum through the loop.

    `points` are measured spot densities (V/sqrt(Hz), one-sided) sorted by
    frequency and `band_var` is the same spectrum's measured integral over
    [lo, hi]. The spot-derived spectrum is scaled to reproduce that integral,
    and the residual of the unscaled integral is returned as `shape_closure_rel`
    so a spectrum the ten spots cannot represent is visible rather than
    silently renormalised.
    """
    pts = [(f, s * s) for f, s in points]
    fs = _log_grid(lo, hi, per_decade)
    ss = [_interp_log_log(pts, f) for f in fs]
    ws = [weight(f, stage, k1, k2, pole) for f in fs]
    raw = sum((ss[i] + ss[i + 1]) / 2.0 * (fs[i + 1] - fs[i]) for i in range(len(fs) - 1))
    if raw <= 0.0 or band_var <= 0.0:
        return None, None
    scaled = sum((ss[i] * ws[i] + ss[i + 1] * ws[i + 1]) / 2.0 * (fs[i + 1] - fs[i])
                 for i in range(len(fs) - 1))
    return scaled * band_var / raw, raw / band_var - 1.0


def leak_pole(dc_gain_v_per_v):
    """Model B's integrator pole for an amplifier of finite DC gain: A/(A+1)."""
    return 1.0 if not dc_gain_v_per_v else dc_gain_v_per_v / (dc_gain_v_per_v + 1.0)


def aperture_over_count(t_aperture_s, tau_cl_s):
    """Share of the steady-state noise variance a finite phase leaves un-built.

    A closed loop with time constant tau reaches 1 - exp(-2T/tau) of its
    steady-state small-signal noise variance T seconds after it closes. The
    static `.noise` integral IS the steady-state value, so this is by how much
    it over-counts the increment sampled at the end of the phase.
    """
    return math.exp(-2.0 * t_aperture_s / tau_cl_s) if t_aperture_s and tau_cl_s else None
