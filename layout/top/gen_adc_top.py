#!/usr/bin/env python3
"""layout/top/gen_adc_top.py -- assemble the ADC top (issue #122).

The single reviewable source of ``layout/top/adc_top.gds``: the modulator
(issue #29, ``layout/analog/modulator.gds``) and the routed decimator
(``layout/digital/decimator.gds``) placed per DR-004 in one stream, with the
bitstream and the clock crossing between them on the top level's own metal
and the bitstream shielded (DR-015).

    python3 layout/top/gen_adc_top.py            # regenerate + verify + emit
    python3 layout/top/gen_adc_top.py --check    # regenerate into a temp dir,
                                                 # compare the selected SHA-256,
                                                 # re-bind the committed evidence
    python3 layout/top/gen_adc_top.py --negative-control
                                                 # with a regeneration: also
                                                 # prove the rail grade sees a
                                                 # vssa-VSSD bridge

Exit codes (``--check``): 0 pass, 1 the stream regressed or the evidence is
stale, 2 cannot verify (the recorded klt build does not resolve).

Knobs, in um.  ``SEPARATION_UM`` is #29's reservation for this assembly.
``W_UM`` is the modulator's own wire width (the landing pad side its access
search certified), so a crossing is never wider than the pad it leaves.
``WALL_GAP_UM`` is the bitstream's gap to each shield wall and ``DIE_GAP_UM``
the west wall's to the decimator's die boundary.  ``CLEAR_UM`` is the
shield's clearance to metal of another net and ``MIN_SPACE_UM`` the least gap
the pre-draw check accepts: the deck's met3.space.1 and met4.space.1 (0.30,
read from the pinned deck).  ``VIA3_PITCH_UM`` paces the via3 arrays that
join the walls to the plane, each keeping ``VIA_EDGE_UM`` from the plane's
ends and the clock slot.  ``STUB_OVERLAP_UM`` is how far a met3 landing
strip reaches into a decimator pin stub; ``TIE_PAD_UM`` and ``TIE_MET2_UM``
are the guard-ring tie's pads, the modulator's own ring tie.  The tie's
licon1 keeps ``TIE_CLEAR_UM`` from the bitstream pad.  A deck marker within
``DRC_GUARD_UM`` of a top-level shape is the top's own, and the placed
streams are checked against the top's shapes within ``CHECK_WINDOW_UM``
before anything is drawn.

Method -- nothing is edited in either partition and nothing is hand-drawn:

* **Both inputs are pinned by sha256 and only read.**  Every coordinate the
  top draws is derived from the streams: the two decimator-facing pads of the
  modulator (its ``met1.label`` pins and the met4 under them), the modulator's
  outline and guard-ring licon1, the decimator's die boundary and its ``din``
  and ``clk`` pin stubs.  A moved input therefore fails loudly here, and a
  re-pinned one re-derives the whole crossing instead of stranding stale
  metal.
* **Placement (DR-004 item 3, #29's reservation).**  The modulator stays at
  the origin, so #29's coordinates hold in the top's frame.  The decimator is
  mirrored about x and set ``SEPARATION_UM`` south of the guard ring's outer
  edge, far enough east that its pin edge sits beside the modulator's
  decimator-facing pin column: both crossings leave their pads straight
  south and neither enters the digital die.
* **The bitstream** continues the modulator's own met4 trunk south to the
  decimator's ``din`` stub and lands on it with one via3 and a met3 strip.
* **The clock** does the same to the decimator's ``clk`` stub.  It passes
  under the bitstream's shield through a slot in the ground plane; DR-004
  item 4's "buffer on VDDD" is the decimator's own root clock buffer
  (``clkbuf_0_clk``, ``sky130_fd_sc_hd__buf_4``), which is why no cell is
  drawn for it (DR-015).
* **The shield** is tied to ``vssa``: an mcon on the guard ring's li1 south
  bar at one of its own licon1 positions, the pad stack the modulator's ring
  ties already use, a met3 ground plane under the bitstream and a met4 wall
  on each side of it, joined by via3 arrays.  It is tied at the analog end
  only: a second tie to ``VSSD`` would join the two grounds, which DR-004
  item 1 forbids inside the block.
* **Evidence**: ``klt drc`` over the whole top must report no violation
  within ``DRC_GUARD_UM`` of any shape the top draws, and ``klt
  components`` over the li1/met1..met5 stack must show the four rails on
  four different components, each crossing as one conductor from pad to pin,
  and the shield on the ``vssa`` component and on no other.

Determinism: no randomness and every list is built in a fixed order, so a
re-run at the recorded klt build reproduces the stream byte for byte, which
is what ``--check`` asserts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import artifacts as store
sys.path.insert(0, str(HERE.parent / "analog"))

from gds_shapes import Transform, flatten as gds_flatten, labels as gds_labels, read_layout  # noqa: E402
from layout_common import (L_MET1, L_MET2, L_MET3, L_MET4, L_MCON, L_VIA, L_VIA2, L_VIA3,  # noqa: E402
                           MCON_UM, PDK_VARIANT, VIA2_UM, VIA3_UM, VIA_UM, PinError, klt_pin,
                           recorded_pin, run, snap)

TOP_CELL = "adc_top"
ROUTE_CELL = "ROUTE"
PIN_FILE = REPO / ".github" / "klt-version"
COMMITTED_STREAM = f"layout/top/{TOP_CELL}.gds"
DRC_NAME = "drc.report.json"
COMPONENTS_NAME = "components.report.json"
CONTROL_NAME = "components.negative-control.report.json"

MODULATOR = {"file": "layout/analog/modulator.gds", "cell": "modulator",
             "sha256": "050a05992c5d1bda61b65acfbc8a251cba2b7cbae0c3cc31a28825812ee52ad6"}
DECIMATOR = {"file": "layout/digital/decimator.gds", "cell": "decimator",
             "sha256": "4b25ab4eca513fab42cb2eef78d0f6cb16fc7cf2ad338038c5e67d5efd25ce2e"}

L_LICON1 = (66, 44)
L_LI1 = (67, 20)
L_PSDM = (94, 20)
L_MET5 = (72, 20)
L_VIA4 = (71, 44)
L_DIE = (235, 4)
L_LI1_LABEL = (67, 5)
L_MET1_LABEL = (68, 5)
L_MET2_LABEL = (69, 5)
L_MET3_LABEL = (70, 5)
L_MET4_LABEL = (71, 5)
L_MET5_LABEL = (72, 5)

BS = "bs"
CLK = "clk"
DIN = "din"
SHIELD = "vssa"
ANALOG_RAILS = ("vdda", "vssa")
DIGITAL_RAILS = ("VDDD", "VSSD")
RAILS = ANALOG_RAILS + DIGITAL_RAILS

SEPARATION_UM = 20.0
W_UM = 0.49
WALL_GAP_UM = 0.50
DIE_GAP_UM = 0.50
CLEAR_UM = 0.40
MIN_SPACE_UM = 0.30
VIA3_PITCH_UM = 4.0
VIA_EDGE_UM = 0.40
STUB_OVERLAP_UM = 0.40
TIE_PAD_UM = 1.0
TIE_MET2_UM = 0.42
TIE_CLEAR_UM = 1.0
DRC_GUARD_UM = 2.0
CHECK_WINDOW_UM = 1.0

CONDUCTORS = (("li1", L_LI1), ("met1", L_MET1), ("met2", L_MET2), ("met3", L_MET3),
              ("met4", L_MET4), ("met5", L_MET5))
VIAS = (("mcon", L_MCON, "li1", "met1"), ("via1", L_VIA, "met1", "met2"),
        ("via2", L_VIA2, "met2", "met3"), ("via3", L_VIA3, "met3", "met4"),
        ("via4", L_VIA4, "met4", "met5"))
LABEL_LAYERS = (("li1_label", L_LI1_LABEL, "li1"), ("met1_label", L_MET1_LABEL, "met1"),
                ("met2_label", L_MET2_LABEL, "met2"), ("met3_label", L_MET3_LABEL, "met3"),
                ("met4_label", L_MET4_LABEL, "met4"), ("met5_label", L_MET5_LABEL, "met5"))


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned(path: Path, want: str, what: str) -> None:
    """Fail unless ``path`` exists and hashes to ``want``."""
    if not path.exists():
        raise RuntimeError(f"{what} is missing: {path}")
    if sha256_of(path) != want:
        raise RuntimeError(
            f"{what} {path} has sha256 {sha256_of(path)}, this top was generated "
            f"against {want}. The geometry here is stale: re-pin the input, "
            "regenerate the top against it and refresh the recorded hash.")


def repo_file(name: str) -> Path:
    return (REPO / name).resolve()


def rel(path: Path, start: Path) -> str:
    return os.path.relpath(path, start).replace(os.sep, "/")


def box_um(box, dbu: float) -> list[float]:
    return [round(v * dbu, 6) for v in box]


def contains(box, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def shapes_under(shapes, layer, point) -> list:
    return [list(b) for l, d, *b in shapes if (l, d) == layer and contains(b, *point)]


def one_label(texts, name: str) -> tuple[float, float]:
    hits = [(t[3], t[4]) for t in texts if t[2] == name]
    if len(hits) != 1:
        raise RuntimeError(f"expected exactly one label {name!r}, found {len(hits)}: {hits}")
    return hits[0]


def port_labels(layout, top: str) -> list:
    """The labels a composed top draws itself: those of its direct ``route__``
    instances (a compose puts a top's own labels in a sub-cell)."""
    out = []
    for name, _xf in layout.cells[top].instances:
        if name.startswith("route__"):
            out += [t for t in gds_labels(layout, name) if (t[0], t[1]) == L_MET1_LABEL]
    return sorted(out)


def union(boxes) -> list[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def read_inputs(decimator=None) -> dict:
    """Pin both partition streams and read every anchor the plan derives from.

    Nothing is transcribed: a pad is wherever the stream labels the port, and
    the metal the crossing continues is the metal under that label.
    """
    mod_gds = repo_file(MODULATOR["file"])
    dec_gds = decimator or repo_file(DECIMATOR["file"])
    pinned(mod_gds, MODULATOR["sha256"], "modulator stream")
    pinned(dec_gds, DECIMATOR["sha256"], "decimator stream")
    mod, dec = read_layout(mod_gds), read_layout(dec_gds)
    mod_shapes = list(gds_flatten(mod, MODULATOR["cell"]))
    pins = port_labels(mod, MODULATOR["cell"])
    port_names = sorted({t[2] for t in pins})

    def mod_pad(name: str) -> dict:
        xy = one_label(pins, name)
        met4 = shapes_under(mod_shapes, L_MET4, xy)
        met3 = sorted({tuple(b) for b in shapes_under(mod_shapes, L_MET3, xy)})
        met1 = sorted({tuple(b) for b in shapes_under(mod_shapes, L_MET1, xy)})
        if not met4 or len(met3) != 1 or len(met1) != 1:
            raise RuntimeError(f"the modulator's {name} pad at {xy} is not one pad over a "
                               f"met4 trunk: met4 {met4}, met3 {met3}, met1 {met1}")
        xs = {round(b[0], 6) for b in met4} | {round(b[2], 6) for b in met4}
        if len(xs) != 2 or abs((min(xs) + max(xs)) / 2 - xy[0]) > 1e-6:
            raise RuntimeError(f"the modulator's {name} met4 at {xy} is not centred on its label")
        return {"xy": list(xy), "met1": list(met1[0]), "met3": list(met3[0]), "met4": met4,
                "x": [min(xs), max(xs)]}

    bs, clk = mod_pad(BS), mod_pad(CLK)
    if abs(bs["xy"][1] - clk["xy"][1]) > 1e-6:
        raise RuntimeError(f"the {BS} and {CLK} pads do not share a row: {bs['xy']} {clk['xy']}")
    if not clk["x"][0] - bs["x"][1] >= WALL_GAP_UM + W_UM + MIN_SPACE_UM:
        raise RuntimeError(f"{WALL_GAP_UM} um gap and a {W_UM} um wall do not fit between the "
                           f"{BS} and {CLK} trunks ({clk['x'][0] - bs['x'][1]} um apart)")
    outline = union([b for l, d, *b in mod_shapes if (l, d) == L_PSDM])
    ring = max((b for l, d, *b in mod_shapes if (l, d) == L_LI1), key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    bar_licons = [b for l, d, *b in mod_shapes
                  if (l, d) == L_LICON1 and (b[1] + b[3]) / 2 < ring[1] + 2.0
                  and (b[0] + b[2]) / 2 < bs["met1"][0] - TIE_CLEAR_UM]
    if not bar_licons:
        raise RuntimeError("no guard-ring licon1 on the south bar west of the bitstream pad")
    tie = max(bar_licons, key=lambda b: b[0] + b[2])

    cell = dec.cells[DECIMATOR["cell"]]
    own = [(l, d, *box_um(b, dec.dbu_um)) for l, d, b in cell.shapes]
    texts = sorted((l, d, t, round(x * dec.dbu_um, 6), round(y * dec.dbu_um, 6))
                   for l, d, t, x, y in cell.texts)
    die = union([b for l, d, *b in own if (l, d) == L_DIE])
    met3_own = [b for l, d, *b in own if (l, d) == L_MET3]

    def touching(a, b) -> bool:
        return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])

    def dec_pin(name: str) -> dict:
        xy = one_label(texts, name)
        stubs = [b for b in shapes_under(own, L_MET3, xy) if abs(b[0] - die[0]) < 1e-6]
        if len(stubs) != 1:
            raise RuntimeError(f"the decimator's {name} pin at {xy} is not one stub on the die's "
                               f"west boundary: {stubs}")
        metal, frontier = [stubs[0]], [stubs[0]]
        while frontier:
            current = frontier.pop()
            for b in met3_own:
                if touching(b, current) and b not in metal:
                    metal.append(b)
                    frontier.append(b)
        return {"xy": list(xy), "stub": stubs[0], "metal": sorted(metal)}

    return {
        "modulator": {"layout": mod, "shapes": mod_shapes, "ports": port_names, "pins": pins,
                      "outline": outline, "ring": ring, "tie_licon": tie, BS: bs, CLK: clk},
        "decimator": {"layout": dec, "own": own,
                      "ports": sorted({t[2] for t in texts}),
                      "die": die, DIN: dec_pin(DIN), CLK: dec_pin(CLK),
                      "VDDD": list(one_label(texts, "VDDD")), "VSSD": list(one_label(texts, "VSSD")),
                      "straps": [b for l, d, *b in own if (l, d) == L_MET5]},
    }


class Drawing:
    """Shapes and labels on explicit (layer, datatype) pairs, each shape tagged
    with its net; ``params()`` is the ``klt draw`` request."""

    def __init__(self) -> None:
        self.shapes: list[tuple[str, tuple, list]] = []
        self.labels: list[tuple[tuple, str, float, float]] = []

    def rect(self, net: str, layer, x0: float, y0: float, x1: float, y1: float) -> list:
        box = [snap(v) for v in (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))]
        self.shapes.append((net, layer, box))
        return box

    def centred(self, net: str, layer, cx: float, cy: float, w: float, h: float) -> list:
        return self.rect(net, layer, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

    def label(self, layer, text: str, x: float, y: float) -> None:
        self.labels.append((layer, text, snap(x), snap(y)))

    def params(self) -> dict:
        return {"shapes": [{"layer": list(layer), "rect_um": box} for _n, layer, box in self.shapes],
                "labels": [{"layer": list(layer), "text": text, "at_um": [x, y]}
                           for layer, text, x, y in self.labels]}


def place(origin, x: float, y: float) -> tuple[float, float]:
    """A point of the decimator's frame in the top's: ``mirror_x``, then the
    origin (#29's reservation puts the decimator south with its pin edge
    facing the modulator's decimator-facing pin column)."""
    return (round(origin[0] - x, 6), round(origin[1] + y, 6))


def placed_box(origin, box) -> list:
    """An axis-aligned box of the decimator's frame in the top's."""
    x0, y0 = place(origin, box[2], box[1])
    x1, y1 = place(origin, box[0], box[3])
    return [x0, y0, x1, y1]


def r6(values) -> list:
    return [round(float(v), 6) for v in values]


def make_plan(ins: dict) -> dict:
    """The floorplan and every shape the top draws, all in the top's frame."""
    mod, dec = ins["modulator"], ins["decimator"]
    bs, clk = mod[BS], mod[CLK]
    bx0, bx1 = bs["x"]
    cx0, cx1 = clk["x"]
    bx, by = bs["xy"]
    cx = clk["xy"][0]
    south = mod["outline"][1]
    die = dec["die"]
    wall_w0 = round(bx0 - WALL_GAP_UM - W_UM, 6)
    origin = (snap(wall_w0 - DIE_GAP_UM), snap(south - SEPARATION_UM - (die[3] - die[1])))
    din_x, din_y = place(origin, *dec[DIN]["xy"])
    clk_x, clk_y = place(origin, *dec[CLK]["xy"])
    hw = W_UM / 2
    d = Drawing()

    for net, x0, x1, xc, y in ((BS, bx0, bx1, bx, din_y), (CLK, cx0, cx1, cx, clk_y)):
        d.rect(net, L_MET4, x0, y - hw, x1, by)
        d.rect(net, L_MET3, origin[0] - STUB_OVERLAP_UM, y - hw, x1, y + hw)
        d.centred(net, L_MET3, xc, y, W_UM, W_UM)
        d.centred(net, L_VIA3, xc, y, VIA3_UM, VIA3_UM)

    walls = (r6((wall_w0, wall_w0 + W_UM)), r6((bx1 + WALL_GAP_UM, bx1 + WALL_GAP_UM + W_UM)))
    if cx0 - walls[1][1] < MIN_SPACE_UM:
        raise RuntimeError(f"the east shield wall reaches within {cx0 - walls[1][1]} um of the "
                           f"{CLK} trunk")
    y_bot, y_top = round(din_y - hw, 6), by
    plane_top = round(bs["met3"][1] - CLEAR_UM, 6)
    plane_bot = round(din_y + hw + CLEAR_UM, 6)
    slot = r6((clk_y - hw - CLEAR_UM, clk_y + hw + CLEAR_UM))
    for x0, x1 in walls:
        d.rect(SHIELD, L_MET4, x0, y_bot, x1, y_top)
    plane = (r6((walls[0][0], slot[1], walls[1][1], plane_top)),
             r6((walls[0][0], plane_bot, walls[1][1], slot[0])))
    for x0, y0, x1, y1 in plane:
        d.rect(SHIELD, L_MET3, x0, y0, x1, y1)
    via3 = []
    for x0, x1 in walls:
        y = plane_top - VIA_EDGE_UM
        while y >= plane_bot + VIA_EDGE_UM:
            if not slot[0] - VIA_EDGE_UM <= y <= slot[1] + VIA_EDGE_UM:
                d.centred(SHIELD, L_VIA3, (x0 + x1) / 2, snap(y), VIA3_UM, VIA3_UM)
                via3.append([snap((x0 + x1) / 2), snap(y)])
            y -= VIA3_PITCH_UM
    licon = mod["tie_licon"]
    tx, ty = snap((licon[0] + licon[2]) / 2), snap((licon[1] + licon[3]) / 2)
    for layer, side in ((L_MCON, MCON_UM), (L_MET1, TIE_PAD_UM), (L_VIA, VIA_UM),
                        (L_MET2, TIE_MET2_UM), (L_VIA2, VIA2_UM), (L_MET3, W_UM),
                        (L_VIA3, VIA3_UM), (L_MET4, W_UM)):
        d.centred(SHIELD, layer, tx, ty, side, side)
    for layer in (L_MET3, L_MET4):
        d.rect(SHIELD, layer, tx - hw, ty - hw, walls[0][1], ty + hw)
    d.label(L_MET1_LABEL, SHIELD, tx, ty)

    stubs = {name: placed_box(origin, dec[name]["stub"]) for name in (DIN, CLK)}
    die_placed = placed_box(origin, die)
    return {
        "modulator": {"origin": [0.0, 0.0], "orientation": "none", "outline": mod["outline"]},
        "decimator": {"origin": list(origin), "orientation": "mirror_x", "die": die_placed},
        "separation_um": round(south - die_placed[3], 6),
        "separation_x_um": [die_placed[0], min(die_placed[2], mod["outline"][2])],
        "pads": {BS: {"xy": bs["xy"], "met4_x": [bx0, bx1], "met4": bs["met4"], "met1": bs["met1"]},
                 CLK: {"xy": clk["xy"], "met4_x": [cx0, cx1], "met4": clk["met4"], "met1": clk["met1"]}},
        "pins": {DIN: [din_x, din_y], CLK: [clk_x, clk_y]},
        "stubs": stubs,
        "pin_metal": {name: [placed_box(origin, b) for b in dec[name]["metal"]] for name in (DIN, CLK)},
        "shield": {"walls": [list(w) for w in walls], "plane": [list(p) for p in plane],
                   "slot": list(slot), "via3": via3, "tie": [tx, ty], "y": [y_bot, y_top]},
        "drawing": d,
    }


def foreign_shapes(plan: dict, ins: dict) -> list:
    """Every shape of both placed streams on the layers the top draws, within
    ``CHECK_WINDOW_UM`` of the top's own shapes: ``(source, layer, box)``."""
    boxes = [b for _n, _l, b in plan["drawing"].shapes]
    window = [min(b[0] for b in boxes) - CHECK_WINDOW_UM, min(b[1] for b in boxes) - CHECK_WINDOW_UM,
              max(b[2] for b in boxes) + CHECK_WINDOW_UM, max(b[3] for b in boxes) + CHECK_WINDOW_UM]
    layers = {layer for _n, layer, _b in plan["drawing"].shapes}
    origin = plan["decimator"]["origin"]
    out = []
    for name, mirrored in (("modulator", False), ("decimator", True)):
        source = ins[name]
        shapes = source["shapes"] if not mirrored else gds_flatten(source["layout"], DECIMATOR["cell"])
        for l, d, *b in shapes:
            if (l, d) not in layers:
                continue
            box = list(b) if not mirrored else placed_box(origin, b)
            if box[2] > window[0] and box[0] < window[2] and box[3] > window[1] and box[1] < window[3]:
                out.append((name, (l, d), [round(v, 6) for v in box]))
    return sorted(out, key=lambda s: (s[0], s[1], s[2]))


def allowed_contact(plan: dict, net: str, source: str, box):
    """How a placed-stream shape that touches the top's ``net`` shape is
    taken: ``"required"`` for the metal the crossing must continue (the
    modulator pad's own met4, the decimator's pin stub), ``"same net"`` for
    the rest of that decimator pin's met3, ``None`` for anything else."""
    if net not in (BS, CLK):
        return None
    pin = DIN if net == BS else CLK
    if source == "modulator":
        return "required" if box in plan["pads"][net]["met4"] else None
    if box == plan["stubs"][pin]:
        return "required"
    return "same net" if box in plan["pin_metal"][pin] else None


def check_clear(plan: dict, ins: dict) -> dict:
    """Refuse to draw unless every top shape either touches exactly the
    placed metal it is meant to connect to or keeps ``MIN_SPACE_UM`` from all
    the rest on its own layer, and every meant contact really touches."""
    foreign = foreign_shapes(plan, ins)
    problems, contacts, same_net = [], Counter(), Counter()
    for net, layer, box in plan["drawing"].shapes:
        for source, flayer, fbox in foreign:
            if flayer != layer:
                continue
            gap_x = max(0.0, fbox[0] - box[2], box[0] - fbox[2])
            gap_y = max(0.0, fbox[1] - box[3], box[1] - fbox[3])
            if gap_x == 0.0 and gap_y == 0.0:
                kind = allowed_contact(plan, net, source, fbox)
                if kind == "required":
                    contacts[(net, source)] += 1
                elif kind == "same net":
                    same_net[(net, source)] += 1
                else:
                    problems.append(f"{net} {layer} {box} overlaps {source} {fbox}")
            elif gap_x < MIN_SPACE_UM and gap_y < MIN_SPACE_UM:
                problems.append(f"{net} {layer} {box} is {max(gap_x, gap_y)} um from {source} {fbox}")
    for net, source in ((BS, "modulator"), (CLK, "modulator"), (BS, "decimator"), (CLK, "decimator")):
        if not contacts[(net, source)]:
            problems.append(f"nothing of {net} reaches the {source} it must connect to")
    if problems:
        raise RuntimeError("the crossing does not clear the placed streams:\n  " + "\n  ".join(problems))
    return {"foreign_shapes_in_window": len(foreign),
            "required_contacts": {f"{n} on {s}": c for (n, s), c in sorted(contacts.items())},
            "same_net_pin_metal": {f"{n} on {s}": c for (n, s), c in sorted(same_net.items())}}


def compose_request(plan: dict, out_dir: Path, decimator=None) -> dict:
    return {
        "schema": "klt.gen_compose.request/1",
        "pdk": {"variant": PDK_VARIANT},
        "blocks": [
            {"id": "modulator", "cell": {"gds_path": rel(repo_file(MODULATOR["file"]), out_dir),
                                         "cell_name": MODULATOR["cell"]}},
            {"id": "decimator", "cell": {"gds_path": rel(decimator or repo_file(DECIMATOR["file"]), out_dir),
                                         "cell_name": DECIMATOR["cell"]},
             "orientation": plan["decimator"]["orientation"]},
            {"id": "route", "generator_report": "draw.json"},
        ],
        "placement": {"strategy": "explicit",
                      "order": ["modulator", "decimator", "route"],
                      "origins_um": {"modulator": {"x": 0.0, "y": 0.0},
                                     "decimator": {"x": plan["decimator"]["origin"][0],
                                                   "y": plan["decimator"]["origin"][1]},
                                     "route": {"x": 0.0, "y": 0.0}}},
        "connectivity": [],
        "options": {"cell_name": TOP_CELL, "output": f"{TOP_CELL}.gds"},
    }


def compose(klt_cmd: list, out_dir: Path, plan: dict, decimator=None) -> dict:
    """``klt draw`` the top's own metal, then ``klt gen-compose`` the two
    pinned streams and it, as a placer only (no connectivity, no routing)."""
    (out_dir / "draw.request.json").write_text(json.dumps(plan["drawing"].params(), indent=1) + "\n")
    r = run([*klt_cmd, "draw", "--params", "draw.request.json", "--cell-name", ROUTE_CELL,
             "-o", "route.gds", "--format", "json"], cwd=out_dir)
    (out_dir / "draw.json").write_text(r.stdout)
    request = compose_request(plan, out_dir, decimator)
    (out_dir / "compose.request.json").write_text(json.dumps(request, indent=2) + "\n")
    r = run([*klt_cmd, "gen-compose", "compose.request.json", "--format", "json"], cwd=out_dir)
    gds = out_dir / f"{TOP_CELL}.gds"
    if not gds.exists():
        raise RuntimeError(f"gen-compose did not write {gds}")
    return json.loads(r.stdout)


def check_placed(out_dir: Path, plan: dict) -> dict:
    """Read the composed stream back: both blocks sit where the floorplan put
    them and the top's own cell holds exactly the shapes and labels drawn."""
    layout = read_layout(out_dir / f"{TOP_CELL}.gds")
    top = layout.cells[TOP_CELL]
    placed = dict(top.instances)
    ox, oy = plan["decimator"]["origin"]
    want = {"modulator__modulator": Transform(1, 0, 0, 1, 0, 0),
            "decimator__decimator": Transform(-1, 0, 0, 1, round(ox * 1000), round(oy * 1000))}
    for name, xf in want.items():
        got = placed.get(name)
        if got is None or any(abs(a - b) > 1e-6 for a, b in
                              zip((got.a, got.b, got.c, got.d, got.tx, got.ty),
                                  (xf.a, xf.b, xf.c, xf.d, xf.tx, xf.ty))):
            raise RuntimeError(f"{name} is placed with {got}, the floorplan says {xf}")
    routes = [n for n in placed if n.startswith("route__")]
    if set(placed) != set(want) | set(routes) or len(routes) != 1:
        raise RuntimeError(f"the top instantiates {sorted(placed)}, expected two blocks and one ROUTE cell")
    if placed[routes[0]] != Transform(1, 0, 0, 1, 0, 0):
        raise RuntimeError(f"the top's ROUTE cell is placed with {placed[routes[0]]}")
    got_shapes = Counter((l, d) + tuple(b) for l, d, b in layout.cells[routes[0]].shapes)
    want_shapes = Counter(layer + tuple(round(v * 1000) for v in box)
                          for _n, layer, box in plan["drawing"].shapes)
    if got_shapes != want_shapes:
        raise RuntimeError("the ROUTE cell's shapes are not the ones the plan drew")
    got_labels = sorted((l, d, t, x * layout.dbu_um, y * layout.dbu_um)
                        for l, d, t, x, y in layout.cells[routes[0]].texts)
    want_labels = sorted(layer + (text, x, y) for layer, text, x, y in plan["drawing"].labels)
    if any(a[:3] != b[:3] or abs(a[3] - b[3]) > 1e-6 or abs(a[4] - b[4]) > 1e-6
           for a, b in zip(got_labels, want_labels)) or len(got_labels) != len(want_labels):
        raise RuntimeError(f"the ROUTE cell's labels {got_labels} are not the plan's {want_labels}")
    return {"route_cell": routes[0], "instances": sorted(placed)}


def near_crossing(violation: dict, plan: dict) -> bool:
    box = [violation["bbox"][k] / 1000.0 for k in ("left", "bottom", "right", "top")]
    return any(box[2] > r[0] - DRC_GUARD_UM and box[0] < r[2] + DRC_GUARD_UM
               and box[3] > r[1] - DRC_GUARD_UM and box[1] < r[3] + DRC_GUARD_UM
               for _n, _l, r in plan["drawing"].shapes)


def region_of(violation: dict, plan: dict) -> str:
    x = (violation["bbox"]["left"] + violation["bbox"]["right"]) / 2000.0
    y = (violation["bbox"]["bottom"] + violation["bbox"]["top"]) / 2000.0
    if contains(plan["modulator"]["outline"], x, y):
        return "modulator"
    if contains(plan["decimator"]["die"], x, y):
        return "decimator"
    return "outside both blocks"


def grade_drc(drc: dict, plan: dict) -> dict:
    """Hold the assembled stream to *no violation of the crossing's own*: every
    deck marker within ``DRC_GUARD_UM`` of a top-level shape fails, and so
    does one outside both partitions, since nothing but the crossing is drawn
    there.  The partitions' own markers are counted by region (none are left:
    the vendored comparator reports 0 alone, DR-018)."""
    own = [{"rule": v["rule"], "bbox_um": [round(v["bbox"][k] / 1000.0, 3)
                                            for k in ("left", "bottom", "right", "top")]}
           for v in drc.get("violations", []) if near_crossing(v, plan)]
    elsewhere = Counter(region_of(v, plan) for v in drc.get("violations", []) if not near_crossing(v, plan))
    return {"method": f"klt drc (sky130 deck) over the whole assembled stream: a marker within "
                      f"{DRC_GUARD_UM} um of any shape the top draws is the crossing's own and fails "
                      "the flow; the rest are the partitions' own and are counted by region (none are "
                      "left: the vendored comparator reports 0 alone, DR-018)",
            "guard_um": DRC_GUARD_UM,
            "deck_violations": drc.get("violation_count"),
            "crossing_violation_count": len(own),
            "crossing_violations": own,
            "elsewhere": dict(sorted(elsewhere.items())),
            "pass": drc.get("status") in ("clean", "violations") and not own
            and not elsewhere.get("outside both blocks")}


def drc_evidence(klt_cmd: list, pdk_args: list, out_dir: Path, plan: dict) -> dict:
    r = run([*klt_cmd, "drc", f"{TOP_CELL}.gds", "--deck", "sky130", "--top", TOP_CELL,
             "--format", "json", *pdk_args], cwd=out_dir, check=False)
    drc = json.loads(r.stdout) if r.stdout.strip() else {"error": r.stderr[-800:]}
    if "status" not in drc:
        raise RuntimeError(f"klt drc wrote no verdict: {json.dumps(drc)[:600]}")
    drc["crossing"] = grade_drc(drc, plan)
    (out_dir / DRC_NAME).write_text(json.dumps(drc, indent=2) + "\n")
    if not drc["crossing"]["pass"]:
        raise RuntimeError(f"klt drc: {drc['crossing']['crossing_violation_count']} violations are the "
                           f"crossing's own: {json.dumps(drc['crossing']['crossing_violations'][:12])}; "
                           f"elsewhere: {drc['crossing']['elsewhere']}")
    return drc


def components_probes(plan: dict, ins: dict) -> list:
    """Point-to-component probes, in the top's frame: both ends and the middle
    of each crossing, the shield's tie, walls and plane, and each rail's own
    labelled pin or strap."""
    bx, cx = plan["pads"][BS]["xy"][0], plan["pads"][CLK]["xy"][0]
    din_x, din_y = plan["pins"][DIN]
    clk_x, clk_y = plan["pins"][CLK]
    origin = plan["decimator"]["origin"]
    vddd, vssd = place(origin, *ins["decimator"]["VDDD"]), place(origin, *ins["decimator"]["VSSD"])
    walls = plan["shield"]["walls"]
    upper, lower = plan["shield"]["plane"]
    mid = round((lower[1] + upper[3]) / 2, 3)
    return [
        ("bs_modulator_pad", "met1", bx, plan["pads"][BS]["xy"][1]),
        ("bs_run", "met4", bx, mid),
        ("bs_decimator_pin", "met3", din_x, din_y),
        ("clk_modulator_pad", "met1", cx, plan["pads"][CLK]["xy"][1]),
        ("clk_run", "met4", cx, mid),
        ("clk_decimator_pin", "met3", clk_x, clk_y),
        ("shield_tie", "met1", *plan["shield"]["tie"]),
        ("shield_west_wall", "met4", (walls[0][0] + walls[0][1]) / 2, mid),
        ("shield_east_wall", "met4", (walls[1][0] + walls[1][1]) / 2, mid),
        ("shield_plane", "met3", (walls[0][0] + walls[1][1]) / 2, mid),
        ("vdda_pin", "met1", *one_label(ins["modulator"]["pins"], "vdda")),
        ("vssa_pin", "met1", *one_label(ins["modulator"]["pins"], "vssa")),
        ("VDDD_strap", "met5", *vddd),
        ("VSSD_strap", "met5", *vssd),
    ]


def components_request(plan: dict, ins: dict) -> dict:
    return {
        "conductors": [{"name": n, "layer": list(l)} for n, l in CONDUCTORS],
        "vias": [{"name": n, "layer": list(l), "between": [a, b]} for n, l, a, b in VIAS],
        "label_layers": [{"name": n, "layer": list(l), "conductor": c} for n, l, c in LABEL_LAYERS],
        "probes": [{"name": n, "layer": c, "x": snap(x), "y": snap(y)}
                   for n, c, x, y in components_probes(plan, ins)],
    }


def run_components(klt_cmd: list, out_dir: Path, request: dict, stream: str, top: str) -> dict:
    for name in ("conductors", "vias", "label_layers"):
        (out_dir / f"components.{name}.json").write_text(json.dumps(request[name]) + "\n")
    cmd = [*klt_cmd, "components", stream, "--top", top,
           "--conductors", "components.conductors.json", "--vias", "components.vias.json",
           "--label-layers", "components.label_layers.json"]
    for probe in request["probes"]:
        cmd.append(f"--probe=name={probe['name']},layer={probe['layer']},x={probe['x']},y={probe['y']}")
    r = run([*cmd, "--format", "json"], cwd=out_dir, check=False)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"klt components failed (rc={r.returncode}): {r.stderr[-800:]}")
    return json.loads(r.stdout)


