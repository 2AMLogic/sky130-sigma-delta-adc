"""layout/analog/gds_shapes.py -- read a GDSII stream's shapes and labels
without klayout.

The top-level generator (``gen_modulator.py``) wires on met3/met4 *above*
cells it places but does not own -- the integrator, the clock generator and
the vendored comparator -- so it needs two things from those streams before
it draws a wire: the met3/met4 geometry already there (obstacles its own
met3/met4 must clear), and every pin label inside them (the labels ride up
through the hierarchy into the top cell's extraction, so the expected
carried-in label set is read, not transcribed).

Neither ``klt cells`` nor ``klt layers`` lists individual shapes, and the
generators run under the system ``python3``, which has no ``klayout.db`` --
``klt`` is a subprocess to them. So this is a deliberately small reader for
the record set klt itself writes: BOUNDARY / PATH / BOX shapes, TEXT labels,
SREF / AREF instances with the GDSII transforms (reflection about the x
axis, magnification, rotation). Every shape is reduced to its bounding box
in the top cell's frame -- exact for the axis-aligned rectangles klt draws,
larger for anything else, which is the safe direction for an obstacle.

Usage::

    layout = read_layout(path)                                   # dbu + cells
    for layer, datatype, *box in flatten(layout, "integrator"):  # um, placed
        ...
    labels(layout, "integrator")    # [(layer, datatype, text, x, y)], sorted

It reads only; nothing here writes or edits a stream (the comparator import
is never edited, design/modulator/comparator/PROVENANCE.md).
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from pathlib import Path

# --- GDSII record types (stream format manual, table of record types) ---------
HEADER = 0x00
BGNLIB = 0x01
LIBNAME = 0x02
UNITS = 0x03
ENDLIB = 0x04
BGNSTR = 0x05
STRNAME = 0x06
ENDSTR = 0x07
BOUNDARY = 0x08
PATH = 0x09
SREF = 0x0A
AREF = 0x0B
TEXT = 0x0C
LAYER = 0x0D
DATATYPE = 0x0E
WIDTH = 0x0F
XY = 0x10
ENDEL = 0x11
SNAME = 0x12
COLROW = 0x13
TEXTTYPE = 0x16
STRING = 0x19
STRANS = 0x1A
MAG = 0x1B
ANGLE = 0x1C
BOX = 0x2D

#: STRANS bit 15 (0x8000): reflection about the x axis, applied before the
#: rotation.
REFLECTION = 0x8000

#: A GDS record's length field is 16 bits, so one record holds at most
#: 65535 bytes; a longer element continues in a record of the same type
#: (stream format manual, "Continued records").
_MAX_RECORD = (1 << 16) - 1

#: Deeper nesting than this is not a klt stream (three levels at most).
_MAX_DEPTH = 32


class GdsError(RuntimeError):
    """The stream is not GDSII of the shape this reader understands."""


@dataclass(frozen=True)
class Transform:
    """An affine placement: ``x' = a x + c y + tx``, ``y' = b x + d y + ty``.

    :meth:`gds` builds it from the instance fields (reflect about the x axis,
    magnify, rotate counter-clockwise about the origin, translate) with the
    trigonometry snapped on the quarter turns, so the orthogonal placements
    every klt stream uses map integers to integers exactly.
    """

    a: float = 1.0
    b: float = 0.0
    c: float = 0.0
    d: float = 1.0
    tx: float = 0.0
    ty: float = 0.0

    @classmethod
    def gds(cls, x: float, y: float, reflect: bool = False, mag: float = 1.0,
            angle: float = 0.0) -> "Transform":
        radians = math.radians(angle) % (2 * math.pi)
        turns = radians / (math.pi / 2)
        if abs(turns - round(turns)) < 1e-9:
            cos_s, sin_s = [(1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0)][int(round(turns)) % 4]
        else:
            cos_s, sin_s = math.cos(radians), math.sin(radians)
        ry = -1.0 if reflect else 1.0
        # the linear part is R(angle) . mag . diag(1, ry)
        return cls(a=cos_s * mag, b=sin_s * mag, c=-sin_s * mag * ry,
                   d=cos_s * mag * ry, tx=x, ty=y)

    def point(self, px: float, py: float) -> tuple[float, float]:
        return (self.a * px + self.c * py + self.tx, self.b * px + self.d * py + self.ty)

    def box(self, x0: float, y0: float, x1: float, y1: float) -> tuple[float, ...]:
        """The image of an axis-aligned box: the bounding box of its four
        corners -- exact whenever the transform keeps edges axis-aligned,
        larger otherwise (the safe direction for an obstacle)."""
        pts = [self.point(px, py) for px in (x0, x1) for py in (y0, y1)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def then(self, outer: "Transform") -> "Transform":
        """This placement followed by ``outer`` (an instance inside an
        instance): the linear parts multiply and the outer translation
        applies to this one's image."""
        return Transform(a=outer.a * self.a + outer.c * self.b,
                         b=outer.b * self.a + outer.d * self.b,
                         c=outer.a * self.c + outer.c * self.d,
                         d=outer.b * self.c + outer.d * self.d,
                         tx=outer.a * self.tx + outer.c * self.ty + outer.tx,
                         ty=outer.b * self.tx + outer.d * self.ty + outer.ty)


