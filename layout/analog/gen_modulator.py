#!/usr/bin/env python3
"""layout/analog/gen_modulator.py -- assemble the modulator's top-level GDS
(issue #29).

The single reviewable source of ``layout/analog/modulator.gds``: the two
integrator cells (#119), the clock generator (#121), the vendored comparator
(design/modulator/comparator/PROVENANCE.md) and the 20 top-level devices of
``.subckt modulator`` -- the cross-coupled-NAND SR latch and its three
buffers -- placed per DR-004 inside one p+ guard ring and wired together.

    python3 layout/analog/gen_modulator.py            # regenerate + verify + emit
    python3 layout/analog/gen_modulator.py --check    # regenerate into a temp
                                                      # dir and byte-compare

Reference netlists: the three files a deck includes (design/modulator/
README.md) -- ``design/modulator/modulator.spice``, ``design/ota/ota_fd.spice``
and ``design/modulator/comparator/comparator.spice`` -- each pinned by sha256
together with every cell stream, so a moved input fails loudly instead of
producing a stale assembly.  PDK pin: ``sim/pdk.json`` (sky130A, open_pdks
``f6eeac7``), resolved from ``~/.ciel`` unless ``--pdk-root`` says otherwise.

Method -- nothing is hand-drawn and nothing is edited in a GUI:

* **The latch is a CMOS row**, the clock generator's own floorplan and router
  (``layout/analog/clkgen/gen_clkgen.py``, ``layout_common.Router``): one
  ``klt gen mos_array`` per netlist device line, read from the netlist by the
  shared reader (``clkgen_netlist``, which the latch asks for the NAND2 shape),
  two ``klt gen guard_ring`` body ties, met1 horizontal / met2 vertical, and
  ``klt gen-compose`` as a placer only.  It is composed once into a ``latch``
  cell with labelled edge pads -- the way the OTA sits inside the integrator
  -- so the top level treats it like any other placed cell.
* **Every macro pin gets a klt-certified landing.**  ``klt gen-compose``'s
  ``ports_from_labels`` recovers each cell's ports from its ``met1.pin``
  labels and its ``access`` search finds, per port, a point on that net where
  a via1/via2/via3 ladder up to met4 clears the cell's own geometry.  The
  ladder is drawn exactly there, at the deck minimums the search certified.
* **Top-level wiring is above the cells**: met3 carries every horizontal run
  and met4 every vertical trunk, one width throughout.  The cells draw
  nothing on met3/met4 except the integrator's capacitor plates and risers
  and its OTA escapes; those shapes are read from the pinned streams
  (``layout/analog/gds_shapes.py``) and treated as obstacles, so a trunk or
  spine never crosses them.
* **The guard ring** is one ``klt gen guard_ring`` (p+ tap in the substrate,
  no well) around the whole block, tied to ``vssa`` at its west, north and
  south taps; ``klt ring-check`` asserts it is one closed annulus and a
  second ``ports_from_labels`` probe asserts the tie.
* **Floorplan (DR-004)**: the two integrators are stacked with a 100 um
  channel between them that holds the clock generator, the comparator and
  the latch; the first integrator is the north cell, the decimator is
  reserved the south side, and the bitstream and the clock leave through
  the south edge down the free strip east of the integrators.  Nothing is
  on ``VDDD``/``VSSD``.  The coordinates are in ``route-summary.json`` and
  in ``layout/README.md``.
* **Evidence** comes from ``klt drc`` (no violation of this assembly's own,
  or nothing is emitted), ``klt extract`` (device count per model against
  the flattened netlists under the same combine pass, net count, the ten
  ports as pins, and which labels share or split nets) and the two ring
  checks above; see the "Analog partition" section of ``layout/README.md``.

Determinism: no randomness, every iteration order is sorted or table-driven,
so a re-run at the same klt build reproduces the stream byte for byte --
which is what ``--check`` asserts.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

# layout_common and gds_shapes are the shared modules one directory up,
# clkgen_netlist and gen_clkgen the row floorplan one directory down (issue
# #121); the path inserts let `python3 layout/analog/gen_modulator.py` run
# from any working directory, including under `python3 -I`.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "clkgen"))

import gen_clkgen as row  # noqa: E402
from clkgen_netlist import VDD, VSS, NetlistError, build_gates, check_identifiers, parse_ports  # noqa: E402
from gds_shapes import Transform, flatten as gds_flatten, labels as gds_labels, read_layout  # noqa: E402
from layout_common import (L_MET1_PIN, L_MET2, L_MET3, L_MET4, L_VIA, L_VIA2, L_VIA3,  # noqa: E402
                           PDK_VARIANT, RouteError, Rect, Router as RouterBase, VIA2_UM,
                           VIA3_UM, VIA_UM, WIRE_UM, check_orientation_agrees,
                           combine_parallel_devices, compose_request, draw_compose_and_drc,
                           extract_nets, extract_pin_names, finalize_routing, gen_blocks,
                           group_anchors_by_net, klt_pin, orient_xy, parse_extract_devices,
                           ring_params, run, run_cli, snap, symmetric_terminals)

# --- PDK pin (mirrors sim/pdk.json) -------------------------------------------
TOP_CELL = "modulator"
LATCH_CELL = "latch"          # the latch cell's name and its block id
GUARD_ID = "guardring"        # the guard ring's block id
BLOCK_IDS = ("xi1", "xi2", "xclk", "xcmp", LATCH_CELL)

#: The three netlists a deck includes (design/modulator/README.md), pinned:
#: the flattened device and net counts the stream is graded against come
#: from them, so a netlist that moved makes the evidence stale, not merely
#: out of date.
NETLISTS = {
    "design/modulator/modulator.spice":
        "d07a9014880a3368db1e3cec71579465530a37891d6b74f8905b121683e8b8f2",
    "design/ota/ota_fd.spice":
        "7f4724e9631c05760bc98d161100c41b06928b98e0526c027e6a9271d70f7977",
    "design/modulator/comparator/comparator.spice":
        "cb1cfac0f055297827874c930c8dac10a332073c96a6b8e5e2ee880180c1c89e",
}

#: The committed cell streams this top instantiates, relative to this file:
#: ``(path, top cell, sha256)``.  The block ids are the schematic's own
#: instance names (``xclk xi1 xi2 xcmp`` in modulator.spice).
CELL_STREAMS = {
    "xi1": ("integrator/integrator.gds", "integrator",
            "546a90ac5c3944e572431d73d6e6209b7a4680ba8a8da827efcbf99f22c11c1a"),
    "xi2": ("integrator/integrator.gds", "integrator",
            "546a90ac5c3944e572431d73d6e6209b7a4680ba8a8da827efcbf99f22c11c1a"),
    "xclk": ("clkgen/clkgen.gds", "clkgen",
             "006545bb1bf2ab2618353f38f31dffcae88e37fd5b7aaaeb3237b3c1a6e23086"),
    "xcmp": ("comparator/comparator.gds", "gen_compose_0",
             "d626061fb4c125432fdba3f8a35aa5c9ee541d0ade0266e65ad86c12cd56434c"),
}
#: ``xi1`` is mirrored top-to-bottom so the block is symmetric about the
#: channel between the two integrators: every shared net then has the same
#: trunk length in both cells, and both integrators face the channel with
#: their inverter rows, not with the summing-node switch rows.
ORIENTATIONS = {"xi1": "mirror_y", "xi2": "none", "xclk": "none", "xcmp": "none",
                LATCH_CELL: "none"}

#: The vendored comparator's stream carries the sibling's own net names as
#: its port labels -- VDD, GND, CLK, VINP, VINN, OUTP, OUTN -- while the
#: wrapper binds the same devices under ``.subckt comparator vdda vssa clk
#: vinp vinn outp outn``, renaming only VDD/GND to the analog rails.  This is
#: the port each label is; asserted against the stream's own labels before
#: anything is drawn (design/modulator/comparator/PROVENANCE.md).
CELL_LABELS = {"xcmp": {VDD: "VDD", VSS: "GND", "clk": "CLK", "vinp": "VINP", "vinn": "VINN",
                       "outp": "OUTP", "outn": "OUTN"}}

# --- the latch, a CMOS row (gen_clkgen's floorplan) ---------------------------
LATCH_GATE_ORDER = ["q", "qb", "dpn", "dp", "dnn", "dn", "bsn", "bs"]
LATCH_NET_ORDER = ("Nq_m", "Nqb_m", "q", "qb", "outn", "outp",
                   "dpn", "dp", "dnn", "dn", "bsn", "bs", VSS, VDD)
#: The latch's interface, the clock generator's own pin-edge contract: its
#: three buffer outputs leave on the north edge (towards the tracks above the
#: channel cells) on their pFET-drain trunks; its two NAND inputs enter on the
#: south edge on their nFET-gate trunks, the way ``clk`` enters the clock
#: generator; its two supplies are west-edge pads on their spines' tracks.
LATCH_NORTH_PADS = ("dp", "dn", "bs")
LATCH_SOUTH_PADS = (("outn", "nq_na"), ("outp", "nqb_na"))
LATCH_WEST_PADS = (VSS, VDD)
LATCH_PORTS = LATCH_NORTH_PADS + tuple(net for net, _b in LATCH_SOUTH_PADS) + LATCH_WEST_PADS

#: The twelve nets both integrators share, each a port of the integrator
#: named like the net: one met4 trunk from ``xi2``'s landing to ``xi1``'s.
SHARED_NETS = (VDD, VSS, "vrefp", "vrefn", "vcm", "ibias", "dp", "dn",
               "phi1", "phi1b", "phi1e", "phi2")
PHASES = ("phi1e", "phi1", "phi1b", "phi2")

# --- floorplan knobs (um) ------------------------------------------------------
XI_X = 20.0            # frame origin x of both integrators
XI2_Y = 20.0           # xi2's frame origin y
CHANNEL_UM = 100.0     # between xi2's top edge and xi1's bottom edge
CELL_MARGIN_UM = 6.0   # between a channel cell's edge and the integrator beside it
XCLK = 10.0            # clock generator, east of the integrators' frame origin
XCMP = 165.0           # comparator, likewise
XLATCH = 215.0         # latch cell, likewise
PIN_MARGIN_UM = 10.0   # from the integrators' x extent to the pin pads' centres
EDGE_MARGIN_UM = 5.0   # from the cells' y extent to the core the ring encloses
RING_PAD_UM = 3.0      # guard ring clearance from the core
RING_WIDTH_UM = 2.0    # guard ring tap/li1 width
#: The guard ring is tied to vssa at three of its four taps: west, north,
#: south.  The east tap is not tied -- its spine west to the vssa column
#: would have to cross the comparator and the latch -- and is recorded as
#: such (ring-check.report.json).
RING_TIES = ("TAP_W", "TAP_N", "TAP_S")

#: West-edge tracks (offset from the channel's bottom edge) for the supply,
#: reference and bias pins, in this vertical order.
WEST_TRACKS = {VDD: 12.0, "vrefp": 16.9, "vrefn": 20.9, "vcm": 24.9, "ibias": 28.9}
VSSA_LONG_TRACK = 12.9   # the vssa run east to the comparator and latch
#: Preferred y (offset from the channel's bottom edge) of the horizontal
#: tracks the clock generator's four phase outputs take westward under the
#: cell, in the order of their pads from west to east.
PHASE_TRACKS = {"phi1e": 41.5, "phi1": 42.4, "phi1b": 43.3, "phi2": 44.2}
CMP_CLK_TRACK = 55.3     # phi1 east to the comparator's CLK landing
O2_TRACKS = {"o2n": 39.3, "o2p": 38.4}   # xi2's outputs up to the comparator
O1_TRACKS = {"o1p": 73.3, "o1n": 72.4}   # xi1's outputs down to xi2's inputs
#: Preferred y (offset from the channel's top edge, downwards) of the tracks
#: above the channel cells: the latch's dp/dn run west over the clock
#: generator; clk runs east from the generator and bs east from the latch to
#: the strip beside the integrators, where both turn south.
NORTH_TRACKS = {"dp": -5.2, "dn": -4.3, "clk": -3.4, "bs": -1.1}
#: How far a west-edge input pin's spine runs from its landing's y (the
#: input and the reference pins of an integrator share a y, so the spine
#: takes its own track and a short trunk reaches the landing).
PIN_LANDING_OFFSET_UM = 1.5
#: The trunk column a shared net takes through both integrators, when it is
#: not the landing's own x: the cells' west-edge pins land within 0.5 um of
#: each other and two trunks need a pitch of column each.
SHARED_COLUMNS = {"dn": XI_X + 0.85, "vrefn": XI_X + 1.85}

#: Wire width on met3/met4: the landing pad side klt's access search
#: certifies (sqrt of met3.area.1 / met4.area.1, 0.24 um2), so a trunk or
#: spine never stands wider than the pad it leaves.
TOP_W_UM = 0.49
TOP_SPACE_UM = 0.30    # met3.space.1 / met4.space.1
TOP_PITCH_UM = 0.9     # column / track pitch (wire + 0.41 um gap)
#: The decimator-facing (south) edge's two pin pads, as offsets west of the
#: east pin column ``xe``: the clock on the column itself, the bitstream two
#: pitches in, so each trunk crosses only the other net's spine (met3 under
#: met4), never its trunk.
SOUTH_PAD_OFFSETS = {"bs": 2 * TOP_PITCH_UM, "clk": 0.0}
#: Landing pad sides on met1/met2: the side klt's access search certified
#: (0.42), never smaller.  A smaller pad is not safer: where the certified
#: pad merges with a same-net neighbour of the cell, a smaller one stops short
#: of it and leaves a sub-minimum gap on the net's own metal (met2.space.1,
#: six of them on the comparator's pads at 0.38).  klt 0.10.0's search checks
#: the self-notch and self-space cases itself (`self_notch`, `self_space`).
LANDING_MET1_UM = 0.42
LANDING_MET2_UM = 0.42
PIN_PAD_UM = 1.0
#: Access-search grid and cap, the integrator's own values (its README):
#: 0.5 um finds no legal ladder on these streams, 0.05 um resolves them.
ACCESS_GRID_UM = 0.05
ACCESS_MAX_CANDIDATES = 20000
#: Ports klt's ``ports_from_labels`` cannot be trusted to land (filed at
#: 2AMLogic/klayout-tools; see the README).  Its connectivity model has no
#: MiM device, so the via3 that lands an integrating capacitor's top plate
#: also ties the met3 bottom plate under it to the top plate's riser: the
#: ``voutp``/``voutn`` ports of the integrator (those bottom plates) come out
#: as one net with the summing node (the top plate), and the ``access``
#: search lands ``voutn`` 3.75 um away on the summing node's own met1 strap.
#: With the true connectivity there is no legal landing on these two ports
#: at all: each label sits on a 0.34 um pad that already carries a via1 at
#: its centre.  So they are landed on what the label sits *over*: the OTA
#: escape's met3 run at the same point, which is the port's own metal,
#: through a scratch label on met3.pin ``RUN_LANDING_OFFSET_UM`` east of the
#: pad -- searched on met3 only, so klt certifies the via3 and the met4 pad,
#: while the extraction's label groups (not klt's model) prove the net is
#: the right one.
RUN_LANDINGS = {("xi1", "voutp"), ("xi1", "voutn")}
RUN_LANDING_OFFSET_UM = 1.2
L_MET3_PIN = (70, 5)
#: Scratch layer the keepout block of a re-probe is drawn on (no PDK meaning).
KEEPOUT_LAYER = (250, 0)
#: The layers read from each placed stream as obstacles for the top wiring.
OBSTACLE_LAYERS = (L_MET3, L_MET4)
RING_LAYER_SETS = {"tap": [[65, 44]], "li1": [[67, 20]]}
L_LI1_PIN = (67, 5)
#: Layers `klt extract --deck sky130` leaves out of its connectivity graph
#: that this flow accepts, each with the reason it carries no connectivity.
#: Any other ignored layer fails the flow: geometry the extractor cannot
#: see is a gap nobody would notice (integrator README, the lvtn probe).
KNOWN_IGNORED_LAYERS = {
    (95, 20): "lvtn flavour marker of the low-Vth switches, not a conductor "
              "(layout/analog/integrator/README.md)",
}


# --- helpers -------------------------------------------------------------------
def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned(path: Path, want: str | None, what: str) -> None:
    """Fail unless ``path`` exists; with ``want``, with that sha256."""
    if not path.exists():
        raise RuntimeError(f"{what} is missing: {path}")
    if want is not None and sha256_of(path) != want:
        raise RuntimeError(
            f"{what} {path} has sha256 {sha256_of(path)}, this assembly was "
            f"generated against {want}. The geometry here is stale: regenerate "
            "it against the new input and refresh the recorded hash.")


def repo_path(rel_path: str) -> Path:
    return (HERE / "../.." / rel_path).resolve()


def model_family(model: str) -> str:
    """The extracted netlist's name for a schematic model token: the
    ``sky130_fd_pr__`` prefix and any bin suffix (``_0p35``) are dropped, the
    low-Vth flavour (``_lvt``) and the capacitor name are kept."""
    name = model.split("__", 1)[1] if "__" in model else model
    return re.sub(r"_\d+p\d+$", "", name)


def rel(path: Path, start: Path) -> str:
    return os.path.relpath(path, start).replace(os.sep, "/")


def r3(values) -> list:
    return [round(float(v), 3) for v in values]


def label_name(cid: str, port: str) -> str:
    """The stream label a cell's port is named by."""
    return CELL_LABELS.get(cid, {}).get(port, port)


