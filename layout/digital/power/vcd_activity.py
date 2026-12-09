"""Per-net switching activity from a Value Change Dump, for the decimator power bench.

The bench (power_tb.v) dumps the routed netlist's own nets for seven anchor
streams in one trace. `reduce_trace` reads that trace once and returns, for each
analysis window, every traced net's toggle count and the time it spent high,
plus the two scalars OpenSTA's global activity model takes: the mean toggles per
bit per clock (`activity`) and the mean fraction of time high (`duty`).

A toggle is a 0-1 or 1-0 change of one bit between two known values, counted
wherever it happens in the window, delta-cycle glitches included. A bit that is
x or z contributes no toggle and no high time for as long as it is unknown.
"""
from __future__ import annotations

import math
import pathlib
import re

def read_header(lines) -> tuple[list[tuple[str, str, int]], list[str]]:
    """(`id`, `name`, `width`) per traced variable, and the scopes they sit in."""
    variables, scopes = [], []
    for line in lines:
        if line.startswith("$scope"):
            scopes.append(line.split()[2])
        elif line.startswith("$var"):
            _, kind, width, ident, name = line.split(None, 4)
            if kind != "wire":
                raise ValueError(f"traced variable {name!r} is a {kind}, not a wire")
            name = re.sub(r"\s+\[\d+:\d+\]$", "", name.split(" $end")[0].rstrip())
            name = name.replace("\\", "")
            variables.append((ident, name, int(width)))
        elif line.startswith("$enddefinitions"):
            return variables, scopes
    raise ValueError("trace has no $enddefinitions")


def known(value: str | None) -> bool:
    """Whether a traced value is a 0/1 bit string; None, x and z are not."""
    return value is not None and value[0] in "01"


def _bit_toggles(old: str, new: str) -> int:
    if len(old) != len(new):
        width = max(len(old), len(new))
        old, new = old.rjust(width, "0"), new.rjust(width, "0")
    return sum(1 for a, b in zip(old, new) if a != b)


def reduce_trace(path: pathlib.Path, windows: list[tuple[int, int]], clock: str = "clk"
                 ) -> list[dict]:
    """Reduce the trace at `path` to one record per (start, end) window, in trace order.

    `windows` are half-open, in the trace's own time unit, and must not overlap.
    """
    with open(path) as f:
        variables, scopes = read_header(f)
        index = {ident: n for n, (ident, _, _) in enumerate(variables)}
        clk = [n for n, (_, name, _) in enumerate(variables) if name == clock]
        if len(clk) != 1:
            raise ValueError(f"trace carries {len(clk)} variables named {clock!r}")
        clk = clk[0]
        value = [None] * len(variables)
        last = [0] * len(variables)
        toggles = [0] * len(variables)
        high = [0] * len(variables)
        unknown = [0] * len(variables)
        out = []
        w = 0
        inside = False
        clocks = 0
        t = 0
        starts = [s for s, _ in windows]
        ends = [e for _, e in windows]
        for line in f:
            c = line[0]
            if c == "#":
                t = int(line[1:])
                if w < len(windows) and inside and t >= ends[w]:
                    for n, v in enumerate(value):
                        if known(v):
                            high[n] += (ends[w] - last[n]) * (v.count("1") if len(v) > 1 else int(v == "1"))
                    out.append({"start": starts[w], "end": ends[w], "clocks": clocks,
                                "toggles": toggles, "high": high, "unknown": unknown})
                    inside = False
                    w += 1
                if w < len(windows) and not inside and t >= starts[w]:
                    inside = True
                    clocks = 0
                    value = list(value)
                    last = [t] * len(variables)
                    toggles = [0] * len(variables)
                    high = [0] * len(variables)
                    unknown = [0] * len(variables)
                continue
            if c == "$":
                continue
            if c in "bB":
                v, ident = line[1:].split(None, 1)
                if v[0] in "xzXZ":
                    v = "x"
                n = index[ident.rstrip()]
            else:
                v = c
                n = index[line[1:-1] if line[-1] == "\n" else line[1:].rstrip()]
            if inside:
                old = value[n]
                if known(old):
                    high[n] += (t - last[n]) * (old.count("1") if len(old) > 1 else int(old == "1"))
                if not (known(old) and known(v)):
                    unknown[n] += 1
                else:
                    toggles[n] += 1 if len(v) == 1 else _bit_toggles(old, v)
                if n == clk and v == "1":
                    clocks += 1
            value[n] = v
            last[n] = t
        if w < len(windows) and inside:
            raise ValueError(f"trace ends at {t}, inside window {windows[w]}")
    if len(out) != len(windows):
        raise ValueError(f"trace holds {len(out)} of {len(windows)} windows")
    return {"variables": variables, "scopes": scopes, "windows": out}


def untraced_nets(def_names: list[str], variables) -> list[str]:
    """The design's nets no traced variable covers, a vector covering its bits."""
    covered = set()
    for _, name, width in variables:
        covered.update(f"{name}[{i}]" for i in range(width)) if width > 1 else covered.add(name)
    return sorted(set(def_names) - covered)


def moments(variables, window: dict) -> dict:
    """The global activity and duty of one window, and a histogram of per-bit activity."""
    bits = sum(width for _, _, width in variables)
    window_ps = window["end"] - window["start"]
    total = sum(window["toggles"])
    histogram = {}
    never = 0
    for (_, _, width), toggles in zip(variables, window["toggles"]):
        per_clock = toggles / width / window["clocks"]
        bucket = ("0" if per_clock == 0 else
                  f"{math.floor(per_clock * 10) / 10:.1f}" if per_clock < 2 else ">1.9")

        histogram[bucket] = histogram.get(bucket, 0) + width
        never += width * (toggles == 0)
    return {"bits": bits, "nets": len(variables), "window_ps": window_ps,
            "clocks": window["clocks"], "toggles": total,
            "toggles_per_clock": total / window["clocks"],
            "activity": total / (bits * window["clocks"]),
            "duty": sum(window["high"]) / (bits * window_ps),
            "never_toggling_bits": never,
            "unknown_events": sum(window["unknown"]),
            "activity_histogram_bits": histogram}