def rail_separation(report: dict) -> dict:
    """DR-004 item 1, read off the metal connectivity: each rail is on its own
    labelled component, and no component carries both an analog and a digital
    rail label."""
    comps = report.get("components", [])
    analog = {c["id"] for c in comps if set(c["labels"]) & set(ANALOG_RAILS)}
    digital = {c["id"] for c in comps if set(c["labels"]) & set(DIGITAL_RAILS)}
    merged = sorted(c["id"] for c in comps
                    if set(c["labels"]) & set(ANALOG_RAILS) and set(c["labels"]) & set(DIGITAL_RAILS))
    by_rail = {rail: sorted(c["id"] for c in comps if rail in c["labels"]) for rail in RAILS}
    return {"method": "klt components over the li1/met1..met5 stack: the components carrying "
                      "vdda/vssa and those carrying VDDD/VSSD must be disjoint, and every rail "
                      "must be found",
            "rail_components": by_rail,
            "analog_components": sorted(analog),
            "digital_components": sorted(digital),
            "merged_components": merged,
            "pass": all(by_rail.values()) and not merged and not analog & digital}


def crossing(report: dict) -> dict:
    """The crossings, read off the same connectivity: each is one conductor
    from the modulator's pad to the decimator's pin, the three nets are three
    different components, and the shield is the ``vssa`` pin's component."""
    ids = {p["name"]: (p["component_id"] if p.get("found") else None) for p in report.get("probes", [])}
    labels = {c["id"]: sorted(c["labels"]) for c in report.get("components", [])}
    shield = ids.get("vssa_pin")
    checks = {
        "bs_is_one_conductor": ids.get("bs_modulator_pad") is not None
        and ids.get("bs_modulator_pad") == ids.get("bs_run") == ids.get("bs_decimator_pin"),
        "clk_is_one_conductor": ids.get("clk_modulator_pad") is not None
        and ids.get("clk_modulator_pad") == ids.get("clk_run") == ids.get("clk_decimator_pin"),
        "shield_is_the_vssa_component": shield is not None
        and all(ids.get(k) == shield for k in ("shield_tie", "shield_west_wall", "shield_east_wall",
                                               "shield_plane")),
        "three_distinct_nets": len({ids.get("bs_run"), ids.get("clk_run"), shield}) == 3
        and None not in {ids.get("bs_run"), ids.get("clk_run"), shield},
    }
    named = {name: {"component_id": ids.get(name), "labels": labels.get(ids.get(name), [])}
             for name in ("bs_run", "clk_run", "shield_plane")}
    checks["bs_component_joins_bs_and_din"] = {BS, DIN} <= set(named["bs_run"]["labels"])
    checks["clk_component_joins_both_clk_labels"] = "clk" in named["clk_run"]["labels"]
    return {"method": "klt components --probe at both ends and the middle of each crossing, at "
                      "the shield's tie, walls and plane, and at each rail's labelled pin: probes "
                      "share a component_id exactly when their metal is joined",
            "probes": named,
            "checks": checks,
            "pass": all(checks.values())}