def port_name(cid: str, label: str) -> str:
    """The port a cell's stream label names (its inverse)."""
    inverse = {text: port for port, text in CELL_LABELS.get(cid, {}).items()}
    return inverse.get(label, label)


# --- the schematic, flattened --------------------------------------------------
def parse_subckts(text: str) -> dict[str, dict]:
    """Every ``.subckt`` of a netlist by name: its ports and its statements
    (SPICE ``+`` continuations folded; comments and other dot-statements
    dropped)."""
    out: dict[str, dict] = {}
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("*"):
            continue
        if line.lower().startswith(".subckt"):
            tokens = line.split()
            current = {"ports": tokens[2:], "lines": []}
            out[tokens[1]] = current
        elif line.lower().startswith(".ends"):
            current = None
        elif current is not None and not line.startswith("."):
            if line.startswith("+") and current["lines"]:
                current["lines"][-1] += " " + line[1:].strip()
            else:
                current["lines"].append(line)
    return out


class FlatDevice:
    """One device of the flattened design: model family, terminals with the
    nets mapped through the instance hierarchy, the multiplicity SPICE reads
    (``m=``/``mult=``), its parameters and the instance path it sits under."""

    __slots__ = ("name", "model", "terminals", "m", "params", "path")

    def __init__(self, name: str, model: str, terminals: tuple[str, ...], m: int,
                 params: dict[str, str], path: str) -> None:
        self.name, self.model, self.terminals = name, model, terminals
        self.m, self.params, self.path = m, params, path


def parse_device_line(line: str) -> tuple[str, str, tuple[str, ...], int, dict[str, str]]:
    tokens = line.split()
    model_index = next(i for i, t in enumerate(tokens) if "sky130_fd_pr__" in t)
    params = dict(t.split("=", 1) for t in tokens[model_index + 1:] if "=" in t)
    # SPICE parameter names are case-insensitive; xschem writes both m and mult
    supplied = {k.lower(): int(float(v)) for k, v in params.items() if k.lower() in ("m", "mult")}
    if len(set(supplied.values())) > 1:
        raise NetlistError(f"{tokens[0]}: m and mult disagree ({supplied})")
    return (tokens[0], tokens[model_index], tuple(tokens[1:model_index]),
            next(iter(supplied.values()), 1), params)


def flatten_design(subckts: dict[str, dict], top: str) -> tuple[list[FlatDevice], list[dict]]:
    """Every device under ``top`` and every instance on the way.

    A net that is a port of the subcircuit takes the net the instance
    connects it to; any other net is that instance's own and is qualified by
    the instance path, so ``xi1``'s summing node and ``xi2``'s count as two
    nets, as they are two conductors.  Each instance records its own
    ``{port: flattened net}`` map, which is what tells a label inside a cell
    which top-level net it sits on.
    """
    devices: list[FlatDevice] = []
    instances: list[dict] = []

    def expand(sub: str, net_of: dict[str, str], path: str) -> None:
        # SPICE node names are case-insensitive and the vendored comparator
        # writes its ports in upper case in the body (OUTP for outp): a body
        # net is the port whenever it equals one ignoring case.
        ports_of = {p.lower(): p for p in subckts[sub]["ports"]}
        for line in subckts[sub]["lines"]:
            tokens = line.split()
            if line[0] not in "xX":
                raise NetlistError(f"{tokens[0]}: only X statements are laid out")

            def mapped(net: str) -> str:
                port = ports_of.get(net.lower())
                if port is None:
                    return path + net
                return net_of.get(port, port)

            if any("sky130_fd_pr__" in t for t in tokens):
                name, model, terminals, m, params = parse_device_line(line)
                devices.append(FlatDevice(name, model_family(model),
                                          tuple(mapped(t) for t in terminals),
                                          m, params, path))
                continue
            child = tokens[-1]
            ports = subckts[child]["ports"]
            if len(tokens) - 2 != len(ports):
                raise NetlistError(f"{tokens[0]}: {len(tokens) - 2} nets for "
                                   f"{child}'s {len(ports)} ports")
            mapping = {p: mapped(n) for p, n in zip(ports, tokens[1:-1])}
            instances.append({"name": tokens[0], "cell": child, "path": path,
                              "nets": mapping})
            expand(child, mapping, path + tokens[0] + ".")

    expand(top, {}, "")
    return devices, instances


def read_design() -> dict:
    """The flattened schematic the layout is graded against."""
    texts = {name: repo_path(name).read_text() for name in NETLISTS}
    subckts: dict[str, dict] = {}
    for text in texts.values():
        this = parse_subckts(text)
        clash = set(this) & set(subckts)
        if clash:
            raise NetlistError(f"subcircuit defined twice: {sorted(clash)}")
        subckts.update(this)
    ports = parse_ports(texts["design/modulator/modulator.spice"])
    devices, instances = flatten_design(subckts, TOP_CELL)
    top_devices = [d for d in devices if not d.path]
    lines = Counter(d.model for d in devices)
    drawn = Counter()
    for d in devices:
        drawn[d.model] += d.m
    # The same combine pass the extracted netlist gets (layout_common.
    # combine_parallel_devices), run over the flattened schematic: devices
    # sharing a model and all terminals are one device to an LVS pass on
    # either side.  Flattened, exactly one pair folds -- the two OTAs'
    # diode-connected XMB1, both `ibias ibias vssa vssa` -- so the schematic
    # side is compared in its combined form and the folded groups are named
    # in the evidence rather than hidden in an off-by-one.
    raw_lines, combined, _groups = combine_parallel_devices(
        (d.model, d.terminals) for d in devices)
    if raw_lines != lines:
        raise NetlistError("the flattened device lines disagree with their own raw count")
    members: dict[tuple[str, tuple[str, ...]], list[str]] = defaultdict(list)
    for d in devices:
        members[(d.model, symmetric_terminals(d.terminals))].append(d.path + d.name)
    folded = [{"model": model, "terminals": list(key), "devices": len(names),
               "instances": sorted(names)}
              for (model, key), names in sorted(members.items()) if len(names) > 1]
    nets = sorted({t for d in devices for t in d.terminals})
    # Only the nets the top level names in the layout are checked as
    # identifiers; the qualified internal ones (``xi1.sump``) exist to be
    # counted and are never written anywhere.
    check_identifiers(sorted({t for d in top_devices for t in d.terminals} | set(ports)))
    wiring = {}
    for inst in instances:
        if inst["path"]:
            continue
        if inst["name"] not in CELL_STREAMS:
            raise NetlistError(f"{inst['name']}: no cell stream for this instance")
        wiring[inst["name"]] = inst["nets"]
    if set(wiring) != set(CELL_STREAMS):
        raise NetlistError(f"the instances {sorted(wiring)} are not the cells {sorted(CELL_STREAMS)}")
    wiring[LATCH_CELL] = {p: p for p in LATCH_PORTS}
    return {"ports": ports, "subckts": subckts, "devices": devices,
            "top_devices": top_devices, "instances": instances, "wiring": wiring,
            "lines": dict(sorted(lines.items())), "combined": dict(sorted(combined.items())),
            "folded": folded, "drawn": dict(sorted(drawn.items())),
            "nets": nets}


def latch_gates(top_devices: list[FlatDevice]):
    """The latch's gates, recognised structurally from the top-level device
    lines (two NAND2, six inverters), and its nets, both checked against the
    tables the floorplan is driven by."""
    devices = []
    for d in top_devices:
        if len(d.terminals) != 4 or d.model not in ("nfet_01v8", "pfet_01v8"):
            raise NetlistError(f"{d.name}: not a plain 1.8 V MOSFET, cannot sit in the latch row")
        devices.append(row.Device(name=d.name, ta=d.terminals[0], gate=d.terminals[1],
                                  tb=d.terminals[2], bulk=d.terminals[3],
                                  model="nfet" if d.model.startswith("nfet") else "pfet",
                                  l_um=float(d.params["L"]), w_um=float(d.params["W"]), m=d.m))
    gates = {g.out: g for g in build_gates(devices, allow_nand=True)}
    if set(gates) != set(LATCH_GATE_ORDER) or len(LATCH_GATE_ORDER) != len(gates):
        raise NetlistError(
            f"LATCH_GATE_ORDER does not match the latch's gates (symmetric "
            f"difference {sorted(set(gates) ^ set(LATCH_GATE_ORDER))})")
    nets = {VDD, VSS}
    for gate in gates.values():
        for device in (*gate.pull_down, *gate.pull_up):
            nets.update((device.ta, device.tb, device.gate))
    if set(LATCH_NET_ORDER) != nets or len(LATCH_NET_ORDER) != len(nets):
        raise NetlistError(
            f"LATCH_NET_ORDER does not match the latch's nets (symmetric "
            f"difference {sorted(set(LATCH_NET_ORDER) ^ nets)}); update LATCH_NET_ORDER")
    return devices, gates


def expected_labels(design: dict, cells: dict) -> dict:
    """Which net every label of the placed cells sits on, derived from the
    schematic and the cells' own label semantics.

    A label names a port of its cell when the text is one (the comparator's
    are upper-cased), else a port of a cell instantiated *inside* it -- the
    OTA's ``inn``/``inp``/``outp``/``outn`` inside the integrator -- and
    else a net that is that instance's own (``xi1:inn``-style).  Returns
    ``{net: sorted label texts}`` over every placed cell and the top cell's
    own ten port labels.
    """
    children: dict[str, list[dict]] = defaultdict(list)
    for inst in design["instances"]:
        children[inst["path"].split(".")[0]].append(inst)
    by_net: dict[str, set[str]] = defaultdict(set)
    for cid, cell in cells.items():
        for _layer, _datatype, text, _x, _y in cell.labels:
            port = port_name(cid, text)
            net = design["wiring"][cid].get(port)
            if net is None:
                inner = [inst["nets"][port] for inst in children[cid] if port in inst["nets"]]
                if len(inner) > 1:
                    raise RouteError(f"{cid}: label {text!r} names a port of two inner cells")
                net = inner[0] if inner else f"{cid}:{text}"
            by_net[net].add(text)
    for port in design["ports"]:
        by_net[port].add(port)
    return {net: sorted(texts) for net, texts in sorted(by_net.items())}


