"""layout/analog/layout_common.py -- plumbing shared by the layout/analog
generators.

`gen_ota_fd.py` and `gen_integrator.py` grew paste-copies of the flow
scaffolding: `nm`/`snap`/`run`/`emit`, the klt build pin, the extracted
netlist parsers, the `klt gen` block runner (issue #335), and then the
geometry vocabulary and router core themselves
(`Rect`/`RouteError`/`Anchor` and eleven `Router` methods, issue #182).  The
copies had already drifted -- the two extract parsers picked an X-line's model
token with two different predicates, so the two cells' device-count evidence
(`extract-device-count.json`) was not guaranteed to be computed the same way,
and the `_ok` same-net comment survived in only one copy.  One module,
imported by both, is the fix, and the generated-layout flow (#121 clkgen, #122
the assembled top) imports it instead of pasting a third copy.

Import pattern: each generator inserts its parent directory on `sys.path`
(the `sim/` benches do the same for `settling_common`), so
`python3 layout/analog/<cell>/gen_<cell>.py` works from any working
directory, including under `python3 -I`.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

# --- units and PDK pin (mirrors sim/pdk.json) ---------------------------------
DBU = 1000
GRID_UM = 0.005          # manufacturing grid (*.ongrid.1)
PDK_VARIANT = "sky130A"
PDK_ROOT_DEFAULT = "~/.ciel"


def nm(value_um: float) -> int:
    return int(round(value_um * DBU))


def snap(value_um: float) -> float:
    """Round onto the PDK manufacturing grid (*.ongrid.1)."""
    return round(round(value_um / GRID_UM) * GRID_UM, 6)


def run(cmd: list[str], cwd: Path | None = None, check: bool = True):
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if check and result.returncode != 0:
        raise RuntimeError(
            f"command failed (rc={result.returncode}): {' '.join(cmd)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")
    return result


def emit(out_dir: Path, cell_dir: Path, top_cell: str) -> None:
    """Copy a flow scratch directory's deliverables into the cell directory."""
    shutil.copyfile(out_dir / f"{top_cell}.gds", cell_dir / f"{top_cell}.gds")
    for name in ("extract-device-count.json", "drc.report.json"):
        shutil.copyfile(out_dir / name, cell_dir / name)
    shutil.copyfile(out_dir / "route.summary.json", cell_dir / "route-summary.json")


def assert_drc_clean(drc: dict, report_path: str) -> None:
    """Raise unless `klt drc` reported a clean verdict.

    `klt drc` already exits 3 on violations; the call site passes
    ``check=False`` to capture stdout, so the verdict has to be re-read here
    or it is lost.  Only an explicit ``clean`` with zero violations passes:
    ``coverage_unknown`` (exit 4 -- the deck resolved no marker layer for a
    family) is an unverified DRC, not a pass, and ``clean_partial`` arises
    only from ``--rules`` subsetting, which this generator never passes.  A
    report with no verdict at all (klt wrote nothing to stdout) has neither
    field and fails the same way.
    """
    status = drc.get("status")
    violations = drc.get("violation_count")
    if status == "clean" and violations == 0:
        return
    rules = ", ".join(f"{rule}={count}"
                      for rule, count
                      in sorted((drc.get("rule_counts") or {}).items())) \
        or "none reported"
    raise RuntimeError(
        f"klt drc status={status!r} violations={violations!r} "
        f"(expected 'clean'/0): {rules}. Report written to {report_path} "
        "before this raise; the flow aborts and nothing is emitted.")


def gen_blocks(klt_cmd: list[str], pdk_args: list[str], out_dir: Path,
               blocks: list[tuple[str, str, str, dict]]) -> dict[str, dict]:
    """Run one `klt gen` call per block and file each JSON report.

    Each block is ``(block_id, generator, cell_name, params)`` in the order
    the calls must happen.  The caller owns both the order (the OTA lists
    its floorplan row order, the integrator sorts ids) and the cell name
    (the OTA names each block explicitly, the integrator uppercases the
    id) -- the runner sorts nothing and uppercases nothing, so each cell's
    call sequence is whatever it passes.  Issue #335 moved this in from the
    OTA generator: the integrator's device-geometry and guard-ring loops
    were paste-copies of the same run/parse/raise/write sequence, so a
    change to the `klt gen` command or the report contract needed three
    edits.
    """
    reports: dict[str, dict] = {}
    for block_id, generator, cell_name, params in blocks:
        r = run([*klt_cmd, "gen", generator, "--params", json.dumps(params, sort_keys=True)]
                + pdk_args + ["--cell-name", cell_name, "-o", f"{block_id}.gds",
                              "--format", "json"], cwd=out_dir)
        report = json.loads(r.stdout)
        if report.get("error"):
            raise RuntimeError(f"klt gen {block_id}: {report['error']}")
        (out_dir / f"{block_id}.json").write_text(r.stdout)
        reports[block_id] = report
    return reports


def klt_pin(klt_cmd: list[str]) -> dict:
    """The exact klt build, recorded with the evidence.

    The stream is byte-reproducible at *this* build: a generator change
    upstream moves geometry, so `--check` is an assertion about one klt, and
    the reader has to be told which one.
    """
    r = run([*klt_cmd, "version", "--format", "json"], check=False)
    try:
        d = json.loads(r.stdout)
    except Exception:
        return {"klt": "unknown"}
    return {
        "klt": d.get("version"),
        "git_commit": d.get("git_commit"),
        "reinstall_spec": d.get("reinstall_spec"),
        "klayout": d.get("klayout_version"),
    }


class PinError(RuntimeError):
    """`--check` cannot name the klt build it must assert against."""


def recorded_pin(cell_dir: Path) -> dict:
    """The klt pin recorded in this cell's committed DRC evidence.

    `--check` asserts byte-reproducibility of the stream at one klt build
    *and* one klayout version (the stream writer is klayout's); both are
    read back from `drc.report.json` -> `provenance`
    (`klt_version` / `klt_git_commit` / `klt_reinstall_spec` /
    `klayout_version`) instead of being taken on faith from whatever `klt`
    is on PATH.  A missing or unreadable pin is a hard error: a gate that
    cannot name the build it asserts against must never pass.
    """
    path = cell_dir / "drc.report.json"
    if not path.exists():
        raise PinError(f"{path} does not exist -- no recorded klt pin")
    try:
        prov = json.loads(path.read_text()).get("provenance") or {}
    except Exception as exc:
        raise PinError(f"{path} is unreadable: {exc}") from exc
    missing = [k for k in ("klt_version", "klt_git_commit",
                           "klt_reinstall_spec", "klayout_version")
               if not prov.get(k)]
    if missing:
        raise PinError(f"{path}: provenance lacks {', '.join(missing)}")
    return {"klt": prov["klt_version"],
            "git_commit": prov["klt_git_commit"],
            "reinstall_spec": prov["klt_reinstall_spec"],
            "klayout": prov["klayout_version"]}