def grade_components(report: dict) -> dict:
    rails = rail_separation(report)
    cross = crossing(report)
    return {"pass": rails["pass"] and cross["pass"], "rail_separation": rails, "crossing": cross}


def components_excerpt(report: dict, request: dict, stream: str) -> dict:
    """The committed ``klt components`` output: its request echo and probes
    verbatim, ``component_count`` of the whole run, and only the components
    the grade reads (those carrying a rail label and those the probes name)."""
    named = {p.get("component_id") for p in report.get("probes", [])}
    comps = [c for c in report.get("components", [])
             if set(c["labels"]) & set(RAILS) or c["id"] in named]
    return {"schema_version": report.get("schema_version"), "command": "klt components",
            "file": stream, "top": report.get("top"), "dbu_um": report.get("dbu_um"),
            "conductors": request["conductors"], "vias": request["vias"],
            "label_layers": request["label_layers"], "region_um": report.get("region_um"),
            "component_count": report.get("component_count"),
            "components": comps, "probes": report.get("probes", []),
            "excerpt": "verbatim except that components carrying no rail label and named by no "
                       "probe are omitted; component_count is the whole run's"}


def components_evidence(klt_cmd: list, out_dir: Path, plan: dict, ins: dict) -> dict:
    request = components_request(plan, ins)
    report = run_components(klt_cmd, out_dir, request, f"{TOP_CELL}.gds", TOP_CELL)
    (out_dir / "components.raw.json").write_text(json.dumps(report, indent=1) + "\n")
    excerpt = components_excerpt(report, request, COMMITTED_STREAM)
    excerpt["grade"] = grade_components(excerpt)
    excerpt["input_sha256"] = sha256_of(out_dir / f"{TOP_CELL}.gds")
    (out_dir / COMPONENTS_NAME).write_text(json.dumps(excerpt, indent=2) + "\n")
    if not excerpt["grade"]["pass"]:
        raise RuntimeError(f"klt components: {json.dumps(excerpt['grade'])[:2500]}")
    return excerpt