# --- the latch, a CMOS row ------------------------------------------------------
def latch_flow(klt_cmd: list[str], pdk_args: list[str], out_dir: Path,
               top_devices: list[FlatDevice], say) -> dict:
    """Generate, route, compose, DRC and extract the ``latch`` cell.

    The clock generator's own method with this cell's tables: one
    ``klt gen mos_array`` per netlist device line (``m=N`` drawn as
    ``fingers=N``), two body-tie rings, the shared router on met1/met2, and
    edge pads labelled on met1.pin for its seven top-level nets.
    """
    latch_dir = out_dir / LATCH_CELL
    latch_dir.mkdir(parents=True, exist_ok=True)
    row_devices, gates = latch_gates(top_devices)
    blocks = row.layout_blocks(gates, LATCH_GATE_ORDER)

    say("  klt gen latch device blocks")
    reports = gen_blocks(klt_cmd, pdk_args, latch_dir,
                         [(b, "mos_array", b.upper(), row.mos_params(blocks[b].device))
                          for b in sorted(blocks)])
    for block_id, report in reports.items():
        blocks[block_id].report = report
    probe_report = reports[sorted(blocks)[0]]
    (latch_dir / "orient_probe.json").write_text(json.dumps(probe_report) + "\n")
    check_orientation_agrees(klt_cmd, latch_dir, "orient_probe.json", probe_report["bbox_um"])

    extents = row.place(blocks, LATCH_GATE_ORDER)
    for ring_id, add_well, net in row.RING_BLOCKS:
        ring_row = "nfet_row" if ring_id == "ptapring" else "pfet_row"
        params, origin = ring_params([extents[ring_row]], add_well)
        ring_report = gen_blocks(klt_cmd, pdk_args, latch_dir,
                                 [(ring_id, "guard_ring", ring_id.upper(), params)])[ring_id]
        block = row.Block(ring_id, row.NONE, {"TAP_W": net})
        block.origin = origin
        block.report = ring_report
        blocks[ring_id] = block
    for block_id in sorted(blocks):
        have = {p["name"] for p in blocks[block_id].report["ports"]}
        want = set(blocks[block_id].nets)
        if not want <= have:
            raise RouteError(f"{block_id}: net table names ports the generator "
                             f"did not emit: {sorted(want - have)}")

    say("  route the latch (met1/met2, the shared router)")
    anchors, straps, mcons = row.collect_anchors(blocks)
    xs: list[float] = []
    ys: list[float] = []
    for b in blocks.values():
        bb = b.bbox
        xs += [bb["x0"], bb["x1"]]
        ys += [bb["y0"], bb["y1"]]
    router = row.Router(min(xs), max(xs), min(ys), max(ys))
    for net, rect in straps:
        router.add_met1(net, [rect])
    for x, y in mcons:
        router.add_mcon(x, y)
    for a in anchors:
        a.jog_um = 0.0
    by_net = group_anchors_by_net(anchors, LATCH_NET_ORDER)
    channels = extents["channels"]
    summary: dict[str, dict] = {}
    for net in LATCH_NET_ORDER:
        summary[net] = row.route_net(router, net, by_net[net], channels)

    x_lo, y_lo, y_hi = min(xs), min(ys), max(ys)
    half = PIN_PAD_UM / 2
    pads: dict[str, dict] = {}
    for net in LATCH_NORTH_PADS:
        drain = row.block_of(blocks, net, "pfet")
        col = row.column_of(summary[net], drain.block_id, "U0_D")
        y_pad = y_hi - half
        row.add_edge_pad(router, net, [Rect.centred(col, y_pad, PIN_PAD_UM, PIN_PAD_UM)],
                         (col, y_pad), via_at=(col, y_pad))
        pads[net] = {"edge": "north", "x_um": col, "y_um": y_pad}
    for net, gate_block in LATCH_SOUTH_PADS:
        col = row.column_of(summary[net], gate_block, "U0_G")
        y_pad = y_lo + half
        row.add_edge_pad(router, net, [Rect.centred(col, y_pad, PIN_PAD_UM, PIN_PAD_UM)],
                         (col, y_pad), via_at=(col, y_pad))
        pads[net] = {"edge": "south", "x_um": col, "y_um": y_pad}
    for net in LATCH_WEST_PADS:
        y_sp = summary[net]["spine_y_um"]
        x_sp = summary[net]["spine_x_um"][0]
        pad = Rect.um(x_lo - half, y_sp - half, x_lo + half, y_sp + half)
        bridge = Rect.hwire(x_lo, x_sp, y_sp, WIRE_UM)
        row.add_edge_pad(router, net, [pad, bridge], (x_lo, y_sp))
        pads[net] = {"edge": "west", "x_um": x_lo, "y_um": y_sp}

    draw_params = finalize_routing(router, summary)
    compose_req = compose_request(
        LATCH_CELL,
        [{"id": b, "generator_report": f"{b}.json", "orientation": blocks[b].orientation}
         for b in sorted(blocks)],
        sorted(blocks),
        {b: dict(blocks[b].origin) for b in sorted(blocks)})
    route_summary = {
        "block_origins_um": {b: dict(blocks[b].origin) for b in sorted(blocks)},
        "block_orientation": {b: blocks[b].orientation for b in sorted(blocks)},
        "floorplan_um": {k: r3(extents[k]) for k in ("nfet_row", "pfet_row")},
        "channels_um": {k: r3(channels[k]) for k in channels},
        "gate_order": list(LATCH_GATE_ORDER),
        "gates": {out: {"kind": gates[out].kind,
                        "nfet": [d.name for d in gates[out].pull_down],
                        "pfet": [d.name for d in gates[out].pull_up],
                        "inputs": list(gates[out].inputs)}
                  for out in LATCH_GATE_ORDER},
        "pins": pads,
        "met2_columns_reserved": len(router.used_cols),
        "nets": summary,
    }
    drc = draw_compose_and_drc(
        klt_cmd, pdk_args, latch_dir, LATCH_CELL, draw_params, compose_req,
        route_summary, say=say, draw_step="  klt draw + klt gen-compose (latch cell)",
        drc_step="  klt drc (latch cell, sky130 deck)")

    say("  klt extract (latch cell)")
    # The cell's own labels sit in its ROUTE sub-cell, so they are promoted
    # (no --top-cell-pins here): its seven pads must all come back as pins.
    run([*klt_cmd, "extract", f"{LATCH_CELL}.gds", "--deck", "sky130", "--top", LATCH_CELL]
        + pdk_args + ["-o", f"{LATCH_CELL}.extract.spice", "--format", "json"], cwd=latch_dir)
    netlist = (latch_dir / f"{LATCH_CELL}.extract.spice").read_text()
    raw, merged = parse_extract_devices(netlist)
    family = {v: k for k, v in row.FAMILY.items()}
    got = Counter({family[k.replace("sky130_fd_pr__", "")]: v for k, v in merged.items()})
    want = Counter(d.model for d in row_devices)
    if got != want:
        raise RuntimeError(f"latch cell: merged device count {dict(got)} != the netlist's {dict(want)}")
    found_nets = extract_nets(netlist)
    if len(found_nets) != len(LATCH_NET_ORDER):
        raise RuntimeError(f"latch cell: {len(found_nets)} extracted nets, "
                           f"the schematic has {len(LATCH_NET_ORDER)}")
    pins = extract_pin_names(netlist)
    if pins != sorted(LATCH_PORTS):
        raise RuntimeError(f"latch cell: extracted pins {pins} != its pads {sorted(LATCH_PORTS)}")
    return {"drc": drc, "route": route_summary,
            "device_counts": {"lines": dict(Counter(d.model for d in row_devices)),
                              "drawn": {k: v for k, v in sorted(Counter(
                                  {m: sum(d.m for d in row_devices if d.model == m)
                                   for m in ("nfet", "pfet")}).items())},
                              "raw_extracted": dict(sorted(raw.items()))},
            "net_count": len(found_nets), "pins": pins}


# --- landing points (klt's access search) ---------------------------------------
def scratch_copy(klt_cmd: list[str], probe_dir: Path, stem: str, gds: Path, cell: str,
                 shapes: list[dict], labels: list[dict]) -> tuple[Path, str]:
    """A scratch compose of one cell stream at the origin with a ``klt draw``
    block of extra shapes and labels beside it.

    ``ports_from_labels`` searches the cell it is given, so a keepout or a
    scratch label has to be inside that cell's hierarchy to be seen: a sibling
    block in the probe compose is ignored.  The copy lives only under the
    flow's scratch directory; nothing of it reaches the committed stream.
    ``klt draw`` writes no empty layout, so the block always carries one
    far-away scratch rectangle.
    """
    if not shapes:
        shapes = [{"layer": list(KEEPOUT_LAYER), "rect_um": [-50.0, -50.0, -49.0, -49.0]}]
    (probe_dir / f"{stem}.draw.request.json").write_text(
        json.dumps({"shapes": shapes, "labels": labels}) + "\n")
    r = run([*klt_cmd, "draw", "--params", f"{stem}.draw.request.json", "--cell-name", "SCRATCH",
             "-o", f"{stem}.scratch.gds", "--format", "json"], cwd=probe_dir)
    (probe_dir / f"{stem}.draw.json").write_text(r.stdout)
    req = {"schema": "klt.gen_compose.request/1", "pdk": {"variant": PDK_VARIANT},
           "blocks": [{"id": "m", "cell": {"gds_path": rel(gds, probe_dir), "cell_name": cell}},
                      {"id": "s", "generator_report": f"{stem}.draw.json"}],
           "placement": {"strategy": "explicit", "order": ["m", "s"],
                         "origins_um": {"m": {"x": 0.0, "y": 0.0}, "s": {"x": 0.0, "y": 0.0}}},
           "connectivity": [], "options": {"cell_name": "SCRATCH_TOP", "output": f"{stem}.gds"}}
    (probe_dir / f"{stem}.compose.json").write_text(json.dumps(req, indent=1) + "\n")
    run([*klt_cmd, "gen-compose", f"{stem}.compose.json", "--format", "json"], cwd=probe_dir)
    return probe_dir / f"{stem}.gds", "SCRATCH_TOP"


def probe_cell(klt_cmd: list[str], out_dir: Path, tag: str, gds: Path, cell: str,
               names: list[str], keepouts: list[tuple[float, float, float, float]] = (),
               label_layers: tuple[tuple[int, int], ...] = (L_MET1_PIN,),
               base: str = "met1") -> dict:
    """``ports_from_labels`` + ``access`` over one cell stream, in its own
    frame: per label the certified landing and its pad sides.

    ``keepouts`` are ``(x0, y0, x1, y1)`` rectangles, on a scratch layer, the
    search must step around: the pads already accepted for other labels, grown
    to a full pitch, so two independently certified landings never land within
    a pitch of each other (klt certifies each against the cell's own geometry,
    not against the others).  The search reads keepout shapes from the cell
    it is given, not from a sibling block, so they are composed into a
    scratch copy of the stream first and that copy is probed.
    """
    probe_dir = out_dir / "probes"
    probe_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{tag}-{len(keepouts)}"
    # The ladder's footprint must stand on none of the cell's met3/met4: a
    # landing whose base is met3 (a run landing) is that met3, so met3 drops
    # out of the keepout set for it.
    keepout_layers = [layer for layer in OBSTACLE_LAYERS if not (base == "met3" and layer == L_MET3)]
    access = {"up_to": "metal5", "via_array": [1, 1],
              "keepout_layers": [{"layer": l, "datatype": d} for l, d in
                                 (*keepout_layers, (70, 44), (71, 44), KEEPOUT_LAYER)],
              "grid_um": ACCESS_GRID_UM, "max_candidates": ACCESS_MAX_CANDIDATES}
    if keepouts:
        shapes = [{"layer": list(KEEPOUT_LAYER), "rect_um": list(r)} for r in keepouts]
        gds, cell = scratch_copy(klt_cmd, probe_dir, f"{stem}-ko", gds, cell, shapes, [])
    req = {"schema": "klt.gen_compose.request/1", "pdk": {"variant": PDK_VARIANT},
           "blocks": [{"id": "m", "cell": {
               "gds_path": rel(gds, probe_dir), "cell_name": cell,
               "ports_from_labels": {
                   "layers": [{"layer": l, "datatype": d} for l, d in label_layers],
                   "names": names, "access": access}}}],
           "placement": {"strategy": "explicit", "order": ["m"],
                         "origins_um": {"m": {"x": 0.0, "y": 0.0}}},
           "connectivity": [],
           "options": {"cell_name": f"probe_{stem}", "output": f"probe_{stem}.gds"}}
    (probe_dir / f"{stem}.json").write_text(json.dumps(req, indent=1) + "\n")
    r = run([*klt_cmd, "gen-compose", f"{stem}.json", "--format", "json"],
            cwd=probe_dir, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"the ports_from_labels probe {stem} failed (rc={r.returncode}): "
                           f"{(r.stdout or r.stderr)[-1500:]}")
    report = json.loads(r.stdout)
    if report.get("error"):
        raise RuntimeError(f"the ports_from_labels probe {stem}: {report['error']}")
    block = report["blocks"][0]
    found = {p["name"]: p for p in block.get("derived_ports", [])}
    if set(found) != set(names):
        raise RuntimeError(f"probe {stem}: derived {sorted(found)}, asked for {sorted(names)}")
    ports = {}
    for name in names:
        landing = found[name].get("landing")
        if landing is None:
            raise RuntimeError(f"probe {stem}: label {name!r} has no landing point")
        ports[name] = {
            "label_frame": [found[name]["label_um"]["x"], found[name]["label_um"]["y"]],
            "landing_frame": [landing["x_um"], landing["y_um"]],
            "pad_sides_um": {k: round(v, 4) for k, v in sorted((landing.get("pad_sides_um") or {}).items())},
            "via_count": landing["via_count"],
            "candidates_evaluated": landing.get("candidates_evaluated"),
        }
    return {"bbox_frame": block["bbox_um"], "source_digest": block["source_digest"],
            "ports": ports}