# --- the --check CLI driver (issue #258) ---------------------------------------
def run_cli(prog: str, cell_dir: Path, top_cell: str, flow_fn,
            pdk_root_default: str = PDK_ROOT_DEFAULT) -> int:
    """The `--check` / CLI driver every cell generator shares.

    Both `gen_ota_fd.py` and `gen_integrator.py` used to paste this ~145-line
    `main` (issue #258; #176 had consolidated the rest of the plumbing but
    left `main` "optionally parameterise" undone).  The argparse flags, the
    exit-code contract (0 pass / 1 geometry regression / 2 cannot verify),
    the klt-pin resolution and the klayout-version check are the same logic
    once, here; the "CANNOT VERIFY" branches carry the #172/#186 fixes, so a
    change to the check gate now lands in one place.

    `flow_fn` is the cell's `flow(klt_cmd, pdk_root, out_dir, ...)`.  A
    generator whose flow takes a further argument (the integrator's own
    ``cell_dir``) binds it itself, with ``functools.partial``; the driver
    calls it as ``flow_fn(klt_cmd, pdk_root, scratch, verbose=False)`` under
    ``--check`` and ``flow_fn([klt], pdk_root, cell_dir / "_gen")`` when
    generating.  ``prog`` is the message prefix (``gen_<cell>.py --check:
    ...``) and ``top_cell`` names the committed stream; the scratch prefix
    is ``<top_cell with _ as ->-check-`` (the two prefixes in service today,
    ``integrator-check-`` / ``ota-fd-check-``, follow that rule).
    """
    parser = argparse.ArgumentParser(
        description=f"Generate and verify layout/analog/{cell_dir.name}/"
                    f"{top_cell}.gds and its committed evidence; see this "
                    "directory's README.md.")
    parser.add_argument("--check", action="store_true",
                        help="regenerate into a temp dir and byte-compare the "
                             "GDS against the committed stream, evaluated at "
                             "the klt build and klayout version recorded in "
                             "drc.report.json; write nothing. Exit 0 pass, "
                             "1 geometry regression, 2 cannot verify")
    parser.add_argument("--klt", default="klt")
    parser.add_argument("--pdk-root", default=pdk_root_default)
    parser.add_argument("--keep-scratch", action="store_true",
                        help="with --check, leave the scratch directory in place")
    args = parser.parse_args()

    pdk_root = Path(args.pdk_root).expanduser()

    if args.check:
        committed = cell_dir / f"{top_cell}.gds"
        if not committed.exists():
            print(f"--check: CANNOT VERIFY -- {committed} does not exist yet",
                  file=sys.stderr)
            return 2
        try:
            pin = recorded_pin(cell_dir)
        except PinError as exc:
            print(f"{prog} --check: CANNOT VERIFY -- {exc}",
                  file=sys.stderr)
            return 2
        try:
            running = klt_pin([args.klt])
        except OSError:
            running = {"klt": "unknown"}
        if running.get("git_commit") == pin["git_commit"]:
            got_layout = running.get("klayout")
            if got_layout != pin["klayout"]:
                saw = (f"runs klayout {got_layout}, not the recorded "
                       f"{pin['klayout']}" if got_layout else
                       "does not report a klayout version, so the recorded "
                       f"one ({pin['klayout']}) cannot be checked")
                print(f"{prog} --check: CANNOT VERIFY -- host klt "
                      f"matches the recorded build {pin['klt']} but {saw} "
                      "(drc.report.json provenance); the committed bytes "
                      "were written by the recorded klayout, so a byte "
                      "difference could not be attributed. Run under the "
                      "recorded environment: "
                      f'uvx --from "{pin["reinstall_spec"]}" '
                      f'--with "klayout=={pin["klayout"]}" klt ...',
                      file=sys.stderr)
                return 2
            klt_cmd = [args.klt]
            print(f"{prog} --check: host klt matches the recorded "
                  f"build {pin['klt']} and klayout {got_layout} "
                  "(drc.report.json provenance); byte-comparing directly",
                  flush=True)
        else:
            uvx = shutil.which("uvx")
            if uvx is None:
                print(f"{prog} --check: CANNOT VERIFY -- host klt "
                      f"{running.get('klt', 'unknown')} is not the recorded "
                      f"build {pin['klt']} and uvx is not on PATH to resolve "
                      "it. Run under the recorded build: "
                      f'uvx --from "{pin["reinstall_spec"]}" '
                      f'--with "klayout=={pin["klayout"]}" klt ...',
                      file=sys.stderr)
                return 2
            klt_cmd = [uvx, "--from", pin["reinstall_spec"],
                       "--with", f"klayout=={pin['klayout']}", "klt"]
            print(f"{prog} --check: host klt "
                  f"{running.get('klt', 'unknown')} is not the recorded build "
                  f"{pin['klt']} (drc.report.json provenance); evaluating the "
                  "recorded build via uvx", flush=True)
            for attempt in range(3):
                probe = run([*klt_cmd, "version", "--format", "json"],
                            check=False)
                if probe.returncode == 0:
                    break
                if attempt < 2:
                    time.sleep(2)
            if probe.returncode != 0:
                print(f"{prog} --check: CANNOT VERIFY -- the "
                      f"recorded build did not resolve ({' '.join(klt_cmd)}): "
                      f"{probe.stderr.strip()[-300:]}", file=sys.stderr)
                return 2
            try:
                resolved = json.loads(probe.stdout)
            except Exception:
                resolved = {}
            if resolved.get("git_commit") != pin["git_commit"]:
                print(f"{prog} --check: CANNOT VERIFY -- "
                      f"uvx-resolved klt commit {resolved.get('git_commit')} "
                      f"is not the recorded pin {pin['git_commit']}",
                      file=sys.stderr)
                return 2
            got_layout = resolved.get("klayout_version")
            if got_layout != pin["klayout"]:
                print(f"{prog} --check: CANNOT VERIFY -- the "
                      "pinned resolution resolved with klayout "
                      f"{got_layout}, not the recorded {pin['klayout']}: "
                      "the uvx invocation already carries "
                      f'--with "klayout=={pin["klayout"]}", so the pin was '
                      "not honoured (a stale cached environment, or the "
                      "recorded release being yanked or unavailable for "
                      "this platform). The committed bytes were written by "
                      "the recorded klayout, so a byte difference could not "
                      "be attributed. Diagnose the resolution: "
                      f'uvx --from "{pin["reinstall_spec"]}" '
                      f'--with "klayout=={pin["klayout"]}" --refresh '
                      "klt version --format json",
                      file=sys.stderr)
                return 2
        tmp = Path(tempfile.mkdtemp(
            prefix=f"{top_cell.replace('_', '-')}-check-"))
        try:
            flow_fn(klt_cmd, pdk_root, tmp, verbose=False)
            a, b = committed.read_bytes(), (tmp / f"{top_cell}.gds").read_bytes()
            if a == b:
                print(f"{prog} --check: PASS -- regenerated GDS is "
                      f"byte-identical to {committed.name} ({len(a)} bytes; "
                      f"evaluated against recorded klt {pin['klt']})")
                return 0
            print(f"{prog} --check: FAIL -- regenerated GDS differs "
                  f"from {committed.name} under the recorded build "
                  f"{pin['klt']} (committed {len(a)} bytes, fresh {len(b)} "
                  "bytes) -- a generator or geometry regression, not a "
                  "toolchain mismatch", file=sys.stderr)
            return 1
        finally:
            if args.keep_scratch:
                print(f"scratch kept at {tmp}", file=sys.stderr)
            else:
                shutil.rmtree(tmp, ignore_errors=True)

    result = flow_fn([args.klt], pdk_root, cell_dir / "_gen")
    emit(cell_dir / "_gen", cell_dir, top_cell)
    drc = result["drc"]
    print(f"{prog}: wrote {top_cell}.gds + evidence to {cell_dir} "
          f"(drc status={drc.get('status')!r}, "
          f"violations={drc.get('violation_count')})")
    return 0


# --- extracted-netlist parsing ------------------------------------------------
def symmetric_terminals(terminals: tuple[str, ...]) -> tuple[str, ...]:
    """Normalise a device's terminal order over the terminals it is symmetric in.

    A MOSFET's source and drain are interchangeable, and a multi-finger device
    extracts with them alternating finger by finger (half the fingers come out
    D-G-S-B, half S-G-D-B).  Without this they look like two different
    devices and never combine, so a `fingers=16` tail current source would
    count as two.  Resistors and capacitors are symmetric in both terminals.
    """
    if len(terminals) == 4:          # D G S B
        d, g, src, b = terminals
        lo, hi = sorted((d, src))
        return (lo, g, hi, b)
    if len(terminals) == 3:          # A B bulk (res)
        a, b, bulk = terminals
        lo, hi = sorted((a, b))
        return (lo, hi, bulk)
    return tuple(sorted(terminals))  # 2-terminal (cap)


def _is_model_token(t: str) -> bool:
    """Does this X-line token name the extracted device's model?

    `klt extract` writes the sky130 models as `sky130_fd_pr__<name>`, and can
    emit the bare short names (`nfet`, `pfet`) for subckt-wrapped devices, so
    both forms are accepted.  This is one shared predicate on purpose: the two
    cell generators used to carry two different ones (`"sky130_fd_pr__" in t`
    vs the prefix-or-bare test), which is drift with no behavioural difference
    on the netlists they produce today but no guarantee for the next one.
    """
    return t.startswith("sky130_fd_pr__") or t in ("nfet", "pfet")


