"""Behavioural model B: second-order single-bit delta-sigma loop (DR-001 item 1).

Units: the 1-bit feedback is +/-1, so +/-1 is full scale and
``amplitude_dbfs = 20*log10(A)``. Spec row 11 (0.5*VREF peak) is -6 dBFS.

Loop (delaying integrators, fixed coefficients C1 = C2 = 0.3 per DR-012,
written into every record, not parameters; they were 0.5 / 0.5 before DR-012,
which railed integrator 1 -- issue #148)::

    y[n]    = sign(x2[n] + comparator_offset)        (with hysteresis)
    x1[n+1] = p*x1[n] + k*(u[n] - y[n]) + ci_offset + ktc[n]
    x2[n+1] = p*x2[n] + k2*(x1[n] - y[n])

With ideal parameters p = 1, k = k2 = 0.3 and NTF = (1-z^-1)^2 / (1 - 1.7 z^-1 + 0.79 z^-2)
(general: 1 + (k2-2) z^-1 + (1 - k2 + k1*k2) z^-2).

The bitstream depends on C1 only: x2 feeds a sign() decision, so C2 scales
integrator 2's swing and the meaning of FS-unit comparator terms but not the
ideal bits. C1 is the SNDR lever; C2 is chosen for swing (DR-012).

Parameter conventions (the T-extraction issues map onto these names):

- ``dc_gain``: integrator amplifier DC gain A in V/V, ``null`` = infinite.
  Leaky pole ``p = A/(A+1)``, applied to both integrators.
- ``settling_error``: unsettled fraction of each charge-transfer step.
  Gain factor ``(1 - settling_error)`` on both integrator inputs.
- ``ci_gain_error``: relative gain error ``(1 + ci_gain_error)`` on both
  integrator inputs (charge-injection / capacitor mismatch).
- ``ci_offset``: additive offset per clock on integrator 1, in FS units
  (shaped by one integrator only; offset on integrator 2 is not modelled).
- ``ktc_noise_var``: variance per sampling event, FS^2, Gaussian, added at the
  integrator-1 input.
- ``comparator_offset``: input-referred offset, FS units, added to x2 before
  the decision. Positive offset favours +1.
- ``comparator_hysteresis``: total hysteresis width h, FS units. The output
  stays +1 until x2 + offset < -h/2 and stays -1 until it exceeds +h/2.
- ``jitter_rms_s``: rms of Gaussian sampling-time jitter on the input sample,
  seconds; the input tone is evaluated at ``t + jitter``.
- ``seed``: integer seed for all random draws.

Unknown or missing keys are an error: the file is the schema.
"""
import json

import numpy as np

# DR-012: C1 = Cs/Ci of integrator 1, C2 of integrator 2. The one integrator
# cell (design/integrator, Cs 1.000 pF, Ci 3.334 pF) realises both.
C1 = 0.3
C2 = 0.3
FS_HZ = 5.12e6

PARAM_DEFAULTS = {
    "dc_gain": None,
    "settling_error": 0.0,
    "ci_offset": 0.0,
    "ci_gain_error": 0.0,
    "ktc_noise_var": 0.0,
    "comparator_offset": 0.0,
    "comparator_hysteresis": 0.0,
    "jitter_rms_s": 0.0,
    "seed": 1,
}


def validate_params(p):
    if not isinstance(p, dict):
        raise ValueError("parameters must be a JSON object")
    unknown = sorted(set(p) - set(PARAM_DEFAULTS))
    missing = sorted(set(PARAM_DEFAULTS) - set(p))
    if unknown:
        raise ValueError(f"unknown parameter key(s): {unknown}")
    if missing:
        raise ValueError(f"missing parameter key(s): {missing}")
    if p["dc_gain"] is not None and not p["dc_gain"] > 0:
        raise ValueError("dc_gain must be null (infinite) or > 0")
    if not 0.0 <= p["settling_error"] < 1.0:
        raise ValueError("settling_error must be in [0, 1)")
    if p["ktc_noise_var"] < 0 or p["jitter_rms_s"] < 0 or p["comparator_hysteresis"] < 0:
        raise ValueError("ktc_noise_var, jitter_rms_s, comparator_hysteresis must be >= 0")
    if not isinstance(p["seed"], int) or isinstance(p["seed"], bool):
        raise ValueError("seed must be an integer")
    return dict(p)