def run_landing(klt_cmd: list[str], out_dir: Path, tag: str, gds: Path, layout, cell: str,
                text: str, label_xy: tuple[float, float]) -> dict:
    """The landing of a port in ``RUN_LANDINGS``: on the met3 run the port's
    own label sits over (the OTA escape that reaches the pad), found by
    reading the stream, then certified by ``ports_from_labels`` through a
    scratch label on met3.pin ``RUN_LANDING_OFFSET_UM`` east of the pad."""
    x_l, y_l = label_xy
    runs = [(x0, y0, x1, y1) for layer, datatype, x0, y0, x1, y1 in gds_flatten(layout, cell)
            if (layer, datatype) == L_MET3 and x0 < x_l < x1 and y0 < y_l < y1]
    if not runs:
        raise RouteError(f"{tag}.{text}: its label sits over no met3 run (RUN_LANDINGS is stale)")
    # the escape run is the widest met3 shape under the label; the others are
    # the via stack's own landing pads, inside it
    x0, y0, x1, y1 = max(runs, key=lambda r: r[2] - r[0])
    if any(not (x0 <= a <= c <= x1 and y0 <= b <= d <= y1) for a, b, c, d in runs):
        raise RouteError(f"{tag}.{text}: the met3 shapes under its label are not one run with "
                         f"pads inside: {runs}")
    x_run = snap(x_l + RUN_LANDING_OFFSET_UM)
    if not (x0 + 0.3 < x_run < x1 - 0.3):
        raise RouteError(f"{tag}.{text}: the met3 run under its label spans x {x0}..{x1}, too "
                         f"short for a landing {RUN_LANDING_OFFSET_UM} um east of the pad")
    probe_dir = out_dir / "probes"
    probe_dir.mkdir(parents=True, exist_ok=True)
    copy_gds, copy_cell = scratch_copy(
        klt_cmd, probe_dir, f"{tag}-{text}-run", gds, cell, [],
        [{"layer": list(L_MET3_PIN), "text": text, "at_um": [x_run, y_l]}])
    probe = probe_cell(klt_cmd, out_dir, f"{tag}-{text}", copy_gds, copy_cell, [text],
                       label_layers=(L_MET3_PIN,), base="met3")
    port = dict(probe["ports"][text])
    lx, ly = port["landing_frame"]
    # the search snaps to its own grid, so the landing is the label's
    # neighbourhood, on the run, never elsewhere on the net
    if abs(lx - x_run) > 2 * ACCESS_GRID_UM or abs(ly - y_l) > 2 * ACCESS_GRID_UM \
            or not (x0 + 0.3 < lx < x1 - 0.3 and y0 < ly < y1):
        raise RouteError(f"{tag}.{text}: the run landing came back at {port['landing_frame']}, "
                         f"not on the scratch label's run near {[x_run, y_l]} (run {runs[0]})")
    port.update({"base": "met3", "label_frame": [x_l, y_l], "run_um": [x0, y0, x1, y1],
                 "scratch_label_um": [x_run, y_l]})
    return port


def certify_landings(klt_cmd, out_dir, tag: str, gds: Path, cell: str, names: list[str]) -> dict:
    """Probe every label, then move any landing that sits within a pitch of
    an already accepted one (klt certifies each landing against the cell's
    geometry, not against the other landings)."""
    probe = probe_cell(klt_cmd, out_dir, tag, gds, cell, names)
    accepted: dict[str, list[float]] = {}

    def near(ax: float, ay: float, x: float, y: float) -> bool:
        return abs(ax - x) < TOP_PITCH_UM - 1e-9 and abs(ay - y) < TOP_PITCH_UM - 1e-9

    for name in names:
        x, y = probe["ports"][name]["landing_frame"]
        clash = [n for n, (ax, ay) in accepted.items() if near(ax, ay, x, y)]
        if clash:
            # a pad that does not overlap this square is a full pitch out
            grow = TOP_PITCH_UM - TOP_W_UM / 2
            keepouts = [(ax - grow, ay - grow, ax + grow, ay + grow) for ax, ay in accepted.values()]
            moved = probe_cell(klt_cmd, out_dir, tag, gds, cell, [name], keepouts)
            probe["ports"][name] = {**moved["ports"][name], "re_probed_clear_of": sorted(clash)}
            x, y = probe["ports"][name]["landing_frame"]
            if any(near(ax, ay, x, y) for ax, ay in accepted.values()):
                raise RouteError(f"{tag}: label {name!r} still lands within a pitch of "
                                 f"{sorted(clash)} after re-probing")
        accepted[name] = [x, y]
    return probe


# --- the top-level router: met3 horizontal, met4 vertical, over the cells -------
class TopRouter(RouterBase):
    """Wiring above the placed cells, with their met3/met4 as obstacles.

    The cell routers' split two planes higher: met3 carries every horizontal
    run, met4 every vertical trunk, one width throughout (the landing pad
    side), so a run never stands wider than the pad it leaves and introduces
    no notch.  Every rectangle is checked against this router's own metal on
    its layer *and* against the placed cells' shapes on that layer
    (``obstacles``, read from the pinned streams) before it is drawn; a
    blocked proposal raises rather than detouring -- the route plan chooses
    another track or column through ``track``/``column``.
    """

    def __init__(self, x_lo: float, x_hi: float, y_lo: float, y_hi: float) -> None:
        super().__init__(x_lo, x_hi, y_lo, y_hi)
        self.obstacles: dict[tuple[int, int], list[Rect]] = defaultdict(list)
        self.planes = {L_MET3: self.met3, L_MET4: self.met4}
        self.via3_cuts: list[tuple[str, float, float]] = []

    def add_obstacles(self, layer, rects) -> None:
        self.obstacles[layer].extend(rects)

    def plane_free(self, layer, net: str, rects: list[Rect],
                   clearance: float = TOP_SPACE_UM) -> bool:
        if not self._free(self.planes[layer], net, rects, clearance):
            return False
        gap = Rect.um(0.0, 0.0, clearance, clearance).x1
        return all(not rect.clashes(ob, gap) for rect in rects for ob in self.obstacles[layer])

    def put(self, layer, net: str, rects: list[Rect]) -> None:
        if not self.plane_free(layer, net, rects):
            raise RouteError(f"{net}: {[r.as_um() for r in rects]} on {layer} is not free")
        self.add_met(layer, self.planes[layer], net, rects)

    def ladder(self, net: str, x: float, y: float, met1: float = LANDING_MET1_UM,
               top: tuple[int, int] = L_MET4, base: str = "met1") -> None:
        """The via stack ``ports_from_labels`` certified at a landing: met1
        pad, via1, met2 pad, via2, met3 pad and -- unless ``top`` is met3 --
        via3 and the met4 pad, at the certified sides (never wider).  A landing
        that leaves on a met3 jog stops at met3: a met4 pad there would sit
        0.2 um from the jog's trunk column, a notch on its own net.  With
        ``base="met3"`` the landing is on the cell's own met3 run (a
        ``RUN_LANDINGS`` port): only the via3 and the met4 pad are drawn.
        The met3 and met4 pads are checked against this router's own metal
        before they are drawn -- klt certifies a landing against the cell,
        not against the wires drawn around it."""
        if base == "met1":
            self.add_met1(net, [Rect.centred(x, y, met1, met1)])
            self.add_shape(L_VIA, Rect.centred(x, y, VIA_UM, VIA_UM))
            self.add_shape(L_MET2, Rect.centred(x, y, LANDING_MET2_UM, LANDING_MET2_UM), net)
            self.add_shape(L_VIA2, Rect.centred(x, y, VIA2_UM, VIA2_UM))
            self.put(L_MET3, net, [Rect.centred(x, y, TOP_W_UM, TOP_W_UM)])
        if top == L_MET4:
            self.put(L_MET4, net, [Rect.centred(x, y, TOP_W_UM, TOP_W_UM)])
            self.add_shape(L_VIA3, Rect.centred(x, y, VIA3_UM, VIA3_UM))
            self.via3_cuts.append((net, x, y))

    def pad(self, net: str, x: float, y: float, mcon: bool = False, label: bool = True) -> None:
        """A 1.0 um met1 pad with the ladder to met4 from its centre, in free
        space (the block's edge, or a guard-ring tap when ``mcon``); labelled
        on met1.pin unless ``label`` is off (a ring tie is not a port)."""
        self.add_met1(net, [Rect.centred(x, y, PIN_PAD_UM, PIN_PAD_UM)])
        if mcon:
            self.add_mcon(x, y)
        self.ladder(net, x, y, met1=PIN_PAD_UM)
        if label:
            self.labels.append((L_MET1_PIN, net, x, y))

    def tie(self, net: str, x: float, y: float) -> None:
        """A via3 where one of the net's trunks (met4) crosses one of its
        spines (met3); both wires overlap there, so the pad is the overlap.
        A cut within a wire width of the net's own previous cut would merge
        into one oversized cut (via3.width.1), so it is skipped -- the
        overlapping metal already joins them."""
        if any(n == net and abs(cx - x) < TOP_W_UM and abs(cy - y) < TOP_W_UM
               for n, cx, cy in self.via3_cuts):
            return
        if any(n != net and abs(cx - x) < TOP_W_UM and abs(cy - y) < TOP_W_UM
               for n, cx, cy in self.via3_cuts):
            raise RouteError(f"via3 of {net} at ({x}, {y}) within a wire width of another net's")
        self.add_shape(L_VIA3, Rect.centred(x, y, VIA3_UM, VIA3_UM))
        self.via3_cuts.append((net, x, y))

    def trunk(self, net: str, x: float, ya: float, yb: float) -> None:
        self.put(L_MET4, net, [Rect.vwire(x, ya, yb, TOP_W_UM)])

    def spine(self, net: str, y: float, xa: float, xb: float) -> None:
        self.put(L_MET3, net, [Rect.hwire(xa, xb, y, TOP_W_UM)])

    def track(self, net: str, xa: float, xb: float, y_pref: float, steps: int = 400) -> float:
        """The free met3 track nearest ``y_pref`` for a run ``xa..xb``."""
        return self._search(net, Rect.hwire, (xa, xb), y_pref, L_MET3, steps, "track")

    def column(self, net: str, ya: float, yb: float, x_pref: float, steps: int = 400) -> float:
        """The free met4 column nearest ``x_pref`` for a run ``ya..yb``."""
        return self._search(net, lambda a, b, x, w: Rect.vwire(x, a, b, w), (ya, yb), x_pref,
                           L_MET4, steps, "column")

    def _search(self, net, wire, span, pref, layer, steps, what) -> float:
        a, b = span
        for k in range(steps + 1):
            for off in ((0.0,) if k == 0 else (-k * TOP_PITCH_UM, k * TOP_PITCH_UM)):
                value = snap(pref + off)
                if self.plane_free(layer, net, [wire(a, b, value, TOP_W_UM)]):
                    return value
        raise RouteError(f"no free {what} for {net} near {pref} over {span}")


# --- the floorplan ---------------------------------------------------------------
class Cell:
    """A placed cell stream: its origin and orientation, its placed bbox,
    its ports' placed landings, the labels it carries and its met3/met4."""

    def __init__(self, cid: str, gds: Path, cell_name: str, orientation: str,
                 origin: tuple[float, float], wiring: dict[str, str]) -> None:
        self.id = cid
        self.gds = gds
        self.cell_name = cell_name
        self.orientation = orientation
        self.origin = {"x": origin[0], "y": origin[1]}
        self.wiring = wiring
        self.bbox: dict[str, float] = {}
        self.ports: dict[str, dict] = {}
        self.labels: list[tuple] = []
        self.obstacles: dict[tuple[int, int], list[Rect]] = {}
        self.source_digest: str | None = None

    def place_point(self, x: float, y: float) -> tuple[float, float]:
        px, py = orient_xy(x, y, self.orientation)
        return snap(px + self.origin["x"]), snap(py + self.origin["y"])

    def place(self, frame: dict) -> None:
        """Place a frame probe (own-frame bbox, landings, labels): everything
        to this cell's origin and orientation, and its met3/met4 read as
        obstacles."""
        bb = frame["bbox_frame"]
        corners = [self.place_point(bb[kx], bb[ky])
                   for kx in ("x0", "x1") for ky in ("y0", "y1")]
        self.bbox = {"x0": min(p[0] for p in corners), "y0": min(p[1] for p in corners),
                     "x1": max(p[0] for p in corners), "y1": max(p[1] for p in corners)}
        self.source_digest = frame["source_digest"]
        for name, info in frame["ports"].items():
            port = port_name(self.id, name)
            if port not in self.wiring:
                raise RouteError(f"{self.id}: label {name!r} is not one of its ports")
            lx, ly = info["label_frame"]
            px, py = info["landing_frame"]
            self.ports[port] = {**info, "net": self.wiring[port],
                                "label_um": list(self.place_point(lx, ly)),
                                "landing_um": list(self.place_point(px, py))}
        if set(self.ports) != set(self.wiring):
            raise RouteError(f"{self.id}: landings {sorted(self.ports)} are not its ports "
                             f"{sorted(self.wiring)}")
        self.labels = [(l, d, t, *self.place_point(x, y)) for l, d, t, x, y in frame["labels"]]
        layout = read_layout(self.gds)
        transform = Transform.gds(self.origin["x"], self.origin["y"],
                                  reflect=(self.orientation == "mirror_y"))
        obstacles: dict[tuple[int, int], list[Rect]] = defaultdict(list)
        for layer, datatype, x0, y0, x1, y1 in gds_flatten(layout, self.cell_name, transform):
            if (layer, datatype) in OBSTACLE_LAYERS:
                obstacles[(layer, datatype)].append(Rect.um(x0, y0, x1, y1))
        self.obstacles = dict(obstacles)

    def landing(self, port: str) -> tuple[float, float]:
        return tuple(self.ports[port]["landing_um"])


def frame_of(layout, cell_name: str, probe: dict) -> dict:
    """The probe's result plus every met1.pin label of the stream, in its
    own frame."""
    pin_labels = [t for t in gds_labels(layout, cell_name) if (t[0], t[1]) == L_MET1_PIN]
    return {**probe, "labels": pin_labels,
            "unprobed_labels": sorted({t[2] for t in pin_labels} - set(probe["ports"]))}


def floorplan(cells: dict[str, Cell]) -> dict:
    """The block's fixed points: the channel's edges, the west pin column,
    the south pin row (the decimator-facing edge), and the core the ring
    encloses."""
    integrators = [c for c in cells.values() if c.id.startswith("xi")]
    xw = snap(min(c.bbox["x0"] for c in integrators) - PIN_MARGIN_UM)
    xe = snap(max(c.bbox["x1"] for c in integrators) + PIN_MARGIN_UM)
    core = {"x0": snap(xw - PIN_PAD_UM / 2), "x1": snap(xe + PIN_PAD_UM / 2),
            "y0": snap(min(c.bbox["y0"] for c in cells.values()) - EDGE_MARGIN_UM),
            "y1": snap(max(c.bbox["y1"] for c in cells.values()) + EDGE_MARGIN_UM)}
    return {"x_west": xw, "x_east": xe, "y_south": snap(core["y0"] + PIN_PAD_UM / 2), "core": core}