@dataclass
class Cell:
    """One structure as written: its own shapes (dbu boxes), texts and
    instances."""

    shapes: list[tuple[int, int, tuple[int, int, int, int]]] = field(default_factory=list)
    texts: list[tuple[int, int, str, int, int]] = field(default_factory=list)
    instances: list[tuple[str, Transform]] = field(default_factory=list)


@dataclass
class Layout:
    """A stream: its database unit in micrometres and its cells by name."""

    dbu_um: float
    cells: dict[str, Cell] = field(default_factory=dict)


# --- record-level parsing -------------------------------------------------------
def records(data: bytes):
    """Yield ``(record type, payload)`` for a GDSII byte stream, joining a
    record that filled the 16-bit length field with the record of the same
    type that continues it."""
    i, n = 0, len(data)
    pending_type, pending = None, bytearray()
    while i + 4 <= n:
        length, rtype, _dtype = struct.unpack(">HBB", data[i:i + 4])
        if length < 4 or i + length > n:
            raise GdsError(f"the record at byte {i} has length {length}; "
                           f"the stream is {n} bytes")
        payload = data[i + 4:i + length]
        i += length
        if pending_type is not None:
            if rtype == pending_type:
                pending += payload
                continue
            yield pending_type, bytes(pending)
            pending_type, pending = None, bytearray()
        if length == _MAX_RECORD:
            pending_type, pending = rtype, bytearray(payload)
        else:
            yield rtype, payload
    if pending_type is not None:
        yield pending_type, bytes(pending)