def _logical_lines(netlist_text: str) -> list[str]:
    """Fold SPICE `+` continuation lines into the line they continue.

    The semantics are `sim/settling_common.py:join_continuations` verbatim
    (the repo's documented joiner, whose docstring names this exact failure):
    a `+` line contributes its text with the `+` stripped and one space in
    front of whatever precedes it, and a `+` line with nothing before it is
    kept as it stands. Duplicated rather than imported on purpose:
    `settling_common` is `klt sim` bench plumbing (corner grids, the
    `.partials/` cache) and the layout generators import nothing from the
    sim tree.
    """
    out, cur = [], None
    for ln in netlist_text.splitlines():
        if ln.startswith("+") and cur is not None:
            cur += " " + ln[1:].strip()
        else:
            if cur is not None:
                out.append(cur)
            cur = ln
    if cur is not None:
        out.append(cur)
    return out


def _x_devices(netlist_text: str):
    """Yield `(model, terminals)` for every X-device in an extracted netlist.

    Continuation lines are folded first (`_logical_lines`), so an X-line the
    writer wrapped at any token -- the model token included -- parses as one
    logical line. Without the fold, a wrapped model token made the X-line
    fail the model scan and the `+` line fail the `X` test, silently
    dropping the device from the counts and the nets (issue #204). Both
    extract parsers iterate this one generator, so they cannot disagree
    about which lines are devices.
    """
    for line in _logical_lines(netlist_text):
        tok = line.split()
        if not tok or not tok[0].startswith("X"):
            continue
        model = next((t for t in tok if _is_model_token(t)), None)
        if model is None:
            continue
        yield model, tuple(tok[1:tok.index(model)])


def combine_parallel_devices(pairs) -> tuple[Counter, Counter, dict[tuple[str, tuple[str, ...]], int]]:
    """Count ``(model, terminals)`` devices raw, then merged like an LVS pass.

    One drawn transistor is one entry, so a ``splits=8`` leg appears as eight
    W=10 devices where the schematic declares one ``mult=8`` device, and a
    16-finger ``mos_array`` appears as 16.  Counting therefore merges devices
    sharing a model and all terminals -- what an LVS "combine parallel
    devices" pass does -- over the terminals a device is symmetric in, and
    reports the raw counts beside the merged ones so the merge is visible
    rather than silent.

    Returns ``(raw, combined, groups)``: the per-model entry count, the
    per-model count after the merge, and ``groups`` with the entry count of
    every ``(model, normalised terminals)`` group, so a caller can name the
    groups the merge folded.  The top-level assembly (issue #29) runs this
    one function over the flattened schematic as well as over the extracted
    netlist, so both sides of its device-count comparison get the same
    combine pass: flattened, the two integrators' OTAs each hold a
    diode-connected ``ibias`` device with identical terminals, and a
    combine pass folds that pair on the layout side too.
    """
    raw: Counter = Counter()
    groups: dict[tuple[str, tuple[str, ...]], int] = {}
    for model, terminals in pairs:
        raw[model] += 1
        key = (model, symmetric_terminals(tuple(terminals)))
        groups[key] = groups.get(key, 0) + 1
    combined: Counter = Counter()
    for model, _terminals in groups:
        combined[model] += 1
    return raw, combined, groups


def parse_extract_devices(netlist_text: str) -> tuple[Counter, Counter]:
    """Count extracted devices by model, merging parallel same-net devices
    (see :func:`combine_parallel_devices`, which this runs over the
    netlist's X-devices)."""
    raw, combined, _groups = combine_parallel_devices(_x_devices(netlist_text))
    return raw, combined


def extract_nets(netlist_text: str) -> list[str]:
    """Every distinct net name appearing on an extracted device terminal."""
    nets: set[str] = set()
    for _model, terminals in _x_devices(netlist_text):
        nets.update(terminals)
    return sorted(nets)


def extract_pin_names(netlist_text: str, *,
                      grouped: bool = False) -> list[str] | list[list[str]]:
    """The pin names `klt extract` reports, from its `* pin <names>` header.

    One header line per extracted pin, naming the label texts that resolved
    to it -- several, comma-joined, when more than one met1.pin label landed
    on the same net (`* pin outn,voutn`).  The default returns each header's
    name field as the extractor wrote it, sorted, so a shared pin comes back
    as one `a,b` entry; ``grouped`` splits the field into its label texts and
    returns one sorted entry per pin, sorted -- the form that keeps the
    evidence that two differently-named labels share a net.

    The three generators used to carry this as two functions and one inline
    comprehension (issue #504).
    """
    names = [line.split()[-1] for line in netlist_text.splitlines()
             if line.startswith("* pin ")]
    if grouped:
        return sorted(sorted(n.split(",")) for n in names)
    return sorted(names)


def bucket_by_family(counter: Counter,
                     families) -> tuple[dict[str, int], dict[str, int]]:
    """Sum a per-model counter onto model families, each named by its suffix.

    The extractor spells a model in full (`sky130_fd_pr__nfet_01v8`) while a
    cell's netlist table names the family (`nfet_01v8`), so a family is
    whatever model name ends with it.  Returns the per-family sums, keyed in
    ``families`` order, and the counts no family matched as a ``{model:
    count}`` dict; what the sums are compared against, and how the unmatched
    rest is spelled in the record, stays with each generator's own
    ``count_check``.  A family with no model sums to 0 rather than going
    missing, so a dropped device shows up as a count.  A model ending in two
    families counts toward both: the family table is the caller's, and an
    overlap in it is for the caller's comparison to see.

    clkgen and gen_ota_fd used to carry the loop twice (issue #504).
    """
    found: dict[str, int] = {}
    other = dict(counter)
    for family in families:
        hits = [k for k in counter if k.endswith(family)]
        found[family] = sum(counter[k] for k in hits)
        for k in hits:
            other.pop(k, None)
    return found, other


# --- shared geometry and router core (issue #182) ------------------------------
# The two cell generators carried paste-copies of these classes.  The Router
# methods below are the eleven whose bodies the two copies held identically
# (re-verified by `ast.unparse` with docstrings stripped) plus the three that
# #201 unified: `connect_met1` (the budget is per-class `COL_BUDGET`), the
# net-aware `add_shape`, and `finish_trunks` (both cells skip zero-height
# trunks; measured in #201 -- the branch never fired in the OTA cell and
# fired once in the integrator), the two #404 hoisted: `add_met1` and
# `add_met`, and the one #400 hoisted: `columns`.  The copies of those three
# differed in two rules, which the operator ruled to preserve per cell
# (#400 option `preserve`) rather than unify, so each rule is a class-level
# policy a cell sets instead of a pasted body: `TAG_METAL_BY_NET` (the
# integrator names the helpers' net to `add_shape` for `summing_node_report`
# to read back; the OTA never reads `by_net` and keeps its metal out of it)
# and `CLIP_COLUMNS` (the integrator keeps its proposal inside the routing
# boundary; the OTA takes the full pitch range).  #445 hoisted the MiM riser,
# `connect_cap`: the two copies held one candidate search, reservation and
# ordered via stack, and the operator ruled to share those mechanics and
# preserve both routing policies (option `share`), so the two decisions that
# differed -- where the run leaves the block (`cap_escape_y`) and which
# rectangles clear which plane (`cap_free`) -- are subclass overrides each
# generator states.  What else differs is a cell's own `connect_*` entry
# points, which stay overrides too.
L_MCON = (67, 44)
L_MET1 = (68, 20)
L_MET2 = (69, 20)
L_VIA = (68, 44)
MCON_UM = 0.17           # ct.1 exact size
VIA_UM = 0.15            # via.1a exact size
WIRE_UM = 0.34           # met1/met2 wire width: m1.1/m2.1 minimum is 0.14,
                         # but met1/met2 must enclose a via1 by 0.085 on
                         # two adjacent edges, so 0.15 + 2*0.085 = 0.32 is
                         # the real floor (0.34 leaves 0.16 at 0.50 pitch)