# --- the route plan ----------------------------------------------------------------
class Plan:
    """The top-level wiring, net by net, over a :class:`TopRouter`.

    Every net's route is a few calls on the primitives above, recorded as it
    is drawn so the committed summary says which landings each net joins and
    where its wire runs.
    """

    def __init__(self, router: TopRouter, cells: dict[str, Cell]) -> None:
        self.r = router
        self.cells = cells
        self.nets: dict[str, dict] = {net: {"landings": [], "ties": [], "spines": [], "trunks": []}
                                      for net in NET_ORDER}

    def L(self, cid: str, port: str) -> tuple[float, float]:
        return self.cells[cid].landing(port)

    def land(self, net: str, cid: str, port: str, top: tuple[int, int] = L_MET4) -> tuple[float, float]:
        """Draw the certified ladder at ``cid.port``, which must be on ``net``."""
        cell = self.cells[cid]
        if cell.ports[port]["net"] != net:
            raise RouteError(f"{cid}.{port} is on {cell.ports[port]['net']!r}, not {net!r}")
        x, y = cell.landing(port)
        self.r.ladder(net, x, y, top=top, base=cell.ports[port].get("base", "met1"))
        entry = {"cell": cid, "port": port, "landing_um": [x, y]}
        if cell.ports[port].get("base") == "met3":
            entry["base"] = ("the cell's own met3 run, an OTA escape: via3 and met4 pad only "
                             "(RUN_LANDINGS)")
        self.nets[net]["landings"].append(entry)
        return x, y

    def tie(self, net: str, x: float, y: float) -> None:
        self.r.tie(net, x, y)
        self.nets[net]["ties"].append([x, y])

    def spine(self, net: str, y: float, xa: float, xb: float) -> None:
        self.r.spine(net, y, xa, xb)
        self.nets[net]["spines"].append({"y_um": y, "x_um": r3([xa, xb])})

    def trunk(self, net: str, x: float, ya: float, yb: float) -> None:
        self.r.trunk(net, x, ya, yb)
        self.nets[net]["trunks"].append({"x_um": x, "y_um": r3([ya, yb])})

    def column_of(self, net: str) -> float:
        """The net's shared trunk column through both integrators: its own
        landing x, or the column ``SHARED_COLUMNS`` gives it."""
        return SHARED_COLUMNS.get(net, self.L("xi2", net)[0])

    def land_shared(self, net: str, cid: str, col: float) -> tuple[float, float]:
        """Land on an integrator's port of a shared net, jogging on met3 at
        the landing's y onto ``col`` when that is not the landing's own x
        (the ladder then stops at met3; the via3 at the column ties the jog
        to the trunk)."""
        x, y = self.land(net, cid, net, top=(L_MET3 if abs(col - self.L(cid, net)[0]) > 1e-9 else L_MET4))
        if abs(col - x) > 1e-9:
            self.spine(net, y, min(x, col), max(x, col))
            self.tie(net, col, y)
            self.nets[net]["landings"][-1]["jog_to_x_um"] = col
        return x, y
    def _column_from(self, net: str, landing: tuple[float, float], y_end: float) -> float:
        """The free met4 column nearest a landing's own x for a trunk between
        the landing and ``y_end``, with a met3 jog at the landing's y onto it
        when it moved (an obstacle -- a capacitor riser of the cell -- stood in
        the landing's own column).  The landing's ladder stops at met3; the
        caller ties it to the trunk."""
        x, y = landing
        col = self.r.column(net, min(y, y_end), max(y, y_end), x)
        if abs(col - x) > 1e-9:
            self.spine(net, y, min(x, col), max(x, col))
            self.nets[net]["landings"][-1]["jog_to_x_um"] = col
        return col

    def rise(self, net: str, cid: str, port: str, x_far: float, y_pref: float) -> tuple[float, float]:
        """From ``cid.port`` to the free met3 track nearest ``y_pref`` over
        ``column..x_far`` (two pitches of margin either side): the near end
        of every trunk-and-spine link.  Returns ``(column, track y)``."""
        landing = self.land(net, cid, port, top=L_MET3)
        x, y = landing
        col = self._column_from(net, landing, y_pref)
        lo = min(col, x_far) - 2 * TOP_PITCH_UM
        hi = max(col, x_far) + 2 * TOP_PITCH_UM
        y_t = self.r.track(net, lo, hi, y_pref)
        self.trunk(net, col, y_t, y)
        self.tie(net, col, y)
        self.tie(net, col, y_t)
        return col, y_t

    def descend(self, net: str, cid: str, port: str, y_from: float) -> float:
        """The far end of a link: land on ``cid.port`` and run a met4 trunk
        from the spine's track ``y_from`` down (or up) to it on the free
        column nearest the landing.  Returns the column the spine must reach."""
        landing = self.land(net, cid, port, top=L_MET3)
        x, y = landing
        col = self._column_from(net, landing, y_from)
        self.trunk(net, col, y_from, y)
        self.tie(net, col, y)
        self.tie(net, col, y_from)
        return col


#: Every net the top level routes, in the order it routes them: the two
#: supplies first (most anchors), then the shared nets, the clock phases,
#: the comparator and latch links, and the ports' own runs last.
NET_ORDER = (VSS, VDD, "vrefp", "vrefn", "vcm", "ibias", "dp", "dn",
             "phi1e", "phi1", "phi1b", "phi2", "clk", "o2n", "o2p", "outp", "outn",
             "o1p", "o1n", "bs", "vinp", "vinn")


def route_all(cells: dict[str, Cell], fp: dict) -> tuple[TopRouter, Plan, dict]:
    """Draw every top-level net; return the router, the plan and the pin
    table."""
    core = fp["core"]
    r = TopRouter(core["x0"], core["x1"], core["y0"], core["y1"])
    for cid in BLOCK_IDS:
        for layer, rects in cells[cid].obstacles.items():
            r.add_obstacles(layer, rects)
    plan = Plan(r, cells)
    pins: dict[str, dict] = {}
    xw, xe, ch0, ch1 = fp["x_west"], fp["x_east"], fp["ch_y0"], fp["ch_y1"]
    ys = fp["y_south"]
    south = {net: snap(xe - off) for net, off in SOUTH_PAD_OFFSETS.items()}

    # -- 1. the twelve nets both integrators share: one trunk through the channel
    for net in SHARED_NETS:
        col = plan.column_of(net)
        _, y2 = plan.land_shared(net, "xi2", col)
        _, y1 = plan.land_shared(net, "xi1", col)
        plan.trunk(net, col, y2, y1)

    # -- 2. the clock generator: its supplies and its four phases -------------------
    for net in (VSS, VDD):
        col = plan.column_of(net)
        x, y = plan.land(net, "xclk", net)
        plan.spine(net, y, min(x, col), max(x, col))
        plan.tie(net, col, y)
    for net in PHASES:
        col = plan.column_of(net)
        x, y_t = plan.rise(net, "xclk", net, col, ch0 + PHASE_TRACKS[net])
        plan.spine(net, y_t, col, x)
        plan.tie(net, col, y_t)

    # -- 3. vdda: its west pad, then east along the channel's bottom to the --------
    #       comparator's VDD and the latch's vdda pad
    col_dd, col_ss = plan.column_of(VDD), plan.column_of(VSS)
    x_lv_dd, y_lv_dd = plan.L(LATCH_CELL, VDD)
    x_lv_ss, y_lv_ss = plan.L(LATCH_CELL, VSS)
    x_cmp_dd, y_cmp_dd = plan.L("xcmp", VDD)
    x_cmp_ss, y_cmp_ss = plan.L("xcmp", VSS)
    x_dd = snap(x_lv_dd - 2 * TOP_PITCH_UM)   # the latch's vssa trunk owns the pad column
    y_dd = r.track(VDD, xw, x_dd, ch0 + WEST_TRACKS[VDD])
    r.pad(VDD, xw, y_dd)
    pins[VDD] = {"edge": "west", "x_um": xw, "y_um": y_dd}
    plan.spine(VDD, y_dd, xw, x_dd)
    plan.tie(VDD, col_dd, y_dd)
    plan.tie(VDD, x_dd, y_dd)
    plan.trunk(VDD, x_dd, y_dd, y_lv_dd)
    plan.land(VDD, LATCH_CELL, VDD)
    plan.spine(VDD, y_lv_dd, x_dd, x_lv_dd)
    plan.tie(VDD, x_dd, y_lv_dd)
    plan.descend(VDD, "xcmp", VDD, y_dd)
    plan.tie(VDD, plan.nets[VDD]["landings"][-1].get("jog_to_x_um", x_cmp_dd), y_dd)

    # -- 4. vssa east along the channel's bottom to the comparator's GND and the
    #       latch's vssa pad (its west pad is the guard ring's tie, drawn in tie_ring)
    y_ss = r.track(VSS, col_ss, x_lv_ss, ch0 + VSSA_LONG_TRACK)
    plan.spine(VSS, y_ss, col_ss, x_lv_ss)
    plan.tie(VSS, col_ss, y_ss)
    plan.tie(VSS, x_lv_ss, y_ss)
    plan.land(VSS, LATCH_CELL, VSS)
    plan.trunk(VSS, x_lv_ss, y_ss, y_lv_ss)
    plan.descend(VSS, "xcmp", VSS, y_ss)
    plan.tie(VSS, plan.nets[VSS]["landings"][-1].get("jog_to_x_um", x_cmp_ss), y_ss)

    # -- 5. the comparator: phi1 is its clock, xi2's outputs are its inputs ---------
    col_phi1 = plan.column_of("phi1")
    x_clk, y_c = plan.rise("phi1", "xcmp", "clk", col_phi1, ch0 + CMP_CLK_TRACK)
    plan.spine("phi1", y_c, col_phi1, x_clk)
    plan.tie("phi1", col_phi1, y_c)
    for net, src, dst in (("o2n", "voutn", "vinn"), ("o2p", "voutp", "vinp")):
        x_in, y_in = plan.L("xcmp", dst)
        x_out, y = plan.rise(net, "xi2", src, x_in, ch0 + O2_TRACKS[net])
        x_in = plan.descend(net, "xcmp", dst, y)
        plan.spine(net, y, x_out, x_in)

    # -- 6. the comparator's outputs into the latch's south pads ---------------------
    # Each net rises from its comparator pad to the free track nearest the
    # latch pads' own y and descends onto its pad; the second one takes the
    # next track, since the two pads share a y and the first spine holds it.
    y_pad = plan.L(LATCH_CELL, "outp")[1]
    if abs(plan.L(LATCH_CELL, "outn")[1] - y_pad) > 1e-9:
        raise RouteError("the latch's south pads are not level")
    for net in ("outn", "outp"):
        x_l = plan.L(LATCH_CELL, net)[0]
        x_c, y = plan.rise(net, "xcmp", net, x_l, y_pad)
        x_l = plan.descend(net, LATCH_CELL, net, y)
        plan.spine(net, y, x_c, x_l)

    # -- 7. xi1's outputs down to xi2's inputs -----------------------------------------
    for net, src, dst in (("o1p", "voutp", "vinp"), ("o1n", "voutn", "vinn")):
        x_in, y_in = plan.L("xi2", dst)
        x_out, y = plan.rise(net, "xi1", src, x_in, ch0 + O1_TRACKS[net])
        x_in = plan.descend(net, "xi2", dst, y)
        plan.spine(net, y, x_in, x_out)

    # -- 8. the latch's outputs: dp/dn west to their trunks; bs to the decimator edge --
    for net in ("dp", "dn"):
        col = plan.column_of(net)
        x_l, y_t = plan.rise(net, LATCH_CELL, net, col, ch1 + NORTH_TRACKS[net])
        plan.spine(net, y_t, col, x_l)
        plan.tie(net, col, y_t)
    # DR-004 item 3: the decimator is reserved the south side, so the
    # bitstream and the clock leave through the south edge.  Both reach it
    # down the free strip east of the integrators (10 um between the cells'
    # east edge and the pin column; no cell draws met3/met4 there), never
    # over an integrator.
    x_bs, y_bs = plan.rise("bs", LATCH_CELL, "bs", south["bs"], ch1 + NORTH_TRACKS["bs"])
    plan.spine("bs", y_bs, x_bs, south["bs"])
    plan.tie("bs", south["bs"], y_bs)
    plan.trunk("bs", south["bs"], ys, y_bs)
    r.pad("bs", south["bs"], ys)
    pins["bs"] = {"edge": "south", "x_um": south["bs"], "y_um": ys}

    # -- 9. clk: its south pad, up the east strip, west along the channel's top ---------
    x_ck, y_ck = plan.rise("clk", "xclk", "clk", south["clk"], ch1 + NORTH_TRACKS["clk"])
    plan.spine("clk", y_ck, x_ck, south["clk"])
    plan.tie("clk", south["clk"], y_ck)
    plan.trunk("clk", south["clk"], ys, y_ck)
    r.pad("clk", south["clk"], ys)
    pins["clk"] = {"edge": "south", "x_um": south["clk"], "y_um": ys}

    # -- 10. the west-edge reference, bias and input pins -------------------------------
    for net in ("vrefp", "vrefn", "vcm", "ibias"):
        col = plan.column_of(net)
        y = r.track(net, xw, col, ch0 + WEST_TRACKS[net])
        r.pad(net, xw, y)
        pins[net] = {"edge": "west", "x_um": xw, "y_um": y}
        plan.spine(net, y, xw, col)
        plan.tie(net, col, y)
    for net in ("vinp", "vinn"):
        x_l, y_l = plan.land(net, "xi1", net, top=L_MET3)
        y = r.track(net, xw, x_l, y_l - PIN_LANDING_OFFSET_UM)
        r.pad(net, xw, y)
        pins[net] = {"edge": "west", "x_um": xw, "y_um": y}
        plan.spine(net, y, xw, x_l)
        plan.trunk(net, x_l, y, y_l)
        plan.tie(net, x_l, y)
        plan.tie(net, x_l, y_l)
    return r, plan, pins


def tie_ring(r: TopRouter, plan: Plan, taps: dict, pins: dict) -> None:
    """Tie the guard ring to vssa at three taps and carry the vssa column
    out to the north and south ones.

    The west tap carries the ``vssa`` port pad itself (the ring's mid-height);
    the north and south taps get unlabelled pads, and the vssa trunk column
    runs on through both integrators' margins to meet spines along the
    ring's north and south bars.
    """
    col = plan.column_of(VSS)
    for name in RING_TIES:
        x, y = taps[name]
        r.pad(VSS, x, y, mcon=True, label=(name == "TAP_W"))
        if name == "TAP_W":
            pins[VSS] = {"edge": "west", "x_um": x, "y_um": y, "ring_tie": name}
            y_t = r.track(VSS, x, col, y)
            if abs(y_t - y) > 1e-9:
                plan.trunk(VSS, x, y_t, y)
            plan.spine(VSS, y_t, x, col)
            plan.tie(VSS, col, y_t)
        else:
            plan.spine(VSS, y, min(x, col), max(x, col))
            plan.tie(VSS, col, y)
    plan.trunk(VSS, col, taps["TAP_S"][1], taps["TAP_N"][1])


