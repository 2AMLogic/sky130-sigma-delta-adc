"""Drawn integrator capacitances for the first-stage and assembled noise benches."""
import re

from settling_common import join_continuations

# sky130A typical cap section in the pinned PDK: res_typical__cap_typical__lin.spice
# and sky130_fd_pr__model__r+c.model.spice.
CAMIMC_F_PER_UM2 = 2.00e-15
CPMIMC_F_PER_UM = 0.19e-15
M3_DW_UM = -0.025


def drawn_geometry(text):
    """First (W, L) in um for each of Csi and Ci present, in netlist order.

    Either side can come first. The noise benches use that side as the
    reference without requiring a matching pair.
    """
    geo = {}
    for line in join_continuations(text):
        m = re.match(r"^X(Csi|Ci)_[pn]\s+.*\bW=([0-9.eE+-]+)\s+L=([0-9.eE+-]+)", line)
        if m:
            geo.setdefault(m.group(1), (float(m.group(2)), float(m.group(3))))
    return geo


def mim_farads(w_um, l_um):
    """sky130_fd_pr__cap_mim_m3_1 capacitance at the typical cap section."""
    wc, lc = w_um + M3_DW_UM, l_um + M3_DW_UM
    return CAMIMC_F_PER_UM2 * wc * lc + CPMIMC_F_PER_UM * 2.0 * (wc + lc)