def control_request(plan: dict, ins: dict) -> dict:
    """A scratch copy of the top with one deliberate bridge: the guard ring's
    li1 (vssa) up a pad stack to a met5 bar running south and west onto the
    decimator's ``VSSD`` strap."""
    origin = plan["decimator"]["origin"]
    south, east = plan["modulator"]["outline"][1], plan["modulator"]["outline"][2]
    ring_x = plan["pads"][CLK]["met4_x"][1]
    tx, ty = snap(max(ring_x + TIE_CLEAR_UM + W_UM + TIE_PAD_UM, east - 2.5)), round(south + 1.125, 3)
    vssd_x, vssd_y = place(origin, *ins["decimator"]["VSSD"])
    strap = next(b for b in ins["decimator"]["straps"]
                 if contains([origin[0] - b[2], origin[1] + b[1], origin[0] - b[0], origin[1] + b[3]], vssd_x, vssd_y))
    placed = [origin[0] - strap[2], origin[1] + strap[1], origin[0] - strap[0], origin[1] + strap[3]]
    d = Drawing()
    for layer, side in ((L_MCON, MCON_UM), (L_MET1, TIE_PAD_UM), (L_VIA, VIA_UM),
                        (L_MET2, TIE_MET2_UM), (L_VIA2, VIA2_UM), (L_MET3, W_UM),
                        (L_VIA3, VIA3_UM), (L_MET4, 1.2)):
        d.centred("bridge", layer, tx, ty, side, side)
    d.centred("bridge", L_VIA4, tx, ty, 0.8, 0.8)
    bar = 1.6
    d.rect("bridge", L_MET5, tx - bar / 2, vssd_y - bar / 2, tx + bar / 2, ty + bar / 2)
    d.rect("bridge", L_MET5, placed[2] - 2 * bar, vssd_y - bar / 2, tx + bar / 2, vssd_y + bar / 2)
    d.centred("bridge", L_VIA4, tx, vssd_y, 0.8, 0.8)
    return {"drawing": d, "pad": [tx, ty], "strap": placed}