# --- the guard ring ---------------------------------------------------------------
def guard_ring(klt_cmd: list[str], pdk_args: list[str], out_dir: Path, core: dict) -> dict:
    """One p+ tap ring (no well) around the core: its ``klt gen`` report and
    its four tap ports in the top cell's frame."""
    params, origin = ring_params([(core["x0"], core["y0"], core["x1"], core["y1"])], False,
                                 pad_um=RING_PAD_UM, width_um=RING_WIDTH_UM)
    report = gen_blocks(klt_cmd, pdk_args, out_dir,
                        [(GUARD_ID, "guard_ring", GUARD_ID.upper(), params)])[GUARD_ID]
    taps = {p["name"]: [snap(p["x_um"] + origin["x"]), snap(p["y_um"] + origin["y"])]
            for p in report["ports"]}
    bb = report["bbox_um"]
    return {"params": params, "origin": origin, "taps": taps, "report": report,
            "bbox_um": {"x0": bb["x0"] + origin["x"], "y0": bb["y0"] + origin["y"],
                        "x1": bb["x1"] + origin["x"], "y1": bb["y1"] + origin["y"]}}


def ring_checks(klt_cmd: list[str], out_dir: Path, ring_bbox: dict) -> dict:
    """``klt ring-check`` on the composed stream, scoped to the ring's own
    cell: the tap and the li1 loop must each be one closed annulus, and a
    window that clips the east bar out must come back ``broken`` -- the
    negative control the verb's documentation asks for (a ``continuous``
    verdict is only evidence on a layer set the control discriminates)."""
    gds = f"{TOP_CELL}.gds"
    ring_cell = f"{GUARD_ID}__{GUARD_ID.upper()}"
    base = [*klt_cmd, "ring-check", gds, "--top", TOP_CELL, "--cells", ring_cell, "--format", "json"]
    checks = {}
    for name, layers in RING_LAYER_SETS.items():
        r = run([*base, "--layers", json.dumps(layers)], cwd=out_dir, check=False)
        report = json.loads(r.stdout) if r.stdout.strip() else {"error": r.stderr[-800:]}
        if report.get("status") != "continuous":
            raise RuntimeError(f"klt ring-check ({name}, {layers}) came back "
                               f"{report.get('status')!r}: {json.dumps(report)[:1200]}")
        checks[name] = report
    x_mid = (ring_bbox["x0"] + ring_bbox["x1"]) / 2.0
    cut = [ring_bbox["x0"] - 1.0, ring_bbox["y0"] - 1.0, x_mid, ring_bbox["y1"] + 1.0]
    r = run([*base, "--layers", json.dumps(RING_LAYER_SETS["tap"]), "--region", json.dumps(cut)],
            cwd=out_dir, check=False)
    control = json.loads(r.stdout) if r.stdout.strip() else {"error": r.stderr[-800:]}
    if control.get("status") == "continuous":
        raise RuntimeError("the ring-check negative control (east bar clipped out) came back "
                           "continuous: the check does not discriminate on this layer set")
    return {"scope": {"top": TOP_CELL, "cells": [ring_cell]},
            "layer_sets": {k: v for k, v in RING_LAYER_SETS.items()},
            "checks": checks,
            "negative_control": {"purpose": "the same ring with its east bar clipped out of "
                                            "the window must not be continuous",
                                 "region_um": r3(cut), "status": control.get("status"),
                                 "violation_count": control.get("violation_count"),
                                 "violations": control.get("violations")},
            "pass": True}


def tie_probe(klt_cmd: list[str], out_dir: Path, taps: dict) -> dict:
    """Assert the ring is on the vssa net with klt's own connectivity model.

    A scratch compose places the finished stream as a cell, adds a label
    ``vssa`` on li1.pin at each tied tap, and asks ``ports_from_labels`` for
    that one name: it fails with "appears on more than one distinct net"
    unless every tap and the port pad are one conductor.  Nothing of it is
    written to the committed stream.
    """
    probe_dir = out_dir / "probes"
    probe_dir.mkdir(parents=True, exist_ok=True)
    points = [taps[name] for name in RING_TIES]
    draw = {"shapes": [{"layer": list(KEEPOUT_LAYER), "rect_um": [-50.0, -50.0, -49.0, -49.0]}],
            "labels": [{"layer": list(L_LI1_PIN), "text": VSS, "at_um": list(p)} for p in points]}
    (probe_dir / "tie.request.json").write_text(json.dumps(draw))
    r = run([*klt_cmd, "draw", "--params", "tie.request.json", "--cell-name", "TIE",
             "-o", "tie.gds", "--format", "json"], cwd=probe_dir)
    (probe_dir / "tie.json").write_text(r.stdout)
    req = {"schema": "klt.gen_compose.request/1", "pdk": {"variant": PDK_VARIANT},
           "blocks": [
               {"id": "m", "cell": {"gds_path": rel(out_dir / f"{TOP_CELL}.gds", probe_dir),
                                    "cell_name": TOP_CELL,
                                    "ports_from_labels": {
                                        "layers": [{"layer": L_LI1_PIN[0], "datatype": L_LI1_PIN[1]},
                                                   {"layer": L_MET1_PIN[0], "datatype": L_MET1_PIN[1]}],
                                        "names": [VSS]}}},
               {"id": "tie", "generator_report": "tie.json"}],
           "placement": {"strategy": "explicit", "order": ["m", "tie"],
                         "origins_um": {"m": {"x": 0.0, "y": 0.0}, "tie": {"x": 0.0, "y": 0.0}}},
           "connectivity": [],
           "options": {"cell_name": "tie_probe", "output": "tie_probe.gds"}}
    (probe_dir / "tie.compose.json").write_text(json.dumps(req, indent=1) + "\n")
    r = run([*klt_cmd, "gen-compose", "tie.compose.json", "--format", "json"],
            cwd=probe_dir, check=False)
    report = json.loads(r.stdout) if r.stdout.strip() else {}
    if r.returncode != 0 or report.get("error"):
        message = (report.get("error") or {}).get("message") or r.stderr[-600:]
        raise RuntimeError(f"the guard ring is not tied to {VSS}: {message}")
    derived = report["blocks"][0].get("derived_ports", [])
    if len(derived) != 1 or derived[0]["name"] != VSS:
        raise RuntimeError(f"the tie probe derived {derived}, expected the one port {VSS!r}")
    return {"method": "ports_from_labels over the finished stream with a scratch label "
                      f"'{VSS}' on li1.pin at each tied tap: klt refuses a name that "
                      "sits on more than one distinct net",
            "labels_at_um": points, "status": "tied"}


def draw_compose_drc(klt_cmd: list[str], pdk_args: list[str], out_dir: Path, compose_req: dict,
                    router: TopRouter, route_summary: dict, comparator: Cell,
                    say) -> dict:
    """The cells' ``draw_compose_and_drc`` with the verdict this top can hold.

    Every cell generator aborts unless ``klt drc`` is clean, because its
    stream is all its own.  This one places a stream it does not own: the
    vendored comparator was signed off clean by its sibling under klt 0.8.0,
    and it reports 0 alone under the pinned deck (klt 0.10.0) too (DR-018).
    So the deck is run over the whole assembly, then over the comparator
    alone, and the assembly is held to *no violation of its own*: every
    composed violation must be one of the comparator's (an empty set at this
    pin), at the same place and rule, once moved to where the comparator sits.
    Anything else -- a landing ladder, a trunk, the latch, the ring, two cells
    too close -- aborts the flow with the report on disk.
    """
    say("  klt draw (top-level wiring) + klt gen-compose (explicit placement)")
    draw_params = finalize_routing(router, {net: {} for net in NET_ORDER})
    (out_dir / "draw.request.json").write_text(json.dumps(draw_params, indent=1) + "\n")
    (out_dir / "compose.request.json").write_text(json.dumps(compose_req, indent=2) + "\n")
    (out_dir / "route.summary.json").write_text(json.dumps(route_summary, indent=2) + "\n")
    r = run([*klt_cmd, "draw", "--params", "draw.request.json", "--cell-name", "ROUTE",
             "-o", "route.gds", "--format", "json"], cwd=out_dir)
    (out_dir / "draw.json").write_text(r.stdout)
    run([*klt_cmd, "gen-compose", "compose.request.json", "--format", "json"], cwd=out_dir)
    gds = out_dir / f"{TOP_CELL}.gds"
    if not gds.exists():
        raise RuntimeError(f"gen-compose did not write {gds}")

    say("  klt drc (sky130 deck): the assembly, and the vendored comparator alone")
    drc = run_drc(klt_cmd, pdk_args, out_dir, gds, TOP_CELL, "drc.report.json")
    alone = run_drc(klt_cmd, pdk_args, out_dir, comparator.gds, comparator.cell_name,
                    "drc.comparator-alone.report.json")
    dx, dy = nm_of(comparator.origin["x"]), nm_of(comparator.origin["y"])
    vendored = Counter((v["rule"], v["bbox"]["left"] + dx, v["bbox"]["bottom"] + dy,
                        v["bbox"]["right"] + dx, v["bbox"]["top"] + dy)
                       for v in alone["violations"])
    composed = Counter((v["rule"], v["bbox"]["left"], v["bbox"]["bottom"],
                        v["bbox"]["right"], v["bbox"]["top"]) for v in drc["violations"])
    own = list((composed - vendored).elements())
    drc["own_violation_count"] = len(own)
    drc["own_violations"] = [dict(rule=v[0], bbox_um=r3(v[1:])) for v in own]
    drc["vendored_comparator"] = {
        "file": "layout/analog/comparator/comparator.gds",
        "violations_in_the_assembly": sum((composed & vendored).values()),
        "violations_alone_under_this_deck": alone["violation_count"],
        "rule_counts_alone": alone["rule_counts"],
        "note": "signed off clean by its sibling under klt 0.8.0 (layout/drc-report.json at the "
                "pin); alone under the pinned deck (klt 0.10.0) it reports 0 violations too "
                "(DR-018). Imported by pinned reference and never edited here (DR-003).",
    }
    drc["scope"] = ("klt drc over the whole assembly; every violation that is not one of the "
                    "vendored comparator's own (same rule, same place) fails this flow")
    (out_dir / "drc.report.json").write_text(json.dumps(drc, indent=2) + "\n")
    say(f"  drc: {drc['violation_count']} violations, {len(own)} of them this assembly's own "
        f"({alone['violation_count']} are the vendored comparator's under this deck)")
    if own:
        raise RuntimeError(f"klt drc: {len(own)} violations are this assembly's own: "
                           f"{json.dumps(drc['own_violations'][:12])}")
    return drc


def nm_of(um: float) -> int:
    return int(round(um * 1000.0))


def run_drc(klt_cmd, pdk_args, out_dir: Path, gds: Path, top: str, report_name: str) -> dict:
    r = run([*klt_cmd, "drc", str(gds), "--deck", "sky130", "--top", top, "--format", "json"]
            + pdk_args, cwd=out_dir, check=False)
    drc = json.loads(r.stdout) if r.stdout.strip() else {"error": r.stderr[-800:]}
    if "status" not in drc:
        raise RuntimeError(f"klt drc on {gds.name} wrote no verdict: {json.dumps(drc)[:600]}")
    (out_dir / report_name).write_text(json.dumps(drc, indent=2) + "\n")
    return drc


# --- evidence ----------------------------------------------------------------------
def label_report(extract: dict, design: dict, cells: dict) -> dict:
    """Compare where the extractor put every label with where the schematic
    and the cells' labels say it sits.

    The extracted report's ``nets[]`` carries, per net, every label's text
    and position (``label_positions_um``) -- the whole met1.pin set under
    the top cell, read back from the stream -- so a net is graded as the *set of
    label texts on it*, and the layout passes when the multiset of those
    sets equals the schematic's: a short between two nets shows up as a
    group carrying texts the schematic never puts together (an open, as one
    expected group missing and two singles in its place).  klt's own
    ``merged_net_labels`` / ``split_net_labels`` views are the same fact in
    two projections; they are recorded beside the comparison, not used by
    it, because ``--rename-declared-pins`` drops the renamed supply nets
    out of the first.
    """
    want = expected_labels(design, cells)
    want_groups: Counter = Counter(frozenset(texts) for texts in want.values())
    found_merged: list[dict] = []
    found_groups: Counter = Counter()
    for net in extract.get("nets", []):
        texts = sorted({p["text"] for p in net.get("label_positions_um") or []})
        found_groups[frozenset(texts)] += 1
        if len(texts) > 1:
            found_merged.append({"net": net.get("name"), "labels": texts})
    # The schematic side lists only labelled nets (expected_labels is built
    # from labels), so the labelled groups are compared as a multiset and the
    # unlabelled nets -- the anonymous `$N` nets -- as a count.
    want_labelled, found_labelled = dict(want_groups), {g: n for g, n in found_groups.items() if g}
    unlabelled = {"schematic": len(design["nets"]) - sum(want_labelled.values()),
                  "extracted": found_groups[frozenset()]}
    ok = want_labelled == found_labelled and unlabelled["schematic"] == unlabelled["extracted"]

    def merged(groups: dict) -> list[list[str]]:
        return sorted(sorted(g) for g in groups if len(g) > 1)

    def split(groups: dict) -> dict[str, int]:
        counts: Counter = Counter()
        for group, n in groups.items():
            for text in group:
                counts[text] += n
        return {t: n for t, n in sorted(counts.items()) if n > 1}

    return {"pass": ok,
            "method": "the multiset of {label texts on a net} over the extractor's nets[] must equal "
                      "the schematic's (each placed cell's labels mapped through its instance, "
                      "plus the top's port labels), and the count of nets carrying no label must "
                      "equal the schematic's",
            "expected_merged": [{"net": net, "labels": sorted(set(texts))}
                                for net, texts in want.items() if len(set(texts)) > 1],
            "expected_split": split(want_labelled),
            "found_merged": sorted(found_merged, key=lambda e: (e["net"] or "", e["labels"])),
            "found_split": split(found_labelled),
            "labelled_nets": {"schematic": sum(want_labelled.values()),
                              "extracted": sum(found_labelled.values())},
            "unlabelled_nets": unlabelled,
            "missing_groups": [sorted(g) for g in (want_groups - found_groups).elements()],
            "unexpected_groups": [sorted(g) for g in (found_groups - want_groups).elements()
                                  if g],
            "klt_views": {"merged_net_labels": extract.get("merged_net_labels", []),
                          "split_net_labels": extract.get("split_net_labels", [])}}