def load_params(path):
    with open(path) as f:
        return validate_params(json.load(f))


def tone_input(amplitude, cycles, n_out, decim, warmup_out, params, fs_hz=FS_HZ, rng=None,
               *, tail_out=0):
    """Coherent tone: ``cycles`` periods over the n_out*decim analysed clocks.

    ``warmup_out`` extra output samples are prepended; phase is continuous.
    ``tail_out`` extra output samples are appended past the analysed clocks at
    the same frequency and phase, so a decimation filter whose output sample
    spans several input periods (a sinc^3 of length ``3*decim - 2``) has its
    whole tail for the last analysed sample. ``tail_out=0`` keeps the clock
    count at ``(n_out + warmup_out) * decim``.
    Jitter (if any) perturbs the sample instants, the tail's included.
    """
    if not isinstance(tail_out, int) or isinstance(tail_out, bool) or tail_out < 0:
        raise ValueError("tail_out must be a non-negative integer number of output samples")
    n = (np.arange((n_out + warmup_out + tail_out) * decim, dtype=np.float64)
         - warmup_out * decim)
    phase = 2.0 * np.pi * cycles * n / (n_out * decim)
    jit = params["jitter_rms_s"]
    if jit > 0.0:
        if rng is None:
            rng = np.random.default_rng(params["seed"])
        # time shift dt -> phase shift 2*pi*f_tone*dt, f_tone = cycles*fs/(n_out*decim)
        f_tone = cycles * fs_hz / (n_out * decim)
        phase = phase + 2.0 * np.pi * f_tone * jit * rng.standard_normal(n.size)
    return amplitude * np.sin(phase)


def modulate(u, params, rng=None):
    """Run the loop over input ``u`` (FS units). Returns the +/-1 bitstream."""
    out, _, _ = modulate_with_states(u, params, rng=rng)
    return out


def modulate_with_states(u, params, rng=None):
    """The loop of ``modulate``, also returning the post-update states.

    Returns ``(y, x1, x2)`` where ``x1[n]``/``x2[n]`` are the integrator
    states AFTER clock n's update, in FS units. That is the state the
    transistor-level benches sample at clock k's falling 50 % crossing (the
    end of the phi2 integrate phase), so a cross-check compares ``x1[n]``
    against the sampled ``o1d_v[n]/1.2`` directly (sim/modulator-tran/README
    "samples/"). One loop implementation serves both entry points so the
    traced and untraced bitstreams cannot drift.
    """
    p = validate_params(params)
    if rng is None:
        rng = np.random.default_rng(p["seed"])
    a = p["dc_gain"]
    pole = 1.0 if a is None else a / (a + 1.0)
    k1 = C1 * (1.0 + p["ci_gain_error"]) * (1.0 - p["settling_error"])
    k2 = C2 * (1.0 + p["ci_gain_error"]) * (1.0 - p["settling_error"])
    u = np.asarray(u, dtype=np.float64)
    # Per-clock additive term on integrator 1 (input, offset, kT/C), vectorised.
    d1 = k1 * u + p["ci_offset"]
    if p["ktc_noise_var"] > 0.0:
        d1 = d1 + np.sqrt(p["ktc_noise_var"]) * rng.standard_normal(u.size)
    d1 = d1.tolist()
    off = p["comparator_offset"]
    hh = 0.5 * p["comparator_hysteresis"]
    x1 = x2 = 0.0
    y = 1.0
    out = [0.0] * len(d1)
    x1s = [0.0] * len(d1)
    x2s = [0.0] * len(d1)
    for n, d in enumerate(d1):
        thr = -hh if y > 0.0 else hh
        y = 1.0 if x2 + off > thr else -1.0
        out[n] = y
        x2 = pole * x2 + k2 * (x1 - y)
        x1 = pole * x1 + d - k1 * y
        x1s[n] = x1
        x2s[n] = x2
    return np.array(out), np.array(x1s), np.array(x2s)