def negative_control_evidence(klt_cmd: list, out_dir: Path, plan: dict, ins: dict,
                              request: dict) -> dict:
    """Prove the rail grade discriminates: with the bridge drawn, the same
    ``klt components`` run must put ``vssa`` and ``VSSD`` on one component and
    the grade must fail."""
    control_dir = out_dir / "negative-control"
    control_dir.mkdir()
    bridge = control_request(plan, ins)
    (control_dir / "draw.request.json").write_text(json.dumps(bridge["drawing"].params(), indent=1) + "\n")
    r = run([*klt_cmd, "draw", "--params", "draw.request.json", "--cell-name", "BRIDGE",
             "-o", "bridge.gds", "--format", "json"], cwd=control_dir)
    (control_dir / "draw.json").write_text(r.stdout)
    top = f"{TOP_CELL}_bridged"
    compose_req = {"schema": "klt.gen_compose.request/1", "pdk": {"variant": PDK_VARIANT},
                   "blocks": [{"id": "top", "cell": {"gds_path": rel(out_dir / f"{TOP_CELL}.gds", control_dir),
                                                     "cell_name": TOP_CELL}},
                              {"id": "bridge", "generator_report": "draw.json"}],
                   "placement": {"strategy": "explicit", "order": ["top", "bridge"],
                                 "origins_um": {"top": {"x": 0.0, "y": 0.0}, "bridge": {"x": 0.0, "y": 0.0}}},
                   "connectivity": [],
                   "options": {"cell_name": top, "output": f"{top}.gds"}}
    (control_dir / "compose.request.json").write_text(json.dumps(compose_req, indent=2) + "\n")
    run([*klt_cmd, "gen-compose", "compose.request.json", "--format", "json"], cwd=control_dir)
    report = run_components(klt_cmd, control_dir, request, f"{top}.gds", top)
    (control_dir / "components.raw.json").write_text(json.dumps(report, indent=1) + "\n")
    excerpt = components_excerpt(report, request, f"scratch {top}.gds: the top plus the bridge")
    rails = rail_separation(excerpt)
    probes = {p["name"]: p.get("component_id") for p in excerpt["probes"]}
    bridged = probes.get("vssa_pin") is not None and probes.get("vssa_pin") == probes.get("VSSD_strap")
    excerpt["bridge"] = {"pad_um": bridge["pad"], "strap_um": bridge["strap"],
                         "expected": "rail_separation fails: vssa and VSSD share a component"}
    excerpt["grade"] = {"rail_separation": rails,
                        "control_detected_the_bridge": bridged and not rails["pass"], "pass": True}
    excerpt["input_sha256"] = sha256_of(out_dir / f"{TOP_CELL}.gds")
    (out_dir / CONTROL_NAME).write_text(json.dumps(excerpt, indent=2) + "\n")
    if not bridged or rails["pass"]:
        raise RuntimeError("the negative control did not bridge vssa to VSSD: the rail grade "
                           "proves nothing until it does")
    return excerpt