def top_route_cell(out_dir: Path) -> str:
    """The name of the top cell's own ROUTE instance in the composed stream.

    ``klt draw`` writes the wiring as a cell ``ROUTE`` and ``klt
    gen-compose`` instantiates it under the top as ``route__ROUTE`` --
    uniquified (``route__ROUTE$6``) when the placed cells bring their own
    ROUTE cells along, so the suffix is read back from the stream rather
    than assumed.  Its met1.pin labels are exactly the top's ports, which is
    what ``klt extract --pin-source-cells`` needs to promote them and
    nothing else.
    """
    layout = read_layout(out_dir / f"{TOP_CELL}.gds")
    routes = [name for name, _xf in layout.cells[TOP_CELL].instances if name.startswith("route__")]
    if len(routes) != 1 or routes[0] not in layout.cells:
        raise RuntimeError(f"the composed top cell instantiates {routes}, expected one ROUTE cell")
    return routes[0]


def landing_report(report: dict, probes: list, want: dict) -> dict:
    """Grade ``klt extract``'s point-to-net answer for every landing probe.

    ``probes`` are ``(name, layer, x, y, cell id, port, schematic net)`` and
    ``report`` the extractor's JSON: each ``probes[]`` entry names the net
    under its point, and that net's ``label_positions_um`` must be exactly
    the label texts ``want`` (``expected_labels``) puts on the port's
    schematic net.  A point on no net, on an anonymous conductor or on a
    neighbour carrying other labels all fail; nothing is inferred from the
    probe's own name or position.
    """
    texts_of = {net["name"]: {p["text"] for p in net.get("label_positions_um") or []}
                for net in report.get("nets", [])}
    found = {p["name"]: p for p in report.get("probes", [])}
    rows = []
    for name, layer, x, y, cid, port, net in probes:
        p = found.get(name)
        got = texts_of.get(p["net"], set()) if p and p.get("found") else None
        rows.append({"cell": cid, "port": port, "layer": layer, "at_um": [x, y], "net": net,
                     "extracted_net": p.get("net") if p else None,
                     "expected_labels": sorted(set(want[net])),
                     "found_labels": sorted(got) if got is not None else None,
                     "pass": got == set(want[net])})
    bad = [row for row in rows if not row["pass"]]
    return {"method": "klt extract --probe at each landing point (the extractor's connectivity, "
                      "which has the MiM device): the net under the point must carry exactly the "
                      "labels the schematic puts on the port's top-level net",
            "count": len(rows), "pass": not bad, "probes": rows}


def landing_probes(klt_cmd: list[str], pdk_args: list[str], out_dir: Path, design: dict,
                   cells: dict, ports: list[str], route_cell: str) -> dict:
    """``klt extract --probe`` at every top-level landing: which net each
    ladder really leaves (graded by :func:`landing_report`).

    ``ports_from_labels``' ``access`` search certifies a landing against
    compose-time connectivity, which has no MiM device and on the integrator
    puts a neighbouring net's strap on the port's net (the klt gap in
    ``layout/README.md``).  So the extractor -- whose connectivity has the
    device -- is asked, per landing, which net lies under the point, and the
    answer must carry exactly the label texts the schematic puts on that
    net.  A landing on the wrong conductor fails here even when the device
    count and the label groups happen to look right.
    """
    want = expected_labels(design, cells)
    probes = []
    for cid in BLOCK_IDS:
        for port, info in sorted(cells[cid].ports.items()):
            x, y = info["landing_um"]
            layer = "metal3" if info.get("base") == "met3" else "metal1"
            probes.append((f"{cid}_{port}", layer, x, y, cid, port, info["net"]))
    r = run([*klt_cmd, "extract", f"{TOP_CELL}.gds", "--deck", "sky130", "--top", TOP_CELL,
             "--pins", ",".join(ports), "--rename-declared-pins", "--pin-source-cells", route_cell,
             *[f"--probe=name={name},layer={layer},x={x},y={y}"
               for name, layer, x, y, _c, _p, _n in probes],
             "-o", "landing-probes.extract.spice", "--format", "json"] + pdk_args,
            cwd=out_dir, check=False)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"klt extract --probe failed (rc={r.returncode}): {r.stderr[-800:]}")
    return landing_report(json.loads(r.stdout), probes, want)


def extract_evidence(klt_cmd: list[str], pdk_args: list[str], out_dir: Path, design: dict,
                     cells: dict, tool: dict) -> dict:
    """``klt extract`` over the composed stream, graded against the schematic.

    The pin promotion is the declared set plus the positional filter the
    verb documents for a ``klt gen-compose``d assembly of pre-labelled
    macros (issue #1513): ``--pins`` names the ``.subckt modulator`` ports
    and ``--rename-declared-pins`` gives ``VDD|vdda`` its declared name,
    while ``--pin-source-cells`` keeps a pin only where a label *drawn in
    the top's own ROUTE cell* sits on the net.  The per-net match alone
    cannot do it here: the second integrator's ``vinp`` label sits on the
    first integrator's output, which is not the ``vinp`` port.  The
    ``--top-cell-pins`` depth filter cannot either -- it promotes only
    labels drawn in the top cell itself, and a compose puts the top's own
    labels in a sub-cell.
    """
    ports = sorted(design["ports"])
    route_cell = top_route_cell(out_dir)
    r = run([*klt_cmd, "extract", f"{TOP_CELL}.gds", "--deck", "sky130", "--top", TOP_CELL,
             "--pins", ",".join(ports), "--rename-declared-pins",
             "--pin-source-cells", route_cell,
             "-o", f"{TOP_CELL}.extract.spice", "--format", "json"] + pdk_args,
            cwd=out_dir, check=False)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"klt extract failed (rc={r.returncode}): {r.stderr[-800:]}")
    report = json.loads(r.stdout)
    netlist = (out_dir / f"{TOP_CELL}.extract.spice").read_text()
    raw, merged = parse_extract_devices(netlist)
    got = Counter({k.replace("sky130_fd_pr__", ""): v for k, v in merged.items()})
    want = Counter(design["combined"])
    counts_ok = got == want
    found_nets = extract_nets(netlist)
    nets_ok = len(found_nets) == len(design["nets"])
    pins = extract_pin_names(netlist)
    pins_ok = pins == ports
    floating = sorted(set(ports) - set(found_nets))
    labels = label_report(report or {}, design, cells)
    probes = landing_probes(klt_cmd, pdk_args, out_dir, design, cells, ports, route_cell)
    dead = (report or {}).get("dead_metal_summary") or {}
    # A layer the deck's connectivity graph leaves out is invisible to the
    # extraction, so anything unmodelled here would be a silent gap: the one
    # layer allowed is the lvtn marker, which is not a conductor.
    ignored = (report or {}).get("ignored_layers") or []
    unmodelled = [f"{l['layer']}/{l['datatype']}" for l in ignored
                  if (l["layer"], l["datatype"]) not in KNOWN_IGNORED_LAYERS]
    ok = (counts_ok and nets_ok and pins_ok and not floating and labels["pass"]
          and probes["pass"] and not unmodelled)
    evidence = {
        "tool": {**tool, "deck": "sky130", "top_cell": TOP_CELL, "pdk": PDK_VARIANT,
                 "pdk_sources": "open_pdks f6eeac7 (sim/pdk.json)"},
        "reference_netlists": {name: sha256_of(repo_path(name)) for name in NETLISTS},
        "cell_streams": {cid: {"file": f"layout/analog/{CELL_STREAMS[cid][0]}",
                               "sha256": CELL_STREAMS[cid][2]} for cid in CELL_STREAMS},
        "method": (
            f"klt extract --pins <the .subckt modulator ports> --rename-declared-pins "
            f"--pin-source-cells <the top's ROUTE cell> over layout/analog/{TOP_CELL}.gds, "
            "which the extractor flattens through every placed cell (xi1, xi2, xclk, "
            "xcmp and the generated latch cell). merged_counts combines devices sharing "
            "a model and all terminals, an LVS combine-parallel-devices pass, and is "
            "compared with the X lines per model of the flattened reference netlists "
            "-- the three files a deck includes -- after the same combine pass "
            "(netlist_combined_counts; netlist_folded_devices names every group it "
            "folds). raw_counts, one entry per drawn transistor (every finger and "
            "every split counts one), and netlist_drawn_counts, the schematic's lines "
            "with m and mult expanded, are recorded beside it and not compared: a "
            "cell's own finger and split choice (the OTA's, the comparator's) "
            "decides both. The net count is compared with the "
            "flattened schematic's distinct terminal nets, the pins must be exactly "
            "the .subckt modulator ports, every port must be a device-terminal net, "
            "and the labels the cells carry in through their instances must group "
            "exactly as the schematic says (label_groups)."),
        "comparison_basis": ("merged_counts vs netlist_combined_counts: the X lines of the "
                             "three netlists, flattened, combined on model and all "
                             "terminals exactly as the extracted devices are"),
        "netlist_counts": dict(design["lines"]),
        "netlist_counts_total": sum(design["lines"].values()),
        "netlist_combined_counts": dict(want),
        "netlist_folded_devices": design["folded"],
        "netlist_drawn_counts": design["drawn"],
        "merged_counts": dict(sorted(merged.items())),
        "raw_counts": dict(sorted(raw.items())),
        "check": {"pass": counts_ok, "expected": dict(sorted(want.items())),
                  "found": dict(sorted(got.items())),
                  "missing": {k: v for k, v in (want - got).items()},
                  "unexpected": {k: v for k, v in (got - want).items()}},
        "extracted_pins": pins,
        "pin_promotion": {
            "flags": ["--pins " + ",".join(ports), "--rename-declared-pins",
                      f"--pin-source-cells {route_cell}"],
            "extract_report_pin_count": (report or {}).get("pin_count"),
            "pin_renames": (report or {}).get("pin_renames"),
            "compared": "the written netlist's * pin header, read with extract_pin_names",
        },
        "net_count": {"schematic": len(design["nets"]), "extracted": len(found_nets),
                      "pass": nets_ok},
        "port_nets_with_no_device_terminal": floating,
        "label_groups": labels,
        "landing_probes": probes,
        "ignored_layers": ignored,
        "ignored_layers_note": {f"{l}/{d}": why for (l, d), why in KNOWN_IGNORED_LAYERS.items()},
        "unmodelled_layers": unmodelled,
        "dead_metal": dead,
        "latch": None,
        "pass": ok,
    }
    (out_dir / "extract-device-count.json").write_text(json.dumps(evidence, indent=2) + "\n")
    if not counts_ok:
        raise RuntimeError(f"extract device count check FAILED: {evidence['check']}")
    if not nets_ok:
        raise RuntimeError(f"extracted {len(found_nets)} distinct device-terminal nets, "
                           f"the flattened schematic has {len(design['nets'])}: a terminal is "
                           "dangling or two nets merged")
    if not pins_ok:
        raise RuntimeError(f"extracted pins {pins} != the .subckt ports {ports}")
    if floating:
        raise RuntimeError(f"port nets with no device terminal: {floating}")
    if not labels["pass"]:
        raise RuntimeError(f"label groups differ from the schematic: {json.dumps(labels)[:2500]}")
    if not probes["pass"]:
        bad = [(r["cell"], r["port"], r["net"], r["extracted_net"]) for r in probes["probes"]
               if not r["pass"]]
        raise RuntimeError(f"{len(bad)} landings sit on the wrong net (cell, port, schematic "
                           f"net, extracted net): {bad}")
    if unmodelled:
        raise RuntimeError(f"klt extract ignored layers with no recorded reason {unmodelled}: "
                           "geometry there is invisible to the extraction")
    return evidence


