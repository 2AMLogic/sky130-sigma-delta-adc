"""Drawn MIM capacitors of the differential SKY130 integrator cell."""
from settling_common import join_continuations


def cap_dimensions(netlist):
    """Return (W, L) in µm for each matched p/n pair of unit MIM instances."""
    pairs = {name: {} for name in ("Csi", "Csr", "Ci")}
    for line in join_continuations(netlist):
        fields = line.split()
        if not fields:
            continue
        name, _, side = fields[0][1:].partition("_")
        if not fields[0].startswith("X") or name not in pairs or side not in ("p", "n"):
            continue
        if len(fields) < 4 or fields[3] != "sky130_fd_pr__cap_mim_m3_1":
            raise ValueError(f"unsupported capacitor model for {fields[0]}")
        params = dict(field.lower().split("=", 1) for field in fields[4:])
        if float(params.get("mf", 1)) != 1 or float(params.get("m", 1)) != 1:
            raise ValueError(f"unsupported capacitor multiplier for {fields[0]}")
        pairs[name][side] = (float(params["w"]), float(params["l"]))
    for name, sides in pairs.items():
        if set(sides) != {"p", "n"} or sides["p"] != sides["n"]:
            raise ValueError(f"expected a matched p/n pair for {name}")
    return {name: sides["p"] for name, sides in pairs.items()}


def settling_step(netlist):
    """Nominal differential step for the bench's +0.6 V input and +1.2 V DAC.

    The two sized cells specify nominal coefficients, not drawn area ratios.
    Require the corresponding Cs and Ci before applying either reference.
    """
    dims = cap_dimensions(netlist)
    coefficient = {(31.43, 31.43): 0.5, (40.64, 40.64): 0.3}.get(dims["Ci"])
    if dims["Csi"] != (22.17, 22.17) or dims["Csr"] != dims["Csi"] or coefficient is None:
        raise ValueError(f"no nominal settling reference for capacitor dimensions {dims}")
    return coefficient * 1.8