def r3(values) -> list:
    return [round(float(v), 3) for v in values]


def build_summary(plan: dict, ins: dict, tool: dict, placed: dict, clear: dict) -> dict:
    """What the README and the decision record quote: the placement, the
    separation, each crossing's layers and length, the shield, the ports."""
    mod, dec = plan["modulator"], plan["decimator"]
    outline = [min(mod["outline"][0], dec["die"][0]), min(mod["outline"][1], dec["die"][1]),
               max(mod["outline"][2], dec["die"][2]), max(mod["outline"][3], dec["die"][3])]
    crossings = {}
    for net, pin in ((BS, DIN), (CLK, CLK)):
        pad, (px, py) = plan["pads"][net]["xy"], plan["pins"][pin]
        run = pad[1] - py
        landing = pad[0] - px
        crossings[net] = {
            "from": {"block": "modulator", "pin": net, "at_um": pad},
            "to": {"block": "decimator", "pin": pin, "at_um": [px, py]},
            "layers": {"run": "met4 (71/20)", "via": "via3 (70/44)", "landing": "met3 (70/20)"},
            "width_um": W_UM,
            "run_um": round(run, 3), "landing_um": round(landing, 3), "length_um": round(run + landing, 3),
            "x_um": plan["pads"][net]["met4_x"],
        }
    shield = plan["shield"]
    plane_length = sum(p[3] - p[1] for p in shield["plane"])
    mod_ports = sorted(set(ins["modulator"]["ports"]) - {BS})
    dec_ports = sorted(set(ins["decimator"]["ports"]) - {DIN})
    shapes = Counter(layer for _n, layer, _b in plan["drawing"].shapes)
    return {
        "top_cell": TOP_CELL,
        "stream": COMMITTED_STREAM,
        "tool": tool,
        "pdk": PDK_VARIANT,
        "inputs": {"modulator": {"file": MODULATOR["file"], "cell": MODULATOR["cell"], "sha256": MODULATOR["sha256"]},
                   "decimator": {"file": DECIMATOR["file"], "cell": DECIMATOR["cell"], "sha256": DECIMATOR["sha256"]}},
        "placement": {"modulator": mod, "decimator": dec,
                      "instances": placed["instances"], "route_cell": placed["route_cell"]},
        "outline_um": r3(outline),
        "size_um": r3([outline[2] - outline[0], outline[3] - outline[1]]),
        "separation": {"distance_um": plan["separation_um"],
                       "analog_edge_y": mod["outline"][1], "digital_edge_y": dec["die"][3],
                       "x_um": r3(plan["separation_x_um"]),
                       "note": "untouched substrate between the modulator's outline (its guard ring's "
                               "psdm) and the decimator's die boundary; the two crossings and the "
                               "shield pass through it"},
        "crossings": crossings,
        "shield": {"net": SHIELD, "tied_at_um": shield["tie"],
                   "tie": "an mcon on the modulator guard ring's li1 south bar, at one of the ring's "
                          "own licon1 positions, up the pad stack the modulator's ring ties use",
                   "structure": {"plane": "met3 (70/20) under the bitstream", "walls": "met4 (71/20), "
                                "one each side", "joins": "via3 (70/44) arrays in both walls"},
                   "walls_um": r3([c for w in shield["walls"] for c in (w[0], shield["y"][0], w[1], shield["y"][1])]),
                   "plane_um": r3([c for p in shield["plane"] for c in p]),
                   "slot_um": r3([shield["walls"][0][0], shield["slot"][0], shield["walls"][1][1], shield["slot"][1]]),
                   "via3_count": len(shield["via3"]), "via3_pitch_um": VIA3_PITCH_UM,
                   "wall_gap_um": WALL_GAP_UM, "die_gap_um": DIE_GAP_UM,
                   "length_um": round(plane_length, 3), "wall_length_um": round(shield["y"][1] - shield["y"][0], 3)},
        "ports": {"modulator": sorted(set(ins["modulator"]["ports"])),
                  "decimator": sorted(set(ins["decimator"]["ports"])),
                  "top": sorted(set(mod_ports) | set(dec_ports))},
        "route": {"shape_count": len(plan["drawing"].shapes),
                  "shapes_per_layer": {f"{l}/{d}": n for (l, d), n in sorted(shapes.items())},
                  "clearance_check": clear},
    }