# --- the flow ----------------------------------------------------------------------
def flow(klt_cmd: list[str], pdk_root: Path, out_dir: Path, verbose: bool = True) -> dict:
    pdk_args = ["--pdk", PDK_VARIANT, "--pdk-root", str(pdk_root)]
    out_dir.mkdir(parents=True, exist_ok=True)

    def say(msg: str) -> None:
        if verbose:
            print(msg, flush=True)

    # -- 0. the pinned inputs ------------------------------------------------------
    for name, want in NETLISTS.items():
        pinned(repo_path(name), want, "reference netlist")
    streams = {cid: CELL_STREAMS[cid] for cid in ("xi1", "xclk", "xcmp")}
    for cid, (path, _cell, want) in streams.items():
        pinned(HERE / path, want, f"cell stream {cid}")
    design = read_design()
    say(f"[0/9] inputs pinned: {len(NETLISTS)} netlists, {len(streams)} cell streams; "
        f"{len(design['top_devices'])} top-level devices, {len(design['devices'])} devices "
        f"flattened, {len(design['nets'])} nets")

    # -- 1. the latch cell ------------------------------------------------------------
    say("[1/8] latch cell: a CMOS row (20 klt gen mos_array, 2 guard_ring, the shared router)")
    latch = latch_flow(klt_cmd, pdk_args, out_dir, design["top_devices"], say)
    latch_gds = (out_dir / LATCH_CELL / f"{LATCH_CELL}.gds").resolve()

    # -- 2. landing points: klt's access search over every cell -----------------------
    say("[2/8] ports_from_labels + access landing search on every cell")
    frames: dict[str, dict] = {}
    for cid in ("xi1", "xclk", "xcmp"):
        path, cell_name, _sha = CELL_STREAMS[cid]
        gds = HERE / path
        layout = read_layout(gds)
        runs = {port for c, port in RUN_LANDINGS if c == cid}
        names = [label_name(cid, p) for p in sorted(design["wiring"][cid]) if p not in runs]
        probe = certify_landings(klt_cmd, out_dir, cid, gds, cell_name, names)
        for port in sorted(runs):
            text = label_name(cid, port)
            label_xy = next((t[3], t[4]) for t in gds_labels(layout, cell_name)
                            if (t[0], t[1]) == L_MET1_PIN and t[2] == text)
            probe["ports"][text] = run_landing(klt_cmd, out_dir, cid, gds, layout, cell_name,
                                               text, label_xy)
        frames[cid] = frame_of(layout, cell_name, probe)
    frames["xi2"] = frames["xi1"]
    names = sorted(LATCH_PORTS)
    probe = certify_landings(klt_cmd, out_dir, LATCH_CELL, latch_gds, LATCH_CELL, names)
    frames[LATCH_CELL] = frame_of(read_layout(latch_gds), LATCH_CELL, probe)
    re_probed = sum(1 for cid in (*("xi1", "xclk", "xcmp"), LATCH_CELL)
                    for p in frames[cid]["ports"].values() if "re_probed_clear_of" in p)
    say(f"  {sum(len(frames[c]['ports']) for c in ('xi1', 'xclk', 'xcmp', LATCH_CELL))} "
        f"landings certified, {re_probed} re-probed clear of a neighbour")

    # -- 3. floorplan --------------------------------------------------------------------
    say("[3/8] floorplan")
    xi_top = frames["xi2"]["bbox_frame"]["y1"]
    ch_y1 = XI2_Y + xi_top + CHANNEL_UM
    origins = {
        "xi2": (XI_X, XI2_Y),
        "xi1": (XI_X, ch_y1 + frames["xi1"]["bbox_frame"]["y1"]),
        "xclk": (XI_X + XCLK, ch_y1 - CELL_MARGIN_UM - frames["xclk"]["bbox_frame"]["y1"]),
        "xcmp": (XI_X + XCMP, XI2_Y + xi_top + CELL_MARGIN_UM - frames["xcmp"]["bbox_frame"]["y0"]),
        LATCH_CELL: (XI_X + XLATCH,
                     ch_y1 - CELL_MARGIN_UM - frames[LATCH_CELL]["bbox_frame"]["y1"]),
    }
    sources = {**{cid: CELL_STREAMS[cid] for cid in CELL_STREAMS},
               LATCH_CELL: (rel(latch_gds, HERE), LATCH_CELL, None)}
    cells: dict[str, Cell] = {}
    for cid in BLOCK_IDS:
        path, cell_name, _sha = sources[cid]
        cell = Cell(cid, (HERE / path).resolve(), cell_name, ORIENTATIONS[cid], origins[cid],
                    design["wiring"][cid])
        cell.place(frames[cid])
        cells[cid] = cell
    fp = floorplan(cells)
    fp["ch_y0"], fp["ch_y1"] = cells["xi2"].bbox["y1"], cells["xi1"].bbox["y0"]
    for a, b in (("xclk", "xcmp"), ("xclk", LATCH_CELL), ("xcmp", LATCH_CELL)):
        ba, bb = cells[a].bbox, cells[b].bbox
        if ba["x0"] < bb["x1"] and bb["x0"] < ba["x1"] and ba["y0"] < bb["y1"] and bb["y0"] < ba["y1"]:
            raise RouteError(f"cells {a} and {b} overlap")
    say(f"  xi2 at {origins['xi2']}, xi1 (mirror_y) at {origins['xi1']}, channel "
        f"{fp['ch_y0']}..{fp['ch_y1']}; clkgen at {origins['xclk']}, comparator at "
        f"{origins['xcmp']}, latch at {origins[LATCH_CELL]}")

    # -- 4. the guard ring, then every net ---------------------------------------------
    say("[4/8] guard ring + top-level wiring (met3 horizontal, met4 vertical)")
    ring = guard_ring(klt_cmd, pdk_args, out_dir, fp["core"])
    router, plan, pins = route_all(cells, fp)
    tie_ring(router, plan, ring["taps"], pins)
    if set(pins) != set(design["ports"]):
        raise RouteError(f"pins {sorted(pins)} are not the ports {sorted(design['ports'])}")
    say(f"  {len(router.shapes)} top-level shapes, {len(router.via3_cuts)} via3 cuts, "
        f"{len(router.labels)} port labels")

    # -- 5. compose + DRC --------------------------------------------------------------
    say("[5/8] klt draw (top-level wiring) + klt gen-compose (explicit placement) + klt drc")
    compose_blocks = []
    for cid in BLOCK_IDS:
        cell = cells[cid]
        entry = {"id": cid, "cell": {"gds_path": rel(cell.gds, out_dir), "cell_name": cell.cell_name}}
        if cell.orientation != "none":
            entry["orientation"] = cell.orientation
        compose_blocks.append(entry)
    compose_blocks.append({"id": GUARD_ID, "generator_report": f"{GUARD_ID}.json"})
    compose_req = compose_request(
        TOP_CELL, compose_blocks, [*BLOCK_IDS, GUARD_ID],
        {**{cid: dict(cells[cid].origin) for cid in BLOCK_IDS}, GUARD_ID: dict(ring["origin"])})
    route_summary = build_summary(design, cells, fp, ring, plan, pins, latch, sources)
    drc = draw_compose_drc(klt_cmd, pdk_args, out_dir, compose_req, router, route_summary,
                           cells["xcmp"], say)
    check_placed(out_dir, cells, design["ports"])

    # -- 6. ring-check + tie probe -----------------------------------------------------
    say("[6/8] klt ring-check (+ negative control) and the tie probe")
    ring_report = ring_checks(klt_cmd, out_dir, ring["bbox_um"])
    ring_report["tie"] = tie_probe(klt_cmd, out_dir, ring["taps"])
    ring_report["guard_ring"] = {
        "generator": "klt gen guard_ring (add_well false: p+ tap in the p-substrate)",
        "params": ring["params"], "origin_um": ring["origin"], "bbox_um": ring["bbox_um"],
        "inner_um": r3([fp["core"]["x0"] - RING_PAD_UM, fp["core"]["y0"] - RING_PAD_UM,
                        fp["core"]["x1"] + RING_PAD_UM, fp["core"]["y1"] + RING_PAD_UM]),
        "taps_um": ring["taps"], "tied_to": VSS, "ties": list(RING_TIES),
        "not_tied": ["TAP_E"],
        "tie_note": "the east tap is not tied: its spine west to the vssa column would have "
                    "to cross the comparator and the latch; three ties is what this first "
                    "assembly draws"}
    (out_dir / "ring-check.report.json").write_text(json.dumps(ring_report, indent=2) + "\n")

    # -- 7. extract: device count, nets, pins, label groups ----------------------------
    say("[7/8] klt extract (device count, net count, pins, label groups)")
    evidence = extract_evidence(klt_cmd, pdk_args, out_dir, design, cells, klt_pin(klt_cmd))
    evidence["latch"] = {k: latch[k] for k in ("device_counts", "net_count", "pins")}
    evidence["latch"]["drc"] = {"status": latch["drc"].get("status"),
                                "violation_count": latch["drc"].get("violation_count")}
    evidence["ring_check"] = {"pass": ring_report["pass"], "tie": ring_report["tie"]["status"]}
    (out_dir / "extract-device-count.json").write_text(json.dumps(evidence, indent=2) + "\n")
    say(f"  extract: devices {evidence['check']['found']} {'PASS' if evidence['check']['pass'] else 'FAIL'}, "
        f"nets {evidence['net_count']['extracted']}/{evidence['net_count']['schematic']}, "
        f"pins {len(evidence['extracted_pins'])}, label groups "
        f"{'PASS' if evidence['label_groups']['pass'] else 'FAIL'}")
    (out_dir / "route.summary.json").write_text(json.dumps(route_summary, indent=2) + "\n")
    return {"drc": drc, "extract": evidence, "route": route_summary, "ring": ring_report}


def build_summary(design: dict, cells: dict, fp: dict, ring: dict, plan: Plan, pins: dict,
                  latch: dict, sources: dict) -> dict:
    """The committed route summary: the floorplan with coordinates, every
    cell's landings, every net's wire, the pins and the ring."""
    r = plan.r
    nets = {}
    for net in NET_ORDER:
        info = plan.nets[net]
        rects = [x for (n, layer), xs in r.by_net.items()
                 if n == net and layer in OBSTACLE_LAYERS for x in xs]
        over = {}
        for cid in BLOCK_IDS:
            bb = cells[cid].bbox
            length = 0.0
            for x in rects:
                x0, y0, x1, y1 = (v / 1000.0 for v in (x.x0, x.y0, x.x1, x.y1))
                ox = max(0.0, min(x1, bb["x1"]) - max(x0, bb["x0"]))
                oy = max(0.0, min(y1, bb["y1"]) - max(y0, bb["y0"]))
                if ox > 0.0 and oy > 0.0:
                    # a trunk is the longer side, so is a spine: count the
                    # run's own direction across the overlap
                    length += oy if (x1 - x0) < (y1 - y0) else ox
            if length > 0.0:
                over[cid] = round(length, 3)
        nets[net] = {
            "landings": info["landings"], "ties_um": info["ties"], "spines": info["spines"],
            "trunks": info["trunks"],
            "wire_length_um": round(sum(max(x.x1 - x.x0, x.y1 - x.y0) / 1000.0 for x in rects), 3),
            "met3_met4_over_cell_um": over,
        }
    return {
        "floorplan_um": {
            "xi_frame_origin_x": XI_X, "xi2_origin_y": XI2_Y, "channel_height": CHANNEL_UM,
            "channel_y_um": [fp["ch_y0"], fp["ch_y1"]],
            "cell_margin": CELL_MARGIN_UM, "pin_margin": PIN_MARGIN_UM,
            "decimator_side": "south",
            "pin_columns_um": {"west": fp["x_west"], "east": fp["x_east"]},
            "pin_rows_um": {"south": fp["y_south"]},
            "core_um": fp["core"],
        },
        "cells": {cid: {
            "gds": f"layout/analog/{sources[cid][0]}" if cid != LATCH_CELL
            else "generated by this flow (latch cell, not committed as its own stream)",
            "cell": cells[cid].cell_name, "orientation": cells[cid].orientation,
            "origin_um": cells[cid].origin, "bbox_um": cells[cid].bbox,
            "source_digest": cells[cid].source_digest,
            "ports": {p: {"net": v["net"], "label_um": v["label_um"], "landing_um": v["landing_um"],
                          "pad_sides_um": v["pad_sides_um"], "via_count": v["via_count"],
                          "candidates_evaluated": v["candidates_evaluated"],
                          **({"re_probed_clear_of": v["re_probed_clear_of"]}
                             if "re_probed_clear_of" in v else {})}
                      for p, v in sorted(cells[cid].ports.items())},
            "labels_carried_in": len(cells[cid].labels),
            "obstacles": {f"{l}/{d}": len(rects) for (l, d), rects in sorted(cells[cid].obstacles.items())},
        } for cid in BLOCK_IDS},
        "latch": latch["route"],
        "guard_ring": {"origin_um": ring["origin"], "bbox_um": ring["bbox_um"], "taps_um": ring["taps"]},
        "pins": {p: pins[p] for p in sorted(pins)},
        "wire": {"width_um": TOP_W_UM, "layers": {"horizontal": "met3 (70/20)", "vertical": "met4 (71/20)"},
                 "landing_ladder": "via1/via2/via3 at the klt-certified point; met1 0.34, met2 0.38, "
                                   "met3/met4 0.49 um pads",
                 "via3_cuts": len(r.via3_cuts)},
        "nets": nets,
    }


def check_placed(out_dir: Path, cells: dict, ports: list[str]) -> None:
    """Read the composed stream back and assert every cell sits where the
    floorplan put it (the orientation maths against what klt actually
    wrote), and that the top cell carries exactly the ten port labels."""
    layout = read_layout(out_dir / f"{TOP_CELL}.gds")
    placed = {name: xf for name, xf in layout.cells[TOP_CELL].instances}
    for cid in BLOCK_IDS:
        cell = cells[cid]
        name = f"{cid}__{cell.cell_name}"
        if name not in placed:
            raise RuntimeError(f"{name} is not instantiated in the composed top cell")
        want = Transform.gds(cell.origin["x"], cell.origin["y"],
                             reflect=(cell.orientation == "mirror_y"))
        got = placed[name]          # in database units: scale to micrometres
        got = Transform(got.a, got.b, got.c, got.d, got.tx * layout.dbu_um, got.ty * layout.dbu_um)
        if any(abs(a - b) > 1e-6 for a, b in zip((got.a, got.b, got.c, got.d, got.tx, got.ty),
                                                 (want.a, want.b, want.c, want.d, want.tx, want.ty))):
            raise RuntimeError(f"{name} placed with {got}, the floorplan says {want}")
    if f"{GUARD_ID}__{GUARD_ID.upper()}" not in placed:
        raise RuntimeError("the guard ring is not instantiated in the composed top cell")
    # the top's own labels are those of its ROUTE sub-cell, the block this
    # flow draws (everything else rides in through a placed cell)
    own = []
    for name, xf in placed.items():
        if name.startswith("route__"):
            own += [t[2] for t in gds_labels(layout, name, Transform(xf.a, xf.b, xf.c, xf.d, xf.tx, xf.ty))
                    if (t[0], t[1]) == L_MET1_PIN]
    own = sorted(own)
    if own != sorted(ports):
        raise RuntimeError(f"the top's own pin labels {own} are not the ports {sorted(ports)}")


#: Where the flow writes the stream while it runs, and where it is committed:
#: klt records the first as the file it read, and the emitted reports should
#: name the second (the same bytes: ``emit`` copies the stream unchanged).
SCRATCH_STREAM = f"layout/analog/_gen/{TOP_CELL}.gds"
COMMITTED_STREAM = f"layout/analog/{TOP_CELL}.gds"


def name_committed_stream(name: str) -> None:
    """Rewrite the scratch path an emitted klt report names the stream by
    to the committed path.  Nothing else in the report changes."""
    path = HERE / name
    text = path.read_text()
    if SCRATCH_STREAM in text:
        path.write_text(text.replace(SCRATCH_STREAM, COMMITTED_STREAM))


def main() -> int:
    rc = run_cli("gen_modulator.py", HERE, TOP_CELL, flow)
    if rc == 0 and "--check" not in sys.argv:
        # run_cli's emit() copies the stream, the DRC report, the device count
        # and the route summary; the ring evidence is this flow's own addition.
        shutil.copyfile(HERE / "_gen" / "ring-check.report.json", HERE / "ring-check.report.json")
        for name in ("drc.report.json", "ring-check.report.json"):
            name_committed_stream(name)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