def _int2(payload: bytes) -> list[int]:
    if len(payload) % 2:
        raise GdsError("a 2-byte integer record has an odd length")
    return list(struct.unpack(">%dh" % (len(payload) // 2), payload))


def _int4(payload: bytes) -> list[int]:
    if len(payload) % 4:
        raise GdsError("a 4-byte integer record's length is not a multiple of 4")
    return list(struct.unpack(">%dl" % (len(payload) // 4), payload))


def real8(payload: bytes) -> float:
    """GDSII excess-64 eight-byte real: a sign bit, a 7-bit base-16 exponent
    biased by 64, and a 56-bit fraction (stream format manual, REAL_8)."""
    if len(payload) != 8:
        raise GdsError(f"a REAL_8 record is {len(payload)} bytes, not 8")
    sign = -1.0 if payload[0] & 0x80 else 1.0
    exponent = (payload[0] & 0x7F) - 64
    fraction = int.from_bytes(payload[1:], "big") / float(1 << 56)
    return sign * fraction * 16.0 ** exponent


def _name(payload: bytes) -> str:
    try:
        return payload.rstrip(b"\x00").decode("ascii")
    except UnicodeDecodeError as exc:
        raise GdsError(f"a name record is not ASCII: {exc}") from None


def read_layout(path: str | Path) -> Layout:
    """Parse a GDSII stream into its cells: shapes as dbu bounding boxes,
    texts and instances as written (nothing is flattened)."""
    layout: Layout | None = None
    cell: Cell | None = None
    kind = layer = datatype = width = 0
    points: list[int] = []
    string = ""
    reflect, mag, angle, cols, rows = False, 1.0, 0.0, 0, 0
    for rtype, payload in records(Path(path).read_bytes()):
        if rtype == UNITS:
            if len(payload) != 16:
                raise GdsError("the UNITS record is not two REAL_8 values")
            dbu_m = real8(payload[8:])
            if not dbu_m > 0:
                raise GdsError(f"UNITS names the non-positive database unit {dbu_m!r}")
            layout = Layout(dbu_um=dbu_m * 1e6)
        elif rtype == BGNSTR:
            cell = Cell()
        elif rtype == STRNAME:
            if cell is None or layout is None:
                raise GdsError("STRNAME outside a structure")
            layout.cells[_name(payload)] = cell
        elif rtype in (BOUNDARY, PATH, BOX, TEXT, SREF, AREF):
            kind, layer, datatype, width = rtype, 0, 0, 0
            points, string = [], ""
            reflect, mag, angle, cols, rows = False, 1.0, 0.0, 0, 0
        elif rtype == LAYER:
            layer = _int2(payload)[0]
        elif rtype in (DATATYPE, TEXTTYPE):
            datatype = _int2(payload)[0]
        elif rtype == WIDTH:
            width = _int4(payload)[0]
        elif rtype == XY:
            values = _int4(payload)
            if len(values) % 2:
                raise GdsError("an XY record has an odd number of coordinates")
            points = values
        elif rtype in (STRING, SNAME):
            string = _name(payload)
        elif rtype == COLROW:
            cols, rows = _int2(payload)[:2]
        elif rtype == STRANS:
            reflect = bool(_int2(payload)[0] & REFLECTION)
        elif rtype == MAG:
            mag = real8(payload)
        elif rtype == ANGLE:
            angle = real8(payload)
        elif rtype == ENDEL:
            if cell is None or layout is None:
                raise GdsError("an element outside a structure")
            if kind in (BOUNDARY, BOX):
                xs, ys = points[0::2], points[1::2]
                cell.shapes.append((layer, datatype, (min(xs), min(ys), max(xs), max(ys))))
            elif kind == PATH:
                xs, ys = points[0::2], points[1::2]
                half = width / 2.0
                cell.shapes.append((layer, datatype, (round(min(xs) - half), round(min(ys) - half),
                                                      round(max(xs) + half), round(max(ys) + half))))
            elif kind == TEXT:
                cell.texts.append((layer, datatype, string, points[0], points[1]))
            elif kind == SREF:
                cell.instances.append((string, Transform.gds(points[0], points[1], reflect, mag, angle)))
            elif kind == AREF:
                if len(points) != 6 or cols < 1 or rows < 1:
                    raise GdsError("an AREF without three XY points and a COLROW")
                # origin, the column row's far corner, the row's far corner:
                # all three in this cell's coordinates; each tile's own
                # origin is the lattice point, the cell content is transformed
                # about it (stream format manual, AREF).
                (ox, oy), (cx, cy), (rx, ry) = zip(points[0::2], points[1::2])
                for j in range(rows):
                    for i in range(cols):
                        dx = (cx - ox) * i / cols + (rx - ox) * j / rows
                        dy = (cy - oy) * i / cols + (ry - oy) * j / rows
                        cell.instances.append((string, Transform.gds(
                            ox + dx, oy + dy, reflect, mag, angle)))
            kind = 0
    if layout is None:
        raise GdsError(f"{path}: no UNITS record, so not a GDSII stream")
    return layout


def _walk(layout: Layout, top: str, transform: Transform | None):
    """Yield ``(cell, transform)`` over every placement under ``top``."""
    stack = [(top, transform or Transform(), 0)]
    while stack:
        name, xf, depth = stack.pop()
        if depth > _MAX_DEPTH:
            raise GdsError(f"the hierarchy under {top!r} nests deeper than {_MAX_DEPTH} levels")
        try:
            cell = layout.cells[name]
        except KeyError:
            raise GdsError(f"cell {name!r} is instantiated but not defined") from None
        yield cell, xf
        for child, inner in reversed(cell.instances):
            stack.append((child, inner.then(xf), depth + 1))


def flatten(layout: Layout, top: str, transform: Transform | None = None):
    """Yield ``(layer, datatype, x0, y0, x1, y1)`` for every shape under
    ``top``, placed, in micrometres: an obstacle's bounding box."""
    dbu = layout.dbu_um
    for cell, xf in _walk(layout, top, transform):
        for layer, datatype, (x0, y0, x1, y1) in cell.shapes:
            bx = xf.box(x0, y0, x1, y1)
            yield (layer, datatype, round(bx[0] * dbu, 6), round(bx[1] * dbu, 6),
                   round(bx[2] * dbu, 6), round(bx[3] * dbu, 6))


def labels(layout: Layout, top: str, transform: Transform | None = None):
    """Every text under ``top``, placed: ``(layer, datatype, text, x, y)`` in
    micrometres, sorted so a caller's expectation is order-stable."""
    dbu = layout.dbu_um
    out = []
    for cell, xf in _walk(layout, top, transform):
        for layer, datatype, text, x, y in cell.texts:
            px, py = xf.point(x, y)
            out.append((layer, datatype, text, round(px * dbu, 6), round(py * dbu, 6)))
    return sorted(out)