def plan_view(summary: dict) -> dict:
    """The summary without the build that produced it and the evidence bound
    to it: what a regeneration must reproduce exactly."""
    return {k: v for k, v in summary.items() if k not in ("tool", "evidence")}


def flow(klt_cmd: list, pdk_root: Path, out_dir: Path, *, evidence: bool = True,
         negative_control: bool = False, say=print, decimator=None) -> dict:
    pdk_args = ["--pdk", PDK_VARIANT, "--pdk-root", str(pdk_root)]
    out_dir.mkdir(parents=True, exist_ok=True)
    ins = read_inputs(decimator)
    plan = make_plan(ins)
    clear = check_clear(plan, ins)
    say(f"  crossing clears the placed streams ({clear['foreign_shapes_in_window']} shapes in the window)")
    compose(klt_cmd, out_dir, plan, decimator)
    placed = check_placed(out_dir, plan)
    say(f"  composed: {', '.join(placed['instances'])}")
    summary = build_summary(plan, ins, klt_pin(klt_cmd), placed, clear)
    result = {"plan": plan, "summary": summary}
    if not evidence:
        return result
    say("  klt drc over the assembled stream")
    drc = drc_evidence(klt_cmd, pdk_args, out_dir, plan)
    say(f"  drc: {drc['crossing']['deck_violations']} deck violations, "
        f"{drc['crossing']['crossing_violation_count']} the crossing's own; elsewhere "
        f"{drc['crossing']['elsewhere']}")
    say("  klt components over the li1/met1..met5 stack")
    comps = components_evidence(klt_cmd, out_dir, plan, ins)
    say(f"  components: rail separation {'PASS' if comps['grade']['rail_separation']['pass'] else 'FAIL'}, "
        f"crossings {'PASS' if comps['grade']['crossing']['pass'] else 'FAIL'}")
    control = None
    if negative_control:
        say("  klt components on the bridged copy (negative control)")
        control = negative_control_evidence(klt_cmd, out_dir, plan, ins, components_request(plan, ins))
        say("  negative control: the bridge was detected")
    stream_sha = sha256_of(out_dir / f"{TOP_CELL}.gds")
    summary["evidence"] = {"stream_sha256": stream_sha,
                           "drc": drc["crossing"], "components": comps["grade"],
                           "negative_control": control["grade"] if control is not None
                           else adopted_control(stream_sha)}
    result.update(drc=drc, components=comps, control=control)
    return result


def adopted_control(stream_sha: str):
    """The grade of a committed negative-control report that already binds to
    this stream: a regeneration without ``--negative-control`` keeps that
    report, so the summary keeps its grade too."""
    try:
        control = json.loads((HERE / CONTROL_NAME).read_text())
    except (OSError, ValueError):
        return None
    return control.get("grade") if control.get("input_sha256") == stream_sha else None


def commit(result: dict, out_dir: Path) -> None:
    """Copy the regenerated deliverables into layout/top, naming the committed
    stream where klt named its scratch file."""
    shutil.copyfile(out_dir / f"{TOP_CELL}.gds", HERE / f"{TOP_CELL}.gds")
    drc = result["drc"]
    drc["file"] = {"path": COMMITTED_STREAM, "scope": "repo"}
    (HERE / DRC_NAME).write_text(json.dumps(drc, indent=2) + "\n")
    shutil.copyfile(out_dir / COMPONENTS_NAME, HERE / COMPONENTS_NAME)
    if result["control"] is not None:
        shutil.copyfile(out_dir / CONTROL_NAME, HERE / CONTROL_NAME)
    (HERE / "assembly.json").write_text(json.dumps(result["summary"], indent=2) + "\n")


def verify_evidence(klt_cmd: list, fresh: dict, stream: Path | None = None) -> list:
    """Why the committed evidence does not bind to the committed stream; empty
    when it does."""
    problems = []
    stream_sha = sha256_of(stream or HERE / f"{TOP_CELL}.gds")
    try:
        summary = json.loads((HERE / "assembly.json").read_text())
        comps = json.loads((HERE / COMPONENTS_NAME).read_text())
    except (OSError, ValueError) as exc:
        return [f"committed evidence is unreadable: {exc}"]
    if plan_view(summary) != plan_view(fresh["summary"]):
        problems.append("assembly.json does not describe the stream the plan regenerates")
    if comps.get("input_sha256") != stream_sha or summary.get("evidence", {}).get("stream_sha256") != stream_sha:
        problems.append(f"components.report.json / assembly.json were produced from another stream "
                        f"({comps.get('input_sha256')}, {summary.get('evidence', {}).get('stream_sha256')}) "
                        f"than {COMMITTED_STREAM} ({stream_sha})")
    if not grade_components(comps)["pass"]:
        problems.append("components.report.json does not pass its own grade")
    if summary.get("evidence", {}).get("components") != grade_components(comps):
        problems.append("assembly.json's component grade is not the committed report's")
    try:
        drc = json.loads((HERE / DRC_NAME).read_text())
    except (OSError, ValueError) as exc:
        return problems + [f"{DRC_NAME} is unreadable: {exc}"]
    if drc.get("file") != {"path": COMMITTED_STREAM, "scope": "repo"}:
        problems.append(f"{DRC_NAME} does not name the committed stream")
    control_path = HERE / CONTROL_NAME
    if control_path.exists():
        control = json.loads(control_path.read_text())
        if control.get("input_sha256") != stream_sha or not control.get("grade", {}).get("control_detected_the_bridge"):
            problems.append("components.negative-control.report.json is stale or did not detect its bridge")
        if summary.get("evidence", {}).get("negative_control") != control.get("grade"):
            problems.append("assembly.json's negative-control grade is not the committed report's")
    elif summary.get("evidence", {}).get("negative_control") is not None:
        problems.append("assembly.json records a negative control whose report is not committed")
    # For a stored target the freshly reproduced bytes are the DRC input.
    # klt still checks the report's layout hash, deck and waivers.
    override = [str(stream)] if stream else []
    r = run([*klt_cmd, "drc", *override, "--check", rel(HERE / DRC_NAME, REPO)], cwd=REPO, check=False)
    if r.returncode != 0:
        problems.append(f"klt drc --check {DRC_NAME} exited {r.returncode}: "
                        f"{(r.stdout + r.stderr).strip()[-300:]}")
    return problems


def klt_version(cmd: list) -> dict:
    """``klt version --format json`` of ``cmd``: an empty dict if it answers nothing."""
    r = run([*cmd, "version", "--format", "json"], check=False)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {}