MET1_SPACE_UM = 0.14     # m1.2
TRUNK_PITCH_UM = 0.50    # x grid for met2 trunks (0.30 wire + 0.20 gap)
TRACK_PITCH_UM = 0.50    # y grid for met1 spines
BUCKET_NM = 2000         # y bucket for the met1 overlap index


class Rect:
    """An axis-aligned rectangle in integer nanometres."""

    __slots__ = ("x0", "y0", "x1", "y1")

    def __init__(self, x0: int, y0: int, x1: int, y1: int) -> None:
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1

    @classmethod
    def um(cls, x0: float, y0: float, x1: float, y1: float) -> "Rect":
        return cls(nm(min(x0, x1)), nm(min(y0, y1)), nm(max(x0, x1)), nm(max(y0, y1)))

    @classmethod
    def centred(cls, cx: float, cy: float, w: float, h: float) -> "Rect":
        return cls.um(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

    @classmethod
    def hwire(cls, xa: float, xb: float, y: float, w: float) -> "Rect":
        lo, hi = sorted((xa, xb))
        return cls.um(lo - w / 2, y - w / 2, hi + w / 2, y + w / 2)

    @classmethod
    def vwire(cls, x: float, ya: float, yb: float, w: float) -> "Rect":
        lo, hi = sorted((ya, yb))
        return cls.um(x - w / 2, lo - w / 2, x + w / 2, hi + w / 2)

    def as_um(self) -> list[float]:
        return [self.x0 / DBU, self.y0 / DBU, self.x1 / DBU, self.y1 / DBU]

    def clashes(self, other: "Rect", clearance: int) -> bool:
        return (self.x0 - clearance < other.x1 and other.x0 < self.x1 + clearance
                and self.y0 - clearance < other.y1 and other.y0 < self.y1 + clearance)


class RouteError(RuntimeError):
    """The floorplan/router could not place a wire."""


class Anchor:
    """One place a net can be reached inside one block.

    ``plane`` is how a met2 trunk gets onto it: ``met1`` for an li1 pad or an
    in-block met1 strap, ``cap3``/``cap4`` for a MiM terminal that needs a
    same-layer run out of the block first, and (in the integrator)
    ``ota`` for one of the eight landing points inside the placed OTA
    instance.  ``x0``/``x1`` bound the x where a via may land with no extra
    metal; a column outside that range costs one met1 jog.
    """

    __slots__ = ("net", "block", "plane", "y", "x0", "x1", "ports", "port_dir",
                 "block_y0", "block_y1", "pad_xs", "jog_um")

    def __init__(self, net, block, plane, y, x0, x1, ports,
                 port_dir=0, block_y0=0.0, block_y1=0.0, pad_xs=(), jog_um=0.0):
        self.net, self.block, self.plane = net, block, plane
        self.y, self.x0, self.x1 = y, x0, x1
        self.ports = ports
        self.port_dir = port_dir
        self.block_y0, self.block_y1 = block_y0, block_y1
        #: x of each li1 pad this anchor straps (a vertical met1 jog off the
        #: strap may start at any of them).
        self.pad_xs = tuple(pad_xs) if pad_xs else (x0,)
        #: how far off the strap's own y a jog may climb before it leaves the
        #: pads it is allowed to shadow.
        self.jog_um = jog_um

    @property
    def xmid(self) -> float:
        return (self.x0 + self.x1) / 2


class Router:
    """met1 horizontal + met2 vertical, one global x column per trunk.

    Every trunk owns its x column outright (``used_cols``), so two met2 runs
    can never come within one pitch of each other and no met2-met2 spacing
    search is needed; met1 is the only layer the greedy search has to keep
    clear, and met3/met4 only carry the MiM risers.

    The cell generators subclass this and state their routing rules through
    the class-level policies below (``COL_BUDGET``, ``TAG_METAL_BY_NET``,
    ``CLIP_COLUMNS``; see the section comment above) and, for the shared MiM
    riser ``connect_cap``, the two rule hooks it reads (``cap_escape_y``,
    ``cap_free``).  What else stays an override is a cell's own ``connect_*``
    methods (a cell with its own anchor kinds adds its own -- the
    integrator's OTA instance escapes).
    """

    #: how many candidate columns one ``connect_met1`` search may try before
    #: it gives up.  The OTA cell sits on a dense 0.42um S/D pad row and
    #: finds its columns sooner; the integrator straddles the placed OTA
    #: instance and needs the wider sweep.  An explicit ``col_budget``
    #: argument overrides it for one call.
    COL_BUDGET = 24

    #: whether ``add_met1``/``add_met`` name their net to ``add_shape``,
    #: which books each of their rectangles into ``by_net``, and whether
    #: ``connect_cap`` names it on its met2 landing pad.  The base and the
    #: integrator do: ``summing_node_report()`` reads the met1/met3/met4
    #: entries back.  The OTA never reads ``by_net`` and turns this off, so
    #: its helper metal stays out of the dict (#400, operator ruling
    #: ``preserve``).  The rectangle is emitted and its wire length booked
    #: either way, and a caller that names a net to ``add_shape`` itself --
    #: ``finish_trunks`` on every met2 trunk -- is tagged in every cell.
    TAG_METAL_BY_NET = True

    #: whether ``columns`` keeps only the candidates inside the routing
    #: boundary, ``x_lo - 2.0 .. x_hi + 2.0`` inclusive.  The base and the
    #: integrator do, so no met2 column crosses into the placed OTA
    #: instance; the OTA turns this off and proposes the full pitch range
    #: the ``k0``/``k1`` sweep reaches, up to one pitch past either end of
    #: the boundary.
    CLIP_COLUMNS = True

    def __init__(self, x_lo: float, x_hi: float, y_lo: float, y_hi: float) -> None:
        self.x_lo, self.x_hi, self.y_lo, self.y_hi = x_lo, x_hi, y_lo, y_hi
        self.shapes: list[tuple[tuple[int, int], Rect]] = []
        self.labels: list[tuple[tuple[int, int], str, float, float]] = []
        self.met1_index: dict[int, list[tuple[str, Rect]]] = defaultdict(list)
        self.met3: list[tuple[str, Rect]] = []
        self.met4: list[tuple[str, Rect]] = []
        self.used_cols: set[int] = set()
        self.trunk_y: dict[tuple[str, float], list[float]] = defaultdict(list)
        self.via1_y: dict[tuple[str, float], list[float]] = defaultdict(list)
        self.wire_um: dict[str, float] = defaultdict(float)
        #: Every routed rectangle, keyed by (net, layer).  ``add_shape`` tags
        #: only when a net is named: ``finish_trunks`` always names one, and
        #: the #404 ``add_met1``/``add_met`` and the #445 riser's met2 pad
        #: name one where ``TAG_METAL_BY_NET`` is set -- so the integrator's
        #: met1 runs, met2 trunks and met3/met4 risers (landing pads
        #: included) all land here, and the OTA's met2 trunks do.  Cuts
        #: (``add_mcon``, the via drops) are never tagged.
        #: The integrator reads the dict back after the fact, in
        #: ``summing_node_report()``; the OTA never reads it.
        self.by_net: dict[tuple[str, tuple[int, int]], list[Rect]] = defaultdict(list)

    # -- geometry bookkeeping -------------------------------------------------
    def add_shape(self, layer, rect: Rect, net: str | None = None) -> None:
        self.shapes.append((layer, rect))
        if net is not None:
            self.by_net[(net, layer)].append(rect)

    def add_met1(self, net: str, rects: list[Rect]) -> None:
        for rect in rects:
            for b in range(rect.y0 // BUCKET_NM, rect.y1 // BUCKET_NM + 1):
                self.met1_index[b].append((net, rect))
            self.add_shape(L_MET1, rect,
                           net if self.TAG_METAL_BY_NET else None)
            self.wire_um[net] += max(rect.x1 - rect.x0, rect.y1 - rect.y0) / DBU

    def add_met(self, layer, store, net: str, rects: list[Rect]) -> None:
        for rect in rects:
            store.append((net, rect))
            self.add_shape(layer, rect,
                           net if self.TAG_METAL_BY_NET else None)
            self.wire_um[net] += (rect.x1 - rect.x0 + rect.y1 - rect.y0) / DBU

    def add_mcon(self, x: float, y: float) -> None:
        rect = Rect.centred(x, y, MCON_UM, MCON_UM)
        self.add_shape(L_MCON, rect)

    def add_trunk_via(self, net: str, col: float, y: float) -> None:
        """Drop a met1<->met2 via1 on this net's column, and grow the trunk.

        A second via1 within a wire width of an existing *via1* would merge
        into one oversized cut (via.width.1) and breach via.space.1 -- but the
        two met1 runs that close together already overlap (see `_ok`), so the
        connection survives without it.  The comparison is deliberately
        against `via1_y` and not `trunk_y`: a MiM riser contributes a via2 at
        its own y and no met1 at all, and suppressing a via1 near it would
        leave the met1 spine with nothing to reach the trunk through.
        """
        self.trunk_y[(net, col)].append(y)
        if any(abs(y - prev) < WIRE_UM for prev in self.via1_y[(net, col)]):
            return
        self.add_shape(L_VIA, Rect.centred(col, y, VIA_UM, VIA_UM))
        self.via1_y[(net, col)].append(y)

    @staticmethod
    def _ok(rect: Rect, placed: Rect, same_net: bool, gap: int) -> bool:
        if not rect.clashes(placed, gap):
            return True
        # Same net: a real overlap merges the two into one polygon, which is
        # fine.  A near miss does not -- it leaves a notch whose own edges are
        # closer than the minimum spacing, which the deck flags exactly like a
        # two-net violation.
        return same_net and rect.clashes(placed, 0)

    @classmethod
    def _free(cls, store, net: str, rects: list[Rect], clearance: float) -> bool:
        gap = nm(clearance)
        for owner, placed in store:
            for rect in rects:
                if not cls._ok(rect, placed, owner == net, gap):
                    return False
        return True

    def met1_free(self, net: str, rects: list[Rect]) -> bool:
        gap = nm(MET1_SPACE_UM)
        for rect in rects:
            lo = (rect.y0 - gap) // BUCKET_NM
            hi = (rect.y1 + gap) // BUCKET_NM
            for b in range(lo, hi + 1):
                for owner, placed in self.met1_index.get(b, ()):
                    if not self._ok(rect, placed, owner == net, gap):
                        return False
        return True

    # -- candidate orders ------------------------------------------------------
    def neighbours_free(self, col: float) -> bool:
        return not any(nm(snap(col + d * TRUNK_PITCH_UM)) in self.used_cols
                       for d in (-1, 1))

    def reserve_column(self, col: float, neighbours: bool = False) -> None:
        self.used_cols.add(nm(col))
        if neighbours:
            self.used_cols.add(nm(snap(col - TRUNK_PITCH_UM)))
            self.used_cols.add(nm(snap(col + TRUNK_PITCH_UM)))

    def columns(self, x0: float, x1: float, pref: float):
        """Free met2 columns: those inside ``x0..x1`` first, then the rest.

        The sweep covers the routing window plus a 2.0um margin on each
        side, one ``TRUNK_PITCH_UM`` pitch at a time from ``k0`` to ``k1``;
        each band is ordered by distance from ``pref``, the lower column
        first on a tie.  ``CLIP_COLUMNS`` decides whether the pitch the
        floor/ceiling sweep reaches past either end of the margin is kept.
        Reserved columns are never proposed.
        """
        lo, hi = self.x_lo - 2.0, self.x_hi + 2.0
        k0 = int(lo // TRUNK_PITCH_UM)
        k1 = int(hi // TRUNK_PITCH_UM) + 1
        cands = [snap(k * TRUNK_PITCH_UM) for k in range(k0, k1 + 1)
                 if not self.CLIP_COLUMNS or lo <= k * TRUNK_PITCH_UM <= hi]
        cands.sort(key=lambda c: (0 if x0 - 1e-9 <= c <= x1 + 1e-9 else 1,
                                  abs(c - pref), c))
        return [c for c in cands if nm(c) not in self.used_cols]

    def tracks(self, pref: float):
        k0 = int((self.y_lo - 2.0) // TRACK_PITCH_UM)
        k1 = int((self.y_hi + 2.0) // TRACK_PITCH_UM) + 1
        cands = [snap(k * TRACK_PITCH_UM) for k in range(k0, k1 + 1)]
        cands.sort(key=lambda y: (abs(y - pref), y))
        return cands

    def jog_tracks(self, a: Anchor) -> list[float]:
        if a.jog_um <= 0:
            return [a.y]
        n = int(a.jog_um / TRACK_PITCH_UM)
        ys = {a.y}
        for i in range(1, n + 1):
            ys.add(snap(a.y + i * TRACK_PITCH_UM))
            ys.add(snap(a.y - i * TRACK_PITCH_UM))
        return sorted(ys, key=lambda y: (abs(y - a.y), y))

    # -- the ways a net reaches a block ---------------------------------------
    def connect_met1(self, a: Anchor,
                     col_budget: int | None = None, *,
                     pinned_col: float | None = None) -> tuple[float, float]:
        """Drop a met2 trunk onto this anchor.

        Cheapest first: a column that already lies inside the strap, so the
        via lands on metal that exists.  Failing that the jog climbs off the
        strap on a free met1 track (``jog_um`` bounds how far) and reaches
        sideways -- the freedom a 0.42um-wide S/D pad row needs, where every
        net sits on the strap's own y and only a different y can get past a
        neighbour's pad.

        ``pinned_col`` (#487, keyword-only) names the one column to try, in
        place of the ``columns`` proposal and the budget for this call.  It
        is still subject to the reservation and met1 checks, so a taken or
        blocked column raises rather than moving on to another; offering
        the next candidate is the caller's job.
        """
        cols = ([pinned_col] if pinned_col is not None
                else self.columns(a.x0, a.x1, a.xmid)[
                    :self.COL_BUDGET if col_budget is None else col_budget])
        for y in self.jog_tracks(a):
            for col in cols:
                if nm(col) in self.used_cols:
                    continue
                pad_x = min(a.pad_xs, key=lambda px: (abs(px - col), px))
                extra: list[Rect] = []
                if abs(y - a.y) > 1e-9:
                    extra.append(Rect.vwire(pad_x, a.y, y, WIRE_UM))
                    if abs(col - pad_x) > 1e-9:
                        extra.append(Rect.hwire(pad_x, col, y, WIRE_UM))
                elif not (a.x0 - 1e-9 <= col <= a.x1 + 1e-9):
                    extra.append(Rect.hwire(min(a.x0, col), max(a.x1, col), y,
                                            WIRE_UM))
                if extra and not self.met1_free(a.net, extra):
                    continue
                self.reserve_column(col)
                if extra:
                    self.add_met1(a.net, extra)
                self.add_trunk_via(a.net, col, y)
                return col, y
        raise RouteError(
            f"no free met2 column for {a.net} at {a.block} y={a.y}: "
            f"{len(self.used_cols)} columns already taken, "
            f"{len(cols)} free within the budget")

    def connect_cap(self, a: Anchor, *,
                    pinned_col: float | None = None) -> tuple[float, float]:
        """A MiM terminal: a same-layer run out of the block, then a via
        stack down to met2.

        One body for both cells (#445, operator ruling ``share``): the
        mechanics are here, and the two decisions that differed are each
        cell's override -- where the run leaves the block (``cap_escape_y``)
        and which rectangles must clear which plane (``cap_free``).  A
        ``cap3`` anchor rises on met3, 0.3um off ``x0`` by the port's facing;
        every other plane rises on met4 at ``x0``, which is the OTA's
        ``connect`` cap4 path, so no plane is refused.  The candidates are
        ``columns`` around the run, in its order, with both neighbours free;
        one is taken only once ``cap_free`` passes, so a rejected candidate
        leaves the field untouched.  The reservation and the stack then
        follow in one order: the run and its wires on the riser's plane, the
        landing pad on met3, via3 (met4 only), via2, and the met2 pad -- the
        one riser rectangle ``TAG_METAL_BY_NET`` governs.

        ``pinned_col`` (#487, keyword-only) names the one candidate to try,
        in place of the ``columns`` proposal for this call.  The neighbour
        and ``cap_free`` checks still apply, so a refused column raises
        rather than moving on to another; offering the next candidate is
        the caller's job.
        """
        if a.plane == "cap3":
            layer, store = L_MET3, self.met3
            x_run = snap(a.x0 + (0.3 if a.port_dir == 180 else -0.3))
        else:
            layer, store = L_MET4, self.met4
            x_run = snap(a.x0)
        y_drop = snap(self.cap_escape_y(a))
        vert = Rect.vwire(x_run, a.y, y_drop, MET34_W_UM)
        cols = ([pinned_col] if pinned_col is not None
                else self.columns(x_run - 2.0, x_run + 2.0, x_run))
        for col in cols:
            if not self.neighbours_free(col):
                continue
            horiz = Rect.hwire(x_run, col, y_drop, MET34_W_UM)
            pad = Rect.centred(col, y_drop, PAD34_UM, PAD34_UM)
            if not self.cap_free(a, layer, store, vert, horiz, pad):
                continue
            self.reserve_column(col, neighbours=True)
            self.add_met(layer, store, a.net, [vert, horiz])
            self.add_met(L_MET3, self.met3, a.net, [pad])
            if layer == L_MET4:
                self.add_shape(L_VIA3, Rect.centred(col, y_drop, VIA3_UM, VIA3_UM))
            self.add_shape(L_VIA2, Rect.centred(col, y_drop, VIA2_UM, VIA2_UM))
            self.add_shape(L_MET2, Rect.centred(col, y_drop, PAD34_UM, PAD34_UM),
                           a.net if self.TAG_METAL_BY_NET else None)
            self.trunk_y[(a.net, col)].append(y_drop)
            return col, y_drop
        raise RouteError(f"no {'met3' if layer == L_MET3 else 'met4'} riser "
                         f"for {a.net} at {a.block}")

    def cap_escape_y(self, a: Anchor) -> float:
        """The unsnapped y this cell's MiM run drops to.  Where the run
        leaves the block is the cell's rule, so the base carries none and a
        bare ``Router`` cannot route a riser."""
        raise NotImplementedError(
            "a cell's Router states where its MiM riser leaves the block")

    def cap_free(self, a: Anchor, layer, store, vert: Rect, horiz: Rect,
                 pad: Rect) -> bool:
        """Whether a riser's three rectangles clear this cell's field.  The
        cells check different rectangles against different planes, so the
        rule is the cell's and the base carries none; ``store`` is the riser
        plane's own."""
        raise NotImplementedError(
            "a cell's Router states which rectangles its MiM riser must clear")

    # -- trunk-to-trunk spine --------------------------------------------------
    def route_spine(self, net: str, ca: float, ya: float,
                    cb: float, yb: float) -> float:
        for y in self.tracks((ya + yb) / 2):
            rect = Rect.hwire(ca, cb, y, WIRE_UM)
            if not self.met1_free(net, [rect]):
                continue
            self.add_met1(net, [rect])
            self.add_trunk_via(net, ca, y)
            self.add_trunk_via(net, cb, y)
            return y
        raise RouteError(f"no free met1 track for {net} spine {ca} <-> {cb}")

    def finish_trunks(self) -> None:
        """Draw one met2 vwire per (net, column) trunk over its via span.

        A column that collected a single via y has no span to cover: the
        via's own enclosure is the whole trunk, and a degenerate
        ``WIRE_UM x WIRE_UM`` square on met2 would only sit there for DRC to
        grade.  The integrator measured one such trunk per generation (its
        router sees the placed OTA instance's escapes); the OTA cell none --
        so the skip is the shared behaviour, not a per-cell choice.
        """
        for (net, col), ys in sorted(self.trunk_y.items()):
            lo, hi = min(ys), max(ys)
            if hi - lo < 1e-9:
                continue
            rect = Rect.vwire(col, lo, hi, WIRE_UM)
            self.add_shape(L_MET2, rect, net)
            self.wire_um[net] += (hi - lo)


# --- shared anchor collection and guard-ring sizing (issue #347) ----------------
# The last two paste-copies the analog generators carried (verified identical
# at 53345ed before the move): guard-ring sizing (`ring_params` in the OTA,
# `ring_request` in the integrator) and port-to-anchor collection (a
# `collect_anchors` a side, ~160 lines total), plus the constants both
# depend on.  Each generator keeps what genuinely differs -- which rows a
# ring encloses and the ring's `add_well` flag, the block iteration order
# (floorplan order in the OTA, `sorted(blocks)` in the integrator), and the
# projection of its own port representation into placed cell-frame
# coordinates -- and passes the result to these two.
L_LI1 = (67, 20)
L_MET3 = (70, 20)
L_MET4 = (71, 20)

PAD_MARGIN_UM = 0.12     # keep an mcon this far inside its li1 pad's own edge
JOG_REACH_UM = 6.0       # how far a met1 jog may climb off a strap's own y
RING_PAD_UM = 2.0        # guard_ring clearance from the rows it encloses
RING_WIDTH_UM = 0.42     # guard_ring tap width (and its origin offset)


def ring_params(row_extents, add_well, *, pad_um=RING_PAD_UM,
                width_um=RING_WIDTH_UM) -> tuple[dict, dict[str, float]]:
    """guard_ring params + origin enclosing the given row extents.

    ``row_extents`` holds one ``(x0, y0, x1, y1)`` box per enclosed row; the
    ring's inner area is their bounding box grown by ``pad_um`` on every
    side.  ``add_well`` picks the n+-tap-in-an-nwell ring (pFET bulk to
    ``vdda``) over the p+-tap-in-substrate one (nFET bulk to ``vssa``).
    """
    x0 = min(r[0] for r in row_extents) - pad_um
    y0 = min(r[1] for r in row_extents) - pad_um
    x1 = max(r[2] for r in row_extents) + pad_um
    y1 = max(r[3] for r in row_extents) + pad_um
    params = {
        "inner_width_um": snap(x1 - x0),
        "inner_height_um": snap(y1 - y0),
        "ring_width_um": width_um,
        "contacts_per_side_ns": max(4, int((x1 - x0) / 4.0)),
        "contacts_per_side_ew": max(4, int((y1 - y0) / 4.0)),
        "add_well": add_well,
    }
    # guard_ring draws its inner area starting at (ring_width, ring_width).
    origin = {"x": snap(x0 - width_um), "y": snap(y0 - width_um)}
    return params, origin


def collect_anchors(cells):
    """Turn every cell's placed ports into anchors, one per (cell, net, pad
    row).

    ``cells`` is an ordered iterable of ``(block_id, bbox_y0, bbox_y1,
    placed_ports, port_nets)`` tuples.  The caller has already projected its
    own blocks into placed cell-frame coordinates: each port dict carries
    ``name``, ``layer`` as a ``(layer, datatype)`` tuple, ``x_um``/``y_um``,
    ``width_um`` and ``direction_deg``, and ``port_nets`` maps port name to
    net (a port it does not name is skipped).  The caller also fixes the
    iteration order -- floorplan order in the OTA, ``sorted(blocks)`` in the
    integrator -- which fixes the anchor/strap order, and therefore the
    stream.

    S/D-style li1 pads (``direction`` 0/180) are tall, so several nets share
    one pad row: each net present in a row gets its own y offset on a 0.5um
    ladder inside the pads, and every pad of that net in that row is tied by
    one horizontal met1 strap.  Gate-style pads (``direction`` 90/270) are
    0.42um square, so their y is pinned: a row holding more than one net
    there must hold exactly one pad per net, and each becomes its own
    anchor.  MiM terminals on met3/met4 become one ``cap3``/``cap4`` anchor
    per pad; a port on any other layer is a ``RouteError``.

    Returns ``(anchors, straps, mcons)``: the anchors the router connects,
    the ``(net, Rect)`` met1 straps to draw, and the ``(x, y)`` mcon cuts
    that land each strap on its pads.
    """
    anchors: list[Anchor] = []
    straps: list[tuple[str, Rect]] = []
    mcons: list[tuple[float, float]] = []
    for block_id, bb_y0, bb_y1, ports_in, nets in cells:
        # -- bucket the ports -------------------------------------------------
        flat: dict[tuple, list[tuple[str, float, float, float, int]]] = defaultdict(list)
        for p in ports_in:
            if p["name"] not in nets:
                continue
            key = (p["layer"], round(p["y_um"], 4), p["direction_deg"] in (0, 180))
            flat[key].append((p["name"], p["x_um"], p["y_um"],
                              p["width_um"], p["direction_deg"]))
        for (layer, row_y, is_sd), ports in sorted(flat.items(), key=lambda kv: str(kv[0])):
            by_net: dict[str, list] = defaultdict(list)
            for name, px, py, pw, pdir in ports:
                by_net[nets[name]].append((name, px, py, pw, pdir))
            ordered = sorted(by_net)
            if layer in (L_MET3, L_MET4):
                plane = "cap3" if layer == L_MET3 else "cap4"
                for net in ordered:
                    for name, px, py, pw, pdir in sorted(by_net[net]):
                        anchors.append(Anchor(net, block_id, plane, py, px, px,
                                              [name], pdir, bb_y0, bb_y1))
                continue
            if layer != L_LI1:
                raise RouteError(f"{block_id}: unexpected port layer {layer}")
            if is_sd:
                half = min(p[3] for p in ports) / 2 - PAD_MARGIN_UM - WIRE_UM / 2
                k = len(ordered)
                # Only a net with several pads in this row needs a horizontal
                # strap, and only a strap can cross another net's pad -- so a
                # row where every net has a single pad needs no ladder at all
                # (that is the only way a 0.42um-wide S/D pad row can work).
                spread = k > 1 and (k - 1) * TRACK_PITCH_UM / 2 <= half + 1e-9
                if not spread and any(len(by_net[n]) > 1 for n in ordered) and k > 1:
                    raise RouteError(
                        f"{block_id}: {k} nets share a {2 * (half + PAD_MARGIN_UM):.2f}um "
                        f"pad row at y={row_y} and one of them needs a strap -- "
                        "no room for a ladder")
                for i, net in enumerate(ordered):
                    off = snap((i - (k - 1) / 2) * TRACK_PITCH_UM) if spread else 0.0
                    y = snap(row_y + off)
                    xs = sorted(p[1] for p in by_net[net])
                    rect = Rect.hwire(xs[0], xs[-1], y, WIRE_UM)
                    straps.append((net, rect))
                    for x in xs:
                        mcons.append((x, y))
                    anchors.append(Anchor(net, block_id, "met1", y, xs[0], xs[-1],
                                          [p[0] for p in by_net[net]],
                                          pad_xs=xs, jog_um=JOG_REACH_UM))
            else:
                for net in ordered:
                    members = sorted(by_net[net])
                    # sorted by x, never by port name: diff_pair numbers its
                    # top row in the mirrored order, so name order would leave
                    # the row's outermost gate outside the strap (and float it)
                    xs = sorted(m[1] for m in members)
                    if len(ordered) > 1 and len(members) > 1:
                        raise RouteError(
                            f"{block_id}: gate row y={row_y} holds {len(ordered)} nets "
                            f"and net {net} has {len(members)} pads -- cannot strap")
                    rect = Rect.hwire(xs[0], xs[-1], row_y, WIRE_UM)
                    straps.append((net, rect))
                    for x in xs:
                        mcons.append((x, row_y))
                    anchors.append(Anchor(net, block_id, "met1", row_y, xs[0], xs[-1],
                                          [m[0] for m in members],
                                          pad_xs=xs, jog_um=JOG_REACH_UM))
    return anchors, straps, mcons


# --- shared MiM/via constants, net finishing, compose/DRC steps (issue #377) ----
# The last three paste-copies the two cell generators carried: the eight
# sky130 layer and MiM/via geometry constants (the integrator's header
# comment already noted "Identical to the sibling OTA generator's table"),
# the post-anchor-placement net finishing (group by net, sort each net's
# placements, route the spines, label the pin nets, finish the trunks, the
# `draw.request.json` payload), and the `compose.request.json` construction
# plus the `klt draw` + `klt gen-compose` + `klt drc` steps around it.  Each
# cell keeps what genuinely differs -- which anchors a net has and how each
# is connected (the integrator's matched-pair summing routing and OTA
# escapes, the OTA's greedy `connect`), its own `route_summary` metadata
# fields, and its own extraction evidence -- and hands the placements and
# block entries to these.
L_MET1_PIN = (68, 5)
L_VIA2 = (69, 44)
L_VIA3 = (70, 44)

# --- shared orientation maths (issue #499) --------------------------------------
#: `klt gen-compose`'s own `blocks[].orientation` point transforms, mirrored
#: here so a floorplan can reason about a placed block's bbox and ports
#: without a round trip.  Kept identical to gen_compose's
#: `_apply_orientation_um` / `_ORIENTATION_DIRECTION_MAP`;
#: `check_orientation_agrees()` asserts it for every orientation listed.
DIR_MAP = {
    "none": {0: 0, 90: 90, 180: 180, 270: 270},
    "mirror_x": {0: 180, 90: 90, 180: 0, 270: 270},
    "mirror_y": {0: 0, 90: 270, 180: 180, 270: 90},
    "rotate_180": {0: 180, 90: 270, 180: 0, 270: 90},
}


def orient_xy(x: float, y: float, orientation: str) -> tuple[float, float]:
    if orientation == "mirror_x":
        return -x, y
    if orientation == "mirror_y":
        return x, -y
    if orientation == "rotate_180":
        return -x, -y
    return x, y


def orient_bbox(bb: dict, orientation: str) -> dict:
    x0, y0 = orient_xy(bb["x0"], bb["y0"], orientation)
    x1, y1 = orient_xy(bb["x1"], bb["y1"], orientation)
    return {"x0": min(x0, x1), "y0": min(y0, y1),
            "x1": max(x0, x1), "y1": max(y0, y1)}


class PlacedBlock:
    """One placed ``blocks[]`` entry: a ``klt gen`` report, an orientation,
    an origin, and ``{port name: net}`` for the ports that are wired.

    The clkgen and integrator generators each subclass this with what their
    own floorplan needs (issue #566).  ``report`` and ``origin`` start empty
    and are filled in by the floorplan.
    """

    __slots__ = ("block_id", "orientation", "nets", "origin", "report")

    def __init__(self, block_id: str, orientation: str,
                 nets: dict[str, str]) -> None:
        self.block_id = block_id
        self.orientation = orientation
        self.nets = nets
        self.origin = {"x": 0.0, "y": 0.0}
        self.report: dict = {}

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
                "direction_deg": DIR_MAP[self.orientation][p["direction_deg"]],
            })
        return out


def check_orientation_agrees(klt_cmd: list[str], out_dir: Path,
                             report_file: str, bbox_um: dict) -> None:
    """Assert the orientation maths above matches `klt gen-compose`'s.

    A floorplan places flipped blocks by transforming their reported bbox
    rather than round-tripping through the composer, so a divergence would
    move geometry silently.  One throwaway compose of the generator report
    ``out_dir/report_file`` (whose bbox is ``bbox_um``) in every orientation
    pins them together.
    """
    orientations = list(DIR_MAP)
    step = 40.0
    request = {
        "schema": "klt.gen_compose.request/1",
        "pdk": {"variant": PDK_VARIANT},
        "blocks": [{"id": f"o{i}", "generator_report": report_file,
                    "orientation": o} for i, o in enumerate(orientations)],
        "placement": {"strategy": "explicit",
                      "order": [f"o{i}" for i in range(len(orientations))],
                      "origins_um": {f"o{i}": {"x": step * i, "y": step * i}
                                     for i in range(len(orientations))}},
        "connectivity": [],
        "options": {"cell_name": "orient_probe", "output": "orient_probe.gds"},
    }
    (out_dir / "orient.request.json").write_text(json.dumps(request, indent=2) + "\n")
    r = run([*klt_cmd, "gen-compose", "orient.request.json", "--format", "json"],
            cwd=out_dir)
    composed = json.loads(r.stdout)
    if composed.get("error"):
        raise RuntimeError(f"orientation check: {composed['error']}")
    for i, o in enumerate(orientations):
        want = orient_bbox(bbox_um, o)
        got = composed["blocks"][i]["bbox_um"]
        for axis in ("x0", "x1", "y0", "y1"):
            if abs(want[axis] + step * i - got[axis]) > 1e-6:
                raise RuntimeError(
                    f"orientation {o!r}: this script computes {want[axis]}, "
                    f"klt gen-compose placed {got[axis]}")


# --- rule-derived geometry (sky130 deck minimums plus margin) -----------------
VIA2_UM = 0.20           # via2.1a exact size
VIA3_UM = 0.20           # via3.1a exact size
MET34_W_UM = 0.60        # met3/met4 wire width: m3.1/m4.1 want 0.30, but
                         # a run narrower than its own via pad leaves a
                         # notch at the corner that m3.2/m4.2 then flag
MET34_SPACE_UM = 0.30    # m3.2/m4.2
PAD34_UM = 0.60          # met2/met3/met4 landing pad for a via2/via3
                         # (0.60^2 = 0.36um2 clears met3/met4 min area 0.24)


def group_anchors_by_net(anchors, net_order):
    """Bucket anchors by net, asserting the net table agrees both ways.

    An anchor whose net is not in ``net_order``, or a table net that
    collected no anchor at all, is a net-table/netlist disagreement the
    router must not paper over -- one would be routed under a name nothing
    else uses, the other silently left dangling -- so both raise the same
    ``RouteError`` the two generators raised separately.
    """
    by_net: dict[str, list[Anchor]] = defaultdict(list)
    for a in anchors:
        by_net[a.net].append(a)
    missing = sorted(set(by_net) - set(net_order))
    unrouted = sorted(set(net_order) - set(by_net))
    if missing or unrouted:
        raise RouteError(f"net table mismatch: not in NET_ORDER {missing}, "
                         f"no anchors {unrouted}")
    return by_net


def finish_net(router, summary, net, placed, pin_nets,
               label_planes=("met1",)):
    """Sort one net's placements, route its spines, record and label it.

    ``placed`` is the caller's ``[(col, y, anchor), ...]`` -- each cell
    connects its own anchor kinds (met1 pads, MiM risers, OTA escapes)
    before handing the placements over, so this is where the per-cell
    strategies converge.  The placements are sorted by column then y and
    consecutive ones joined by a met1 spine.  A pin net is labelled on
    ``L_MET1_PIN`` at its first anchor on one of ``label_planes``: the label
    must land on met1 that actually exists, so a net whose first anchor is
    a MiM riser (met2/met3/met4) is labelled at its first met1 anchor
    instead; the integrator also accepts its ``ota`` landings, whose via
    ladder's met1 the OTA cell itself drew.
    """
    placed = sorted(placed, key=lambda t: (t[0], t[1]))
    spines = []
    for (ca, ya, _a), (cb, yb, _b) in zip(placed, placed[1:]):
        spines.append(router.route_spine(net, ca, ya, cb, yb))
    summary[net] = {
        "anchors": [{"block": a.block, "plane": a.plane, "ports": a.ports,
                     "column_x_um": col, "y_um": y}
                    for col, y, a in placed],
        "spine_y_um": spines,
    }
    if net in pin_nets:
        on_met1 = [t for t in placed if t[2].plane in label_planes]
        if not on_met1:
            raise RouteError(f"port net {net} has no met1 anchor to label")
        col, y, _a = on_met1[0]
        router.labels.append((L_MET1_PIN, net, col, y))


def finalize_routing(router, summary, extra_shapes=()):
    """Finish the trunks, round the wire lengths, build the draw payload.

    ``extra_shapes`` are ``(layer, Rect)`` pairs drawn outside the router
    (the integrator's lvtn markers), appended after the router's own shapes
    so the payload stays stable.
    """
    router.finish_trunks()
    for net, info in summary.items():
        info["wire_length_um"] = round(router.wire_um[net], 3)
    draw_params = {
        "shapes": [{"layer": list(layer), "rect_um": rect.as_um()}
                   for layer, rect in [*router.shapes, *extra_shapes]],
        "labels": [{"layer": list(layer), "text": text, "at_um": [x, y]}
                   for layer, text, x, y in router.labels],
    }
    return draw_params


def compose_request(top_cell, blocks, order, origins,
                    pdk_variant=PDK_VARIANT):
    """The placement-only `klt.gen_compose.request/1` both generators build.

    ``blocks`` is the per-block entry list -- each cell owns its entries'
    shape: the OTA passes plain ``generator_report`` references, the
    integrator adds ``orientation`` and the placed OTA instance's ``cell``
    block.  ``order`` and ``origins`` exclude the route block, which is
    appended here after every cell block at origin (0, 0): the router drew
    its shapes in the composed cell's own frame already.
    """
    return {
        "schema": "klt.gen_compose.request/1",
        "pdk": {"variant": pdk_variant},
        "blocks": [*blocks, {"id": "route", "generator_report": "draw.json"}],
        "placement": {
            "strategy": "explicit",
            "order": [*order, "route"],
            "origins_um": {**origins, "route": {"x": 0.0, "y": 0.0}},
        },
        # No `routing` block on purpose: gen-compose is a placer here; every
        # wire is in the `route` block the cell's own router drew.
        "connectivity": [],
        "options": {"cell_name": top_cell, "output": f"{top_cell}.gds"},
    }


def draw_compose_and_drc(klt_cmd, pdk_args, out_dir, top_cell, draw_params,
                         compose_req, route_summary, say=lambda _msg: None,
                         draw_step="", drc_step=""):
    """Write the three flow documents, run the shared `klt draw` +
    `klt gen-compose` + `klt drc` steps, and return the parsed DRC report.

    The document set is the same three files in both generators:
    ``draw.request.json`` (the router's shape/label payload, indent 1),
    ``compose.request.json`` (indent 2) and ``route.summary.json``
    (indent 2).  ``klt draw``'s stdout is filed verbatim to ``draw.json``
    -- never re-serialised -- because that file is the route block's
    generator report; a compose that did not write ``<top_cell>.gds`` is a
    hard error.  ``klt drc`` runs with ``check=False`` to capture stdout,
    the parsed report is written to ``drc.report.json`` *before*
    ``assert_drc_clean`` re-reads the verdict, and the status line is said
    only after the guard passes -- a dirty report aborts the flow with the
    report already on disk.  ``draw_step``/``drc_step`` are the caller's
    progress lines, said where the two klt steps start.
    """
    if draw_step:
        say(draw_step)
    (out_dir / "draw.request.json").write_text(
        json.dumps(draw_params, indent=1) + "\n")
    (out_dir / "compose.request.json").write_text(
        json.dumps(compose_req, indent=2) + "\n")
    (out_dir / "route.summary.json").write_text(
        json.dumps(route_summary, indent=2) + "\n")
    r = run([*klt_cmd, "draw", "--params", "draw.request.json",
             "--cell-name", "ROUTE", "-o", "route.gds", "--format", "json"],
            cwd=out_dir)
    (out_dir / "draw.json").write_text(r.stdout)
    run([*klt_cmd, "gen-compose", "compose.request.json", "--format", "json"],
        cwd=out_dir)
    gds = out_dir / f"{top_cell}.gds"
    if not gds.exists():
        raise RuntimeError(f"gen-compose did not write {gds}")
    if drc_step:
        say(drc_step)
    r = run([*klt_cmd, "drc", f"{top_cell}.gds", "--deck", "sky130",
             "--top", top_cell]
            + pdk_args + ["--format", "json"], cwd=out_dir, check=False)
    drc = json.loads(r.stdout) if r.stdout.strip() else {"error": r.stderr}
    (out_dir / "drc.report.json").write_text(json.dumps(drc, indent=2) + "\n")
    assert_drc_clean(drc, str(out_dir / "drc.report.json"))
    say(f"  drc: status={drc.get('status')!r} "
        f"violations={drc.get('violation_count')}")
    return drc
