"""Reference decimator and SNDR per spec section 1.2 (behavioural model B).

Decimator: float64 sinc^3 (CIC order 3 = modulator order + 1, spec row 10),
decimate by 64 (fout = 4*BW = 80 kSps), no droop compensation, no FIR.

SNDR: coherent tone at an odd number of cycles M in the N-sample output
record, 4-term Blackman-Harris window. Signal = tone bin +/- LOBE bins;
noise = bins above DC_EXCL_BINS up to the band edge, excluding the tone lobe.

No ENBW factor is applied. The windowed lobe sum is about (A^2/4)*N*sum(w^2)
and each noise bin averages sigma^2*sum(w^2), so sum(w^2) cancels and the
ratio of the two sums is already the power ratio over the band. An ENBW
correction belongs only when the signal is taken from the peak bin alone
(which carries (A^2/4)*sum(w)^2 instead); applying it to a lobe sum added
10*log10(ENBW) = 3.02 dB to every reported figure (issue #107). `enbw_bins`
stays in the details as a property of the window, not as a correction.
"""
import numpy as np

DECIM = 64
FOUT_HZ = 80e3
BW_HZ = 20e3
LOBE = 4          # main-lobe half width of the 4-term Blackman-Harris window
DC_EXCL_BINS = 4  # bins 0..4 excluded as DC leakage
BH4 = (0.35875, 0.48829, 0.14128, 0.01168)


def sinc3_decimate(y, decim=DECIM):
    """sinc^3 filter + decimate. Output k covers input clocks [decim*k, decim*k+3*(decim-1)]."""
    box = np.ones(decim)
    kern = np.convolve(np.convolve(box, box), box) / float(decim) ** 3
    n_out = (len(y) - len(kern)) // decim + 1
    acc = np.zeros(n_out)
    for j, c in enumerate(kern):
        acc += c * y[j : j + decim * n_out : decim]
    return acc


def blackman_harris(n):
    i = np.arange(n)
    return sum(c * (-1) ** m * np.cos(2.0 * np.pi * m * i / n) for m, c in enumerate(BH4))


def odd_cycles(n_out, f_target_hz=2e3, fout_hz=FOUT_HZ):
    """Odd integer M near f_target*N/fout."""
    m = int(round(f_target_hz * n_out / fout_hz))
    return m if m % 2 else m + 1


def tone_lobe_bins(tone_bin):
    """Bins of the windowed tone's main lobe: ``tone_bin +/- LOBE``."""
    return np.arange(tone_bin - LOBE, tone_bin + LOBE + 1)


def inband_noise_bins(edge, tone_bin):
    """In-band noise bins: above the DC exclusion up to ``edge``, minus the lobe.

    Empty when nothing remains. The caller chooses how ``edge`` is rounded.
    """
    band = np.arange(DC_EXCL_BINS + 1, edge + 1)
    return np.setdiff1d(band, tone_lobe_bins(tone_bin))


def check_fft_geometry(n, cycles, fout_hz=FOUT_HZ, bw_hz=BW_HZ):
    """Refuse record lengths whose tone lobe and noise band cannot be resolved.

    The tone lobe ``cycles +/- LOBE`` must clear the excluded DC bins and sit
    inside the measurement band (``edge`` bins), else NumPy wraps negative
    indices or the lobe is counted as DC/outside the band.
    """
    edge = int(round(bw_hz * n / fout_hz))
    if cycles - LOBE <= DC_EXCL_BINS or cycles + LOBE >= edge:
        raise ValueError(
            f"record length {n} cannot resolve the tone and noise bands: tone bin "
            f"{cycles}, lobe {cycles - LOBE}..{cycles + LOBE}, DC exclusion "
            f"0..{DC_EXCL_BINS}, band edge bin {edge}; use a longer record")
    return edge


def sndr_db(rec, cycles, fout_hz=FOUT_HZ, bw_hz=BW_HZ):
    """SNDR in dB of a coherent single-tone record. Returns (sndr_db, details)."""
    n = len(rec)
    edge = check_fft_geometry(n, cycles, fout_hz, bw_hz)
    win = blackman_harris(n)
    p = np.abs(np.fft.rfft(rec * win)) ** 2
    lobe = tone_lobe_bins(cycles)
    noise_bins = inband_noise_bins(edge, cycles)
    enbw = n * np.sum(win**2) / np.sum(win) ** 2  # window property, reported; NOT a correction
    sig = p[lobe].sum()
    noise = p[noise_bins].sum()
    val = 10.0 * np.log10(sig / noise)
    det = {
        "analysed_samples": n,
        "bin_bw_hz": fout_hz / n,
        "band_edge_bin": edge,
        "tone_bin": int(cycles),
        "excluded_bins": {
            "dc": [0, DC_EXCL_BINS],
            "tone_lobe": [int(cycles) - LOBE, int(cycles) + LOBE],
        },
        "enbw_bins": float(enbw),
        "window": "Blackman-Harris 4-term",
    }
    return float(val), det
