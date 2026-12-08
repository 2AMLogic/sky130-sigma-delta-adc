#!/usr/bin/env python3
"""layout/analog/clkgen/gen_clkgen.py -- generate the clock generator's GDS
(issue #121).

The single reviewable source for ``layout/analog/clkgen/clkgen.gds``: every
polygon in that stream is either emitted by ``klt gen`` (one ``mos_array`` per
netlist device line, two ``guard_ring`` body ties) or by this script's own
floorplan and the shared router through ``klt draw``.  Nothing is hand-drawn
and nothing is edited in a GUI.

    python3 layout/analog/clkgen/gen_clkgen.py            # regenerate + verify + emit
    python3 layout/analog/clkgen/gen_clkgen.py --check    # regenerate into a temp
                                                          # dir and byte-compare

Reference netlist: ``design/clkgen/clkgen.spice`` -- 42 device lines (21
``nfet_01v8``, 21 ``pfet_01v8``; the four phase-output inverters carry
``m=2/3/4``, so 56 unit devices are drawn), ports
``vdda vssa clk phi1 phi1b phi1e phi2``.  Sizing rationale:
``design/clkgen/SIZING.md``.  PDK pin: ``sim/pdk.json`` (sky130A, open_pdks
``f6eeac7``), resolved from ``~/.ciel`` unless ``--pdk-root`` says otherwise.

Unlike the sibling cells nothing about the schematic is transcribed here:
``clkgen_netlist`` re-reads the netlist on every run and recognises its 18
static CMOS gates (15 inverters, 3 NOR2) structurally from the channel graph,
so a schematic change moves the layout or fails loudly -- never drifts.

Method (the same split as ``gen_ota_fd.py`` / ``gen_integrator.py``, which
import the same ``layout_common``):

* **Devices** are 100% ``klt gen`` geometry: one ``mos_array`` per netlist
  device line.  A device with ``m=N`` is one block with ``fingers=N`` -- the
  integrator's drawing of its own ``mult=4`` clock inverters: N parallel
  devices of the netlist's own ``W``, which ``klt extract`` reports as N
  transistors between the same two S/D nets.
* **Body ties** are two ``guard_ring`` blocks: an ``add_well=false`` ring
  (p+ tap in the p-substrate) around the nFET row tied to ``vssa``, and an
  ``add_well=true`` ring (n+ tap in an n-well) around the pFET row tied to
  ``vdda``.  The second ring's n-well is a solid box over its whole extent,
  so it merges with each pFET block's own well.
* **Floorplan**: one nFET row and one pFET row, gates left to right in
  ``GATE_ORDER``.  Every pFET block is placed ``mirror_y`` so its gate pad
  faces the channel between the rows, the way a CMOS cell is drawn.  Three
  routing channels: ``vssa`` below the nFET row, the signals between the
  rows, ``vdda`` above the pFET row.
* **Every wire** comes from the shared router (``layout_common.Router``):
  ``met1`` horizontal, ``met2`` vertical, one global x column per trunk on a
  0.5 um grid.  Each terminal's trunk climbs from its pad into its channel
  and one met1 spine per net runs along the channel.  ``klt gen-compose``
  merges the ``klt draw`` shape document as a placement-only block
  (``placement.strategy: "explicit"``, no ``routing`` block) -- a placer,
  never a router.
* **Pins**: the four phase outputs leave on 1.0 um pads on the **north**
  edge, each on its own inverter's pFET-drain trunk; ``clk`` enters on the
  **south** edge on the ``clkb`` inverter's nFET-gate trunk; ``vdda`` /
  ``vssa`` are **west**-edge pads at the west end of their spines.

Determinism: no randomness, every iteration order is sorted or table-driven,
so a re-run at the same klt build reproduces the stream byte for byte --
which is what ``--check`` asserts.
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

# layout_common is the shared plumbing module one directory up (issue #176)
# and clkgen_netlist the netlist reader beside this script; the two path
# inserts are what let `python3 layout/analog/clkgen/gen_clkgen.py` run from
# any working directory, including under `python3 -I`.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from clkgen_netlist import (VDD, VSS, Device, Gate, NetlistError,  # noqa: E402
                            build_gates, check_identifiers, device_counts,
                            net_names, parse_netlist, parse_ports)
from layout_common import (L_MET1_PIN, PDK_VARIANT, Anchor, Rect,  # noqa: E402
                           RouteError, Router as RouterBase, WIRE_UM,
                           collect_anchors as collect_cell_anchors,
                           compose_request, draw_compose_and_drc, extract_nets,
                           finalize_routing, gen_blocks, group_anchors_by_net,
                           klt_pin, parse_extract_devices, ring_params, run,
                           run_cli, snap)

# --- PDK pin (mirrors sim/pdk.json) -------------------------------------------
TOP_CELL = "clkgen"

#: The reference netlist, relative to this file.
NETLIST_REL = "../../../design/clkgen/clkgen.spice"

# --- orientation --------------------------------------------------------------
#: `klt gen-compose`'s own `blocks[].orientation` point transforms for the two
#: orientations this cell uses, mirrored here so the floorplan can reason about
#: a placed block's bbox and ports without a round trip.  Kept identical to
#: gen_compose's `_apply_orientation_um` / `_ORIENTATION_DIRECTION_MAP`;
#: `check_orientation_agrees()` asserts it.
_DIR_MAP = {
    "none": {0: 0, 90: 90, 180: 180, 270: 270},
    "mirror_y": {0: 0, 90: 270, 180: 180, 270: 90},
}
NONE = "none"
#: pFET blocks are flipped top-to-bottom so the gate pad (drawn north of the
#: diffusion by `mos_array`) faces the channel below the row.
PFET_ORIENTATION = "mirror_y"


def orient_xy(x: float, y: float, orientation: str) -> tuple[float, float]:
    if orientation == PFET_ORIENTATION:
        return x, -y
    return x, y


def orient_bbox(bb: dict, orientation: str) -> dict:
    x0, y0 = orient_xy(bb["x0"], bb["y0"], orientation)
    x1, y1 = orient_xy(bb["x1"], bb["y1"], orientation)
    return {"x0": min(x0, x1), "y0": min(y0, y1),
            "x1": max(x0, x1), "y1": max(y0, y1)}


# --- floorplan knobs ----------------------------------------------------------
#: Left-to-right order of the 18 gates, by the net each one drives, following
#: the signal path: clk -> clkb -> core1 -> (e1 -> phi1e, d1 chain -> n1 ->
#: phi1 -> (phi1b, p1d chain) -> core2 -> c2a -> phi2 -> p2d chain -> core1).
#: Only `clk`, `core1` and `p2d` span a long distance, and each is one spine.
GATE_ORDER = [
    "clkb",
    "core1",
    "e1",
    "phi1e",
    "d1_0",
    "d1_1",
    "d1_2",
    "d1_3",
    "n1",
    "phi1",
    "phi1b",
    "p1d_a",
    "p1d",
    "core2",
    "c2a",
    "phi2",
    "p2d_a",
    "p2d",
]

#: Net routing order: the three NOR2 series nodes (two pads in one gate) and
#: the short gate-to-gate hops first, then the four longer spans, the two
#: supplies last (most anchors, most freedom to detour).
NET_ORDER = (
    "Ncore1_m", "Nphi1_m", "Ncore2_m",
    "clkb", "e1", "d1_0", "d1_1", "d1_2", "d1_3", "n1",
    "phi1b", "p1d_a", "p1d", "c2a", "p2d_a",
    "phi1e", "phi1", "phi2",
    "core2", "core1", "p2d", "clk",
    "vssa", "vdda",
)

#: The `.subckt` ports that leave on the north edge, and the one that enters
#: on the south edge (the pin-edge contract #29 assembles against).
PHASE_OUTPUTS = ("phi1e", "phi1", "phi1b", "phi2")
CLK_NET = "clk"
#: The gate whose nFET gate trunk carries `clk` to the south edge: the first
#: inverter `clk` drives.
CLK_PAD_GATE = "clkb"

PIN_PAD_UM = 1.0          # met1 pin pad side
COL_UM = 0.5              # the router's met2 column pitch (TRUNK_PITCH_UM)
LEFT_UM = 2.5             # x where the first gate's west edge is sought
BLOCK_GAP_UM = 1.0        # between the two blocks of a NOR2's nFET pair / pFET stack
GATE_GAP_UM = 2.0         # between consecutive gates
#: The pFET row is set this far east of the nFET row.  A block's three ports
#: take the three columns under them (below), so the widest nFET block (the
#: m=4 output inverter, drain 2.9 um east of its source) owns columns
#: k .. k+3.0 and the pFET row starts at k+3.5: the two rows never compete
#: for a column, and every terminal of every block gets the column nearest
#: its own pad regardless of the net routing order.
PFET_SHIFT_UM = 3.5
CH_BOTTOM_UM = 3.0        # vssa channel, below the nFET row
CH_MIDDLE_UM = 14.0       # signal channel, between the rows (ring pads and bars included)
CH_TOP_UM = 3.0           # vdda channel, above the pFET row

#: (block id, add_well, net) for the two body-tie rings.
RING_BLOCKS = (("ptapring", False, VSS), ("ntapring", True, VDD))


def ink(x: float) -> float:
    """The first ``0.25 + 0.5k`` at or east of ``x`` (the column grid's
    quarter-points)."""
    return snap(0.25 + COL_UM * math.ceil((x - 0.25) / COL_UM - 1e-9))


# --- the schematic, as blocks -------------------------------------------------
def block_id_of(device: Device) -> str:
    """The netlist instance name lower-cased without its leading `X` (the
    integrator's convention)."""
    return device.name[1:].lower()


def mos_params(device: Device) -> dict:
    """`klt gen mos_array` params for one netlist device line.

    `fingers=m`: SPICE reads `m=N` as N devices in parallel, and a parallel
    topology N-finger `mos_array` is exactly that -- N transistors of the
    netlist's own `W` between one source rail and one drain rail, on one
    gate comb.  `dummy` is 0 as in both sibling cells: klt's dummies do not
    extract, but they widen every row and nothing here needs them.
    """
    return {"w_um": device.w_um, "l_um": device.l_um, "fingers": device.m,
            "rows": 1, "cols": 1, "dummy": 0, "flavor": device.model,
            "gate_contact": True}


def series_node(gate: Gate) -> str:
    """The internal net between a NOR2's two series pFETs."""
    return gate.pull_up[0].other(VDD)


def device_nets(gate: Gate, index: int, flavour: str) -> dict[str, str]:
    """``{U0_S, U0_D, U0_G}: net`` for one device of one gate.

    A MOSFET's source and drain are interchangeable, so each is bound to the
    terminal that keeps the rails on the array's west (`U0_S`) side and the
    driven or series node on its east (`U0_D`) side: an nFET pull-down is
    `vssa | gate | out`, an inverter's pFET `vdda | gate | out`, and a NOR2's
    stack reads `vdda | rail-side gate | mid | output-side gate | out` from
    west to east -- the series node joins the two blocks' facing pads.
    """
    if flavour == "nfet":
        device = gate.pull_down[index]
        return {"U0_S": VSS, "U0_D": gate.out, "U0_G": device.gate}
    device = gate.pull_up[index]
    if len(gate.pull_up) == 1:
        return {"U0_S": VDD, "U0_D": gate.out, "U0_G": device.gate}
    if index == 0:
        return {"U0_S": VDD, "U0_D": series_node(gate), "U0_G": device.gate}
    return {"U0_S": series_node(gate), "U0_D": gate.out, "U0_G": device.gate}


class Block:
    """One placed ``blocks[]`` entry: a ``klt gen`` report, an orientation,
    an origin, and ``{port name: net}`` for the ports that are wired."""

    __slots__ = ("block_id", "orientation", "nets", "origin", "report",
                 "device", "gate_out")

    def __init__(self, block_id: str, orientation: str, nets: dict[str, str],
                 device: Device | None = None, gate_out: str | None = None) -> None:
        self.block_id = block_id
        self.orientation = orientation
        self.nets = nets
        self.device = device
        self.gate_out = gate_out
        self.origin = {"x": 0.0, "y": 0.0}
        self.report: dict = {}

    @property
    def is_ring(self) -> bool:
        return self.device is None

    def oriented_bbox(self) -> dict:
        return orient_bbox(self.report["bbox_um"], self.orientation)

    @property
    def bbox(self) -> dict:
        """Placed bbox: oriented, then translated by the origin."""
        bb = self.oriented_bbox()
        return {"x0": bb["x0"] + self.origin["x"], "y0": bb["y0"] + self.origin["y"],
                "x1": bb["x1"] + self.origin["x"], "y1": bb["y1"] + self.origin["y"]}

    def ports(self) -> list[dict]:
        """Placed ports: oriented x/y/direction, then translated."""
        out = []
        for p in self.report["ports"]:
            x, y = orient_xy(p["x_um"], p["y_um"], self.orientation)
            out.append({
                "name": p["name"],
                "layer": (p["layer"]["layer"], p["layer"]["datatype"]),
                "x_um": x + self.origin["x"], "y_um": y + self.origin["y"],
                "width_um": p["width_um"],
                "direction_deg": _DIR_MAP[self.orientation][p["direction_deg"]],
            })
        return out

    def port_xy(self, name: str) -> tuple[float, float]:
        """A port's placed (x, y)."""
        for p in self.ports():
            if p["name"] == name:
                return p["x_um"], p["y_um"]
        raise RouteError(f"{self.block_id}: no port {name!r}")


def layout_blocks(gates: dict[str, Gate]) -> dict[str, Block]:
    """One Block per netlist device line, keyed by block id.

    Iteration is GATE_ORDER, then each gate's pull-down and pull-up in the
    netlist reader's order (a NOR2's stack from the rail outward), which is
    the west-to-east order the floorplan lays them out in.
    """
    blocks: dict[str, Block] = {}
    for out in GATE_ORDER:
        gate = gates[out]
        for flavour, devices in (("nfet", gate.pull_down), ("pfet", gate.pull_up)):
            for index, device in enumerate(devices):
                b = Block(block_id_of(device),
                          PFET_ORIENTATION if flavour == "pfet" else NONE,
                          device_nets(gate, index, flavour), device, out)
                if b.block_id in blocks:
                    raise NetlistError(f"device {device.name}: duplicate block id {b.block_id}")
                blocks[b.block_id] = b
    return blocks


# --- floorplan ----------------------------------------------------------------
def place(blocks: dict[str, Block]) -> dict[str, dict]:
    """Set every device block's origin; return the floorplan's extents.

    Each block is set down so its ``U0_S`` port lands on the column grid's
    quarter-points (``0.25 + 0.5k``, :func:`ink`).  The three ports of a
    single-finger ``mos_array`` sit 0.335 um and 0.67 um east of its
    ``U0_S`` and the two end ports of a multi-finger one at 0.335 um and
    1.0 um (f=2) / 1.7 um (f=3) / 3.04 um (f=4), so each rounds onto its own
    trunk column and the shared router's nearest-column rule lands every
    terminal on the column under its own pad.

    Vertically the nFET row is aligned on its top and the pFET row (flipped)
    on its bottom, so every gate pad sits against the signal channel, with
    the vssa channel below the nFET row and the vdda channel above the pFET
    row.  The pFET row starts ``PFET_SHIFT_UM`` east of the nFET row so the
    two rows own disjoint trunk columns.  Returned extents, in um:
    ``nfet_row`` (incl. the vssa channel), ``pfet_row`` (incl. the vdda
    channel), and the three channel bands.
    """
    rows = {out: {"nfet": [], "pfet": []} for out in GATE_ORDER}
    for block_id in sorted(blocks):
        b = blocks[block_id]
        rows[b.gate_out][b.device.model].append(b)

    x = LEFT_UM
    for out in GATE_ORDER:
        east = []
        for flavour in ("nfet", "pfet"):
            cursor = x + (PFET_SHIFT_UM if flavour == "pfet" else 0.0)
            for b in rows[out][flavour]:
                s_x = b.port_xy("U0_S")[0] - b.origin["x"]
                reach = s_x - b.oriented_bbox()["x0"]
                b.origin["x"] = snap(ink(cursor + reach) - s_x)
                cursor = b.bbox["x1"] + BLOCK_GAP_UM
            east.append(cursor - BLOCK_GAP_UM)
        x = max(east) + GATE_GAP_UM

    nfets = [b for b in blocks.values() if b.device.model == "nfet"]
    pfets = [b for b in blocks.values() if b.device.model == "pfet"]
    y_nfet_top = snap(CH_BOTTOM_UM + max(b.oriented_bbox()["y1"] - b.oriented_bbox()["y0"]
                                         for b in nfets))
    for b in nfets:
        b.origin["y"] = snap(y_nfet_top - b.oriented_bbox()["y1"])
    y_pfet_bot = snap(y_nfet_top + CH_MIDDLE_UM)
    for b in pfets:
        b.origin["y"] = snap(y_pfet_bot - b.oriented_bbox()["y0"])
    y_pfet_top = snap(y_pfet_bot + max(b.oriented_bbox()["y1"] - b.oriented_bbox()["y0"]
                                       for b in pfets))
    y_north = snap(y_pfet_top + CH_TOP_UM)

    return {
        "nfet_row": (min(b.bbox["x0"] for b in nfets), 0.0,
                     max(b.bbox["x1"] for b in nfets), y_nfet_top),
        "pfet_row": (min(b.bbox["x0"] for b in pfets), y_pfet_bot,
                     max(b.bbox["x1"] for b in pfets), y_north),
        "channels": {"vssa": (0.0, CH_BOTTOM_UM),
                     "signal": (y_nfet_top, y_pfet_bot),
                     "vdda": (y_pfet_top, y_north)},
    }


# --- anchors ------------------------------------------------------------------
def collect_anchors(blocks: dict[str, Block]):
    """Turn every block's ports into anchors, one per (block, net, pad row).

    Thin adapter over the shared collector (``layout_common.collect_anchors``,
    issue #347): this cell's ``Block`` objects already carry placed ports
    (``Block.ports()`` orients then translates by the origin) and placed
    bboxes, so each block maps straight onto one shared-collector cell and
    the bucketing is the shared code's.  Block order is ``sorted(blocks)``,
    which fixes the anchor order this cell's stream is generated in.

    Every block exposes one pad per net -- a single-finger ``mos_array`` has
    one S, one D and one G port, a multi-finger one one S rail, one D rail
    and one gate comb, and a ring's four ``TAP_*`` ports sit on one closed
    li1 loop of which only the west one is wired -- so no pad row here ever
    needs a strap: each anchor is one 0.34 um met1 square over its own pad
    with one mcon, and the row-to-row wiring is the router's.
    """
    cells = []
    for block_id in sorted(blocks):
        block = blocks[block_id]
        bb = block.bbox
        cells.append((block_id, bb["y0"], bb["y1"], block.ports(), block.nets))
    return collect_cell_anchors(cells)


# --- router -------------------------------------------------------------------
class Router(RouterBase):
    """met1 horizontal + met2 vertical, one global x column per trunk.

    Same discipline as the sibling cells: every trunk owns its x column
    outright, so two met2 runs can never come within one pitch of each other
    and met1 is the only layer the greedy search has to keep clear.  There
    are no MiM capacitors here, so met3/met4 carry nothing and the shared
    ``connect_cap`` riser is never reached.  The shared core lives in
    layout_common.Router; this cell states its routing rules through the
    class-level policies: the boundary-clipped column proposal and no
    ``by_net`` bookkeeping of the metal the helpers add (this cell never
    reads it back).  What stays this cell's own is how a net's trunks are
    gathered into one channel spine (``route_net``) and the edge pins.
    """

    COL_BUDGET = 48
    CLIP_COLUMNS = True
    TAG_METAL_BY_NET = False


def channel_of(net: str) -> str:
    """Which channel a net's spine runs in: the supplies in their own rows'
    channels, every signal between the two device rows."""
    if net == VSS:
        return "vssa"
    if net == VDD:
        return "vdda"
    return "signal"


def route_net(router: Router, net: str, anchors: list[Anchor],
              channels: dict[str, tuple[float, float]]) -> dict:
    """Connect every anchor of one net and gather the trunks into one spine.

    Left to right, each anchor takes the free column nearest its own pad
    (``connect_met1``; no jog, so every via lands on the pad row).  Then one
    met1 spine runs along the net's channel from its westmost to its
    eastmost column on the free track nearest the channel's centre, and
    every trunk between the two ends is extended to that track -- so the
    spine is one polygon and every trunk meets it in its own via1.
    """
    if len(anchors) < 2:
        raise RouteError(f"net {net!r} has {len(anchors)} anchor(s), need 2")
    placed: dict[float, tuple[float, Anchor]] = {}
    for a in sorted(anchors, key=lambda a: (a.x0, a.block, sorted(a.ports))):
        col, y = router.connect_met1(a)
        placed[col] = (y, a)
    cols = sorted(placed)
    lo, hi = channels[channel_of(net)]
    y_sp = router.route_spine(net, cols[0], (lo + hi) / 2, cols[-1], (lo + hi) / 2)
    for col in cols[1:-1]:
        router.add_trunk_via(net, col, y_sp)
    return {
        "channel": channel_of(net),
        "anchors": [{"block": a.block, "plane": a.plane, "ports": list(a.ports),
                     "column_x_um": col, "y_um": placed[col][0]}
                    for col in cols for a in (placed[col][1],)],
        "spine_y_um": y_sp,
        "spine_x_um": [cols[0], cols[-1]],
    }


def block_of(blocks: dict[str, Block], gate_out: str, flavour: str) -> Block:
    """The one ``flavour`` block of an inverter (a phase output's drain, or
    the gate the `clk` pad rides)."""
    found = [b for b in blocks.values()
             if b.gate_out == gate_out and b.device is not None
             and b.device.model == flavour]
    if len(found) != 1:
        raise RouteError(f"gate {gate_out!r} has {len(found)} {flavour} blocks, expected 1")
    return found[0]


def column_of(routed: dict, block_id: str, port: str) -> float:
    """The trunk column an anchor was given, by block and port name."""
    for a in routed["anchors"]:
        if a["block"] == block_id and port in a["ports"]:
            return a["column_x_um"]
    raise RouteError(f"{block_id}.{port}: no anchor in the route summary")


def add_edge_pad(router: Router, net: str, rects: list[Rect],
                 label_at: tuple[float, float],
                 via_at: tuple[float, float] | None = None) -> None:
    """A met1 pin pad on the cell edge, labelled on met1.pin.

    ``via_at`` extends the trunk on that column out to the pad (a met2 trunk
    reaches the north/south edges); a pad that overlaps its net's own spine
    (the west-edge supply pads, with their bridge along the spine's track)
    passes none.
    """
    if not router.met1_free(net, rects):
        raise RouteError(f"pin pad for {net!r} at {rects[0].as_um()} clashes with routed met1")
    router.add_met1(net, rects)
    if via_at is not None:
        router.add_trunk_via(net, via_at[0], via_at[1])
    router.labels.append((L_MET1_PIN, net, label_at[0], label_at[1]))


# --- build --------------------------------------------------------------------
def build(blocks: dict[str, Block], extents: dict) -> tuple[dict, dict, dict]:
    """Strap every block, route every net, place the pins; return (draw
    params, compose request, route summary)."""
    anchors, straps, mcons = collect_anchors(blocks)
    xs: list[float] = []
    ys: list[float] = []
    for b in blocks.values():
        bb = b.bbox
        xs += [bb["x0"], bb["x1"]]
        ys += [bb["y0"], bb["y1"]]
    router = Router(min(xs), max(xs), min(ys), max(ys))
    for net, rect in straps:
        router.add_met1(net, [rect])
    for x, y in mcons:
        router.add_mcon(x, y)
    # Every pad is a single 0.34 um square: a jog off the pad row could only
    # climb into the gate row above it, so the via stays on the pad.
    for a in anchors:
        a.jog_um = 0.0

    by_net = group_anchors_by_net(anchors, NET_ORDER)
    channels = extents["channels"]
    summary: dict[str, dict] = {}
    for net in NET_ORDER:
        summary[net] = route_net(router, net, by_net[net], channels)

    # -- pins ------------------------------------------------------------------
    # The phase outputs climb their own inverter's pFET-drain trunk out of
    # the signal channel, through the vdda channel and the n-well ring, to a
    # pad on the north edge; `clk` climbs the clkb nFET gate trunk down
    # through the vssa channel and the p-tap ring to a pad on the south edge.
    x_lo, y_lo, y_hi = min(xs), min(ys), max(ys)
    half = PIN_PAD_UM / 2
    pins: dict[str, dict] = {}
    for net in PHASE_OUTPUTS:
        drain = block_of(blocks, net, "pfet")
        col = column_of(summary[net], drain.block_id, "U0_D")
        y_pad = y_hi - half
        add_edge_pad(router, net, [Rect.centred(col, y_pad, PIN_PAD_UM, PIN_PAD_UM)],
                     (col, y_pad), via_at=(col, y_pad))
        pins[net] = {"edge": "north", "x_um": col, "y_um": y_pad}
    gate = block_of(blocks, CLK_PAD_GATE, "nfet")
    col = column_of(summary[CLK_NET], gate.block_id, "U0_G")
    y_pad = y_lo + half
    add_edge_pad(router, CLK_NET, [Rect.centred(col, y_pad, PIN_PAD_UM, PIN_PAD_UM)],
                 (col, y_pad), via_at=(col, y_pad))
    pins[CLK_NET] = {"edge": "south", "x_um": col, "y_um": y_pad}
    # Each supply is labelled on a pad at the cell's west edge, bridged along
    # its own spine's track to the spine's west end (the ring's TAP_W column).
    # The pFET row starts east of the nFET row, so the vdda bridge is the
    # longer one; both cross nothing but their ring's west bar on met1.
    for net in (VSS, VDD):
        y_sp = summary[net]["spine_y_um"]
        x_sp = summary[net]["spine_x_um"][0]
        pad = Rect.um(x_lo - half, y_sp - half, x_lo + half, y_sp + half)
        bridge = Rect.hwire(x_lo, x_sp, y_sp, WIRE_UM)
        add_edge_pad(router, net, [pad, bridge], (x_lo, y_sp))
        pins[net] = {"edge": "west", "x_um": x_lo, "y_um": y_sp}

    draw_params = finalize_routing(router, summary)
    compose_req = compose_request(
        TOP_CELL,
        [{"id": b, "generator_report": f"{b}.json",
          "orientation": blocks[b].orientation} for b in sorted(blocks)],
        sorted(blocks),
        {b: dict(blocks[b].origin) for b in sorted(blocks)})
    route_summary = {
        "block_origins_um": {b: dict(blocks[b].origin) for b in sorted(blocks)},
        "block_orientation": {b: blocks[b].orientation for b in sorted(blocks)},
        "floorplan_um": {k: [round(v, 3) for v in extents[k]]
                         for k in ("nfet_row", "pfet_row")},
        "channels_um": {k: [round(v, 3) for v in channels[k]] for k in channels},
        "pins": pins,
        "pin_edges": {"north": list(PHASE_OUTPUTS), "south": [CLK_NET],
                      "west": [VSS, VDD]},
        # used_cols holds every trunk column, so this is the number of met2
        # trunks in the cell.
        "met2_columns_reserved": len(router.used_cols),
        "nets": summary,
    }
    return draw_params, compose_req, route_summary


# --- orientation check --------------------------------------------------------
def check_orientation_agrees(klt_cmd: list[str], out_dir: Path,
                             report: dict) -> None:
    """Assert this script's own orientation maths matches `klt gen-compose`'s.

    The floorplan places the flipped pFET blocks by transforming their
    reported bbox here rather than round-tripping through the composer, so a
    divergence between the two would move geometry silently.  One throwaway
    compose with every orientation in use pins them together.
    """
    orientations = sorted(_DIR_MAP)
    step = 40.0
    request = {
        "schema": "klt.gen_compose.request/1",
        "pdk": {"variant": PDK_VARIANT},
        "blocks": [{"id": f"o{i}", "generator_report": "orient_probe.json",
                    "orientation": o} for i, o in enumerate(orientations)],
        "placement": {"strategy": "explicit",
                      "order": [f"o{i}" for i in range(len(orientations))],
                      "origins_um": {f"o{i}": {"x": step * i, "y": step * i}
                                     for i in range(len(orientations))}},
        "connectivity": [],
        "options": {"cell_name": "orient_probe", "output": "orient_probe.gds"},
    }
    (out_dir / "orient_probe.json").write_text(json.dumps(report) + "\n")
    (out_dir / "orient.request.json").write_text(json.dumps(request, indent=2) + "\n")
    r = run([*klt_cmd, "gen-compose", "orient.request.json", "--format", "json"],
            cwd=out_dir)
    composed = json.loads(r.stdout)
    if composed.get("error"):
        raise RuntimeError(f"orientation check: {composed['error']}")
    for i, o in enumerate(orientations):
        want = orient_bbox(report["bbox_um"], o)
        got = composed["blocks"][i]["bbox_um"]
        for axis in ("x0", "x1", "y0", "y1"):
            if abs(want[axis] + step * i - got[axis]) > 1e-6:
                raise RuntimeError(
                    f"orientation {o!r}: this script computes {want[axis]}, "
                    f"klt gen-compose placed {got[axis]}")


# --- device-count evidence ----------------------------------------------------
#: The extracted model family each short schematic model name (as
#: ``clkgen_netlist`` stores it) comes back as.
FAMILY = {"nfet": "nfet_01v8", "pfet": "pfet_01v8"}


def count_check(raw: Counter, merged: Counter, devices: list[Device]) -> tuple[bool, dict]:
    """Compare the extracted counts with the netlist on both bases.

    ``merged_counts`` (devices sharing a model and all terminals combined,
    what an LVS combine-parallel-devices pass does) is compared against the
    netlist's ``X`` lines per model; ``raw_counts`` (one entry per drawn
    transistor) against the lines expanded by SPICE ``m=``.  The two differ
    exactly by the four phase-output inverters' ``m=2/3/4``.
    """
    counts = device_counts(devices)
    lines = {FAMILY[m]: c["lines"] for m, c in counts.items()}
    drawn = {FAMILY[m]: c["drawn"] for m, c in counts.items()}

    def by_family(counter: Counter) -> tuple[dict[str, int], list[str]]:
        found: dict[str, int] = {}
        other = dict(counter)
        for family in lines:
            hits = [k for k in counter if k.endswith(family)]
            found[family] = sum(counter[k] for k in hits)
            for k in hits:
                other.pop(k, None)
        return found, sorted(other)

    found_merged, other_merged = by_family(merged)
    found_raw, other_raw = by_family(raw)
    ok = (found_merged == lines and found_raw == drawn
          and not other_merged and not other_raw)
    return ok, {
        "expected_lines": {**lines, "total": sum(lines.values())},
        "expected_drawn": {**drawn, "total": sum(drawn.values())},
        "found_merged": {**found_merged, "total": sum(found_merged.values())},
        "found_raw": {**found_raw, "total": sum(found_raw.values())},
        "unexpected_models": sorted(set(other_merged) | set(other_raw)),
    }


def extracted_pins(netlist_text: str) -> list[str]:
    """The pin names `klt extract` reports (`* pin <name>` header lines)."""
    return sorted(line.split()[-1] for line in netlist_text.splitlines()
                  if line.startswith("* pin "))


# --- flow ---------------------------------------------------------------------
def read_schematic() -> tuple[list[str], list[Device], dict[str, Gate], list[str]]:
    """The reference netlist, as ports, devices, gates and net names.

    The floorplan and the routing order are tables (``GATE_ORDER`` /
    ``NET_ORDER``), so both are checked against what the reader derived
    before anything is drawn: a netlist that changed under them fails here
    rather than producing a layout under a stale table.
    """
    text = (HERE / NETLIST_REL).read_text()
    ports = parse_ports(text)
    nets = net_names(text)
    check_identifiers(nets + ports)
    devices = parse_netlist(text)
    gate_list = build_gates(devices)
    gates = {g.out: g for g in gate_list}
    if set(gates) != set(GATE_ORDER):
        raise NetlistError(
            f"GATE_ORDER does not match the netlist's gates (symmetric "
            f"difference {sorted(set(gates) ^ set(GATE_ORDER))}); update GATE_ORDER")
    if len(GATE_ORDER) != len(gates):
        raise NetlistError("GATE_ORDER repeats a gate")
    if set(NET_ORDER) != set(nets):
        raise NetlistError(
            f"NET_ORDER does not match the netlist's nets (symmetric "
            f"difference {sorted(set(NET_ORDER) ^ set(nets))}); update NET_ORDER")
    if len(NET_ORDER) != len(nets):
        raise NetlistError("NET_ORDER repeats a net")
    for port in ports:
        if port not in nets:
            raise NetlistError(f"port {port!r} is not connected in the netlist")
        if port not in (VDD, VSS, CLK_NET) and port not in gates:
            raise NetlistError(f"port {port!r} is neither a rail, {CLK_NET!r}, nor a gate output")
    if CLK_NET in gates:
        raise NetlistError(f"{CLK_NET!r} must be an input, not a gate output")
    if CLK_PAD_GATE not in gates or CLK_NET not in gates[CLK_PAD_GATE].inputs:
        raise NetlistError(f"{CLK_PAD_GATE!r} is not a gate that {CLK_NET!r} drives")
    for net in PHASE_OUTPUTS:
        if net not in gates or gates[net].kind != "inv":
            raise NetlistError(f"phase output {net!r} is not an inverter's output")
    return ports, devices, gates, nets


def flow(klt_cmd: list[str], pdk_root: Path, out_dir: Path,
         verbose: bool = True) -> dict:
    pdk_args = ["--pdk", PDK_VARIANT, "--pdk-root", str(pdk_root)]
    out_dir.mkdir(parents=True, exist_ok=True)

    def say(msg: str) -> None:
        if verbose:
            print(msg, flush=True)

    say("[1/6] read design/clkgen/clkgen.spice")
    ports, devices, gates, schematic_nets = read_schematic()
    blocks = layout_blocks(gates)
    say(f"  {len(gates)} gates, {len(devices)} device lines, "
        f"{len(schematic_nets)} nets")

    say("[2/6] klt gen device blocks")
    reports = gen_blocks(klt_cmd, pdk_args, out_dir,
                         [(b, "mos_array", b.upper(), mos_params(blocks[b].device))
                          for b in sorted(blocks)])
    for block_id, report in reports.items():
        blocks[block_id].report = report
    check_orientation_agrees(klt_cmd, out_dir, reports[sorted(blocks)[0]])

    say("[3/6] floorplan + body-tie rings")
    extents = place(blocks)
    ring_blocks = []
    for ring_id, add_well, net in RING_BLOCKS:
        row = "nfet_row" if ring_id == "ptapring" else "pfet_row"
        params, origin = ring_params([extents[row]], add_well)
        ring_blocks.append((ring_id, "guard_ring", ring_id.upper(), params))
        block = Block(ring_id, NONE, {"TAP_W": net})
        # Only one tap port per ring is wired: all four sit on the same closed
        # li1 ring, so one stands for the conductor.
        block.origin = origin
        blocks[ring_id] = block
    reports.update(gen_blocks(klt_cmd, pdk_args, out_dir, ring_blocks))
    for ring_id, _g, _c, _p in ring_blocks:
        blocks[ring_id].report = reports[ring_id]
    for block_id in sorted(blocks):
        have = {p["name"] for p in blocks[block_id].report["ports"]}
        want = set(blocks[block_id].nets)
        if not want <= have:
            raise RouteError(f"{block_id}: net table names ports the generator "
                             f"did not emit: {sorted(want - have)}")

    say("[4/6] route")
    draw_params, compose_req, route_summary = build(blocks, extents)
    say(f"  {len(draw_params['shapes'])} routing shapes, "
        f"{route_summary['met2_columns_reserved']} met2 trunks, "
        f"{len(draw_params['labels'])} pins")
    drc = draw_compose_and_drc(
        klt_cmd, pdk_args, out_dir, TOP_CELL, draw_params, compose_req,
        route_summary, say=say,
        draw_step="[5/6] klt draw (routing cell) + klt gen-compose "
                  "(explicit placement)",
        drc_step="      klt drc (sky130 deck)")

    say("[6/6] klt extract (device-count evidence)")
    run([*klt_cmd, "extract", f"{TOP_CELL}.gds", "--deck", "sky130", "--top", TOP_CELL]
        + pdk_args + ["-o", f"{TOP_CELL}.extract.spice", "--format", "json"],
        cwd=out_dir)
    netlist = (out_dir / f"{TOP_CELL}.extract.spice").read_text()
    raw, merged = parse_extract_devices(netlist)
    ok, tally = count_check(raw, merged, devices)
    # The seven .subckt ports must come back out of the extractor as named
    # pins: that is what the met1.pin labels are for, and a label that landed
    # on metal the net does not own would silently go missing here.
    pins_found = extracted_pins(netlist)
    if pins_found != sorted(ports):
        raise RuntimeError(
            f"extracted pins {pins_found} != the .subckt ports {sorted(ports)}")
    # Every schematic net must come back as exactly one extracted node.  A
    # terminal the router left dangling still extracts -- as an extra node on
    # an otherwise correct device -- so the device count alone cannot see it;
    # this count can.  The extractor names only the labelled nets (the
    # internal nodes come back as `$n`), so the comparison is by count, and
    # every port is additionally required to be a device-terminal net: a pin
    # pad that nothing reaches extracts as a pin on a conductor no terminal
    # sits on, which the count cannot see.
    extracted_nets = extract_nets(netlist)
    if len(extracted_nets) != len(schematic_nets):
        raise RuntimeError(
            f"extracted {len(extracted_nets)} distinct device-terminal nets, "
            f"schematic has {len(schematic_nets)}: a terminal is dangling or "
            f"two nets merged. extracted={extracted_nets} "
            f"schematic={sorted(schematic_nets)}")
    floating = sorted(set(ports) - set(extracted_nets))
    if floating:
        raise RuntimeError(f"port nets with no device terminal: {floating}")
    counts = device_counts(devices)
    evidence = {
        "tool": {**klt_pin(klt_cmd), "deck": "sky130", "top_cell": TOP_CELL,
                 "pdk": PDK_VARIANT,
                 "pdk_sources": "open_pdks f6eeac7 (sim/pdk.json)"},
        "reference_netlist": "design/clkgen/clkgen.spice",
        "method": (
            "klt extract over layout/analog/clkgen/clkgen.gds; devices counted "
            "by model from the extracted netlist. Two bases are recorded: "
            "raw_counts is one entry per drawn transistor (a netlist device "
            "with m=N is drawn as one N-finger parallel mos_array, which "
            "extracts as N transistors between the same S/D nets), and "
            "merged_counts merges devices sharing a model and all terminals, "
            "mirroring an LVS combine-parallel-devices pass. merged_counts is "
            "compared against the netlist's 42 X-lines per model and "
            "raw_counts against those lines expanded by SPICE m= (28 + 28): "
            "the two differ exactly by the four phase-output inverters' "
            "m=2/3/4, which the issue body's 42-device premise left out."),
        "comparison_basis": (
            "merged_counts vs the 42 X-lines of the netlist; raw_counts vs "
            "the 56 m-expanded units"),
        "netlist_counts": counts,
        "raw_counts": dict(sorted(raw.items())),
        "merged_counts": dict(sorted(merged.items())),
        "check": tally,
        "extracted_pins": pins_found,
        "net_count": {"schematic": len(schematic_nets),
                      "extracted": len(extracted_nets)},
        "pass": ok,
    }
    (out_dir / "extract-device-count.json").write_text(
        json.dumps(evidence, indent=2) + "\n")
    say(f"  extract device count (merged): {tally['found_merged']} "
        f"{'PASS' if ok else 'FAIL'}")
    if not ok:
        raise RuntimeError(f"extract device count check FAILED: {tally}")
    return {"drc": drc, "extract": evidence, "route": route_summary}


def main() -> int:
    return run_cli("gen_clkgen.py", HERE, TOP_CELL, flow)


if __name__ == "__main__":
    raise SystemExit(main())