def resolve_klt(explicit: str | None, recorded: bool) -> tuple[list[str] | None, str]:
    """The klt this run uses: ``explicit`` if given; the build recorded in
    ``drc.report.json`` when ``recorded`` (a check, or a regeneration over an
    existing record), else the ``.github/klt-version`` pin on the klayout
    that build names as its own expectation (the stream writer is klayout's,
    so an unpinned resolution would write different bytes: the pin alone
    resolves 0.30.14 where klt 0.10.0 expects 0.30.13)."""
    if explicit:
        return [explicit], f"--klt {explicit}"
    if recorded:
        try:
            pin = recorded_pin(HERE)
        except PinError as exc:
            return None, f"CANNOT VERIFY -- {exc}"
        try:
            running = klt_pin(["klt"])
        except OSError:
            running = {"klt": "unknown"}
        if running.get("git_commit") == pin["git_commit"]:
            got = running.get("klayout")
            if got == pin["klayout"]:
                return ["klt"], (f"host klt matches the recorded build {pin['klt']} and klayout {got} "
                                 f"(drc.report.json provenance)")
            return None, (f"CANNOT VERIFY -- host klt matches the recorded build {pin['klt']} but "
                          f"{'runs klayout ' + got if got else 'reports no klayout version'}, not the "
                          f"recorded {pin['klayout']}: the committed bytes were written by the recorded "
                          "klayout, so a byte difference could not be attributed")
        uvx = shutil.which("uvx")
        if uvx is None:
            return None, (f"CANNOT VERIFY -- host klt {running.get('klt', 'unknown')} is not the recorded "
                          f"build {pin['klt']} and uvx is not on PATH to resolve it")
        cmd = [uvx, "--from", pin["reinstall_spec"], "--with", f"klayout=={pin['klayout']}", "klt"]
        for attempt in range(3):
            probe = run([*cmd, "version", "--format", "json"], check=False)
            if probe.returncode == 0:
                break
            time.sleep(2)
        try:
            resolved = json.loads(probe.stdout) if probe.returncode == 0 else {}
        except ValueError:
            resolved = {}
        if resolved.get("git_commit") != pin["git_commit"] or resolved.get("klayout_version") != pin["klayout"]:
            return None, (f"CANNOT VERIFY -- uvx resolved {resolved.get('version')} at commit "
                          f"{resolved.get('git_commit')} with klayout {resolved.get('klayout_version')}, "
                          f"not the recorded build {pin['klt']} / {pin['git_commit']} / {pin['klayout']}: "
                          f"{probe.stderr.strip()[-300:]}")
        return cmd, (f"host klt {running.get('klt', 'unknown')} is not the recorded build {pin['klt']} "
                     f"(drc.report.json provenance); evaluating the recorded build via uvx")
    pin = PIN_FILE.read_text().strip()
    running = klt_version(["klt"]) if shutil.which("klt") else {}
    if running.get("version") == pin and running.get("klayout_version") == running.get("klayout_version_expected"):
        return ["klt"], f"host klt is the {pin} pin on its expected klayout {running.get('klayout_version')}"
    uvx = shutil.which("uvx")
    if uvx is None:
        return None, (f"no klt matching the pin ({pin}) on its expected klayout is on PATH "
                      f"(host klt: {running.get('version', 'unknown')}, klayout {running.get('klayout_version')}) "
                      "and uvx is not available to resolve it")
    probe = run([uvx, "--from", f"klayout-tools=={pin}", "klt", "version", "--format", "json"], check=False)
    try:
        expected = json.loads(probe.stdout).get("klayout_version_expected") if probe.returncode == 0 else None
    except ValueError:
        expected = None
    if not expected:
        return None, f"the {pin} pin did not resolve through uvx or names no expected klayout: {probe.stderr.strip()[-300:]}"
    return ([uvx, "--from", f"klayout-tools=={pin}", "--with", f"klayout=={expected}", "klt"],
            f"host klt {running.get('version', 'unknown')} is not the {pin} pin; using the pin on its "
            f"expected klayout {expected} via uvx")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=f"Generate and verify layout/top/{TOP_CELL}.gds and its committed evidence; "
                    "see layout/README.md, 'Assembled top'.")
    parser.add_argument("--check", action="store_true",
                        help="regenerate into a temp dir, compare the GDS with the selected "
                             "digest at the recorded klt build, and re-bind the committed evidence "
                             "to it; write nothing. Exit 0 pass, 1 regression or stale evidence, "
                             "2 cannot verify")
    parser.add_argument("--negative-control", action="store_true",
                        help="with a regeneration: also compose a scratch copy bridging vssa to VSSD "
                             "and prove the rail grade fails on it (one more klt components run)")
    parser.add_argument("--klt", default=None,
                        help="run this klt instead of the recorded build (a check) or the "
                             ".github/klt-version pin (a regeneration)")
    parser.add_argument("--pdk-root", default="~/.ciel")
    parser.add_argument("--keep-scratch", action="store_true",
                        help="leave the scratch directory in place")
    args = parser.parse_args()
    if args.check and args.negative_control:
        parser.error("--negative-control regenerates; it is not a --check mode")
    pdk_root = Path(args.pdk_root).expanduser()
    klt_cmd, note = resolve_klt(args.klt, recorded=args.check or (HERE / DRC_NAME).exists())
    print(f"gen_adc_top.py: {note}", flush=True)
    if klt_cmd is None:
        print(f"gen_adc_top.py --check: {note}" if args.check else f"gen_adc_top.py: {note}",
              file=sys.stderr)
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="adc-top-check-" if args.check else "adc-top-gen-"))
    try:
        entries = store.selected(REPO)
        decimator = REPO / store.DIGITAL
        # A locally reproduced generator input suffices for reproduction alone.
        # Both its selected hash and the assembly's independent pin must match.
        if store.DIGITAL in entries and not (
                args.check and decimator.is_file() and sha256_of(decimator) == entries[store.DIGITAL]["sha256"]):
            decimator = tmp / "decimator.gds"
            store.fetch(REPO, entries[store.DIGITAL], decimator, store.pinned_klt(REPO))
        if not args.check:
            result = flow(klt_cmd, pdk_root, tmp, negative_control=args.negative_control, decimator=decimator)
            commit(result, tmp)
            problems = verify_evidence(klt_cmd, result)
            for line in problems:
                print(f"FAIL: {line}", file=sys.stderr)
            if problems:
                return 1
            print(f"gen_adc_top.py: wrote {TOP_CELL}.gds + evidence to {HERE} "
                  f"(deck violations {result['drc']['crossing']['deck_violations']}, "
                  f"the crossing's own {result['drc']['crossing']['crossing_violation_count']}; "
                  f"rail separation and crossings PASS)")
            return 0
        expected = store.expected(REPO, COMMITTED_STREAM, entries)
        if expected is None:
            print(f"--check: CANNOT VERIFY -- {HERE / (TOP_CELL + '.gds')} does not exist yet",
                  file=sys.stderr)
            return 2
        fresh = flow(klt_cmd, pdk_root, tmp, evidence=False, say=lambda _m: None, decimator=decimator)
        regenerated = tmp / f"{TOP_CELL}.gds"
        actual = sha256_of(regenerated)
        if expected != actual:
            print(f"gen_adc_top.py --check: FAIL -- regenerated GDS differs from {TOP_CELL}.gds under the "
                  f"recorded build (expected {expected}, fresh {actual}) -- "
                  "a generator or input regression, not a toolchain mismatch", file=sys.stderr)
            return 1
        problems = verify_evidence(klt_cmd, fresh, regenerated if COMMITTED_STREAM in entries else None)
        for line in problems:
            print(f"gen_adc_top.py --check: FAIL -- {line}", file=sys.stderr)
        if problems:
            return 1
        print(f"gen_adc_top.py --check: PASS -- regenerated GDS is byte-identical to {TOP_CELL}.gds "
              f"({regenerated.stat().st_size} bytes) and the committed evidence binds to it")
        return 0
    finally:
        if args.keep_scratch:
            print(f"scratch kept at {tmp}", file=sys.stderr)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
