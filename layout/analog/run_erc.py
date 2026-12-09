#!/usr/bin/env python3
"""`klt erc` supply-spec run of the analog partition (issue #39): the ERC half
of T1 item 11 on `layout/analog/modulator.gds`.

    layout/analog/run_erc.sh                      # regenerate
    layout/analog/run_erc.sh --check              # re-hash, no analysis
    layout/analog/run_erc.sh --rerun              # --check + full re-run
    layout/analog/run_erc.sh --negative-controls  # the checks discriminate

Exit 0 when the report is a clean supply verdict or still consistent, 1 when
it is not or a control misbehaved, 2 when the pinned klt cannot be resolved,
3 a spec that no longer describes the layout or a drifted report, and
`klt erc --check`'s own codes otherwise (1 failed to verify, 2 usage).

NWELLS, REGIONS and UNLABELLED_NETS are what the committed stream holds, and
so what the controls count: its merged n-well polygons, the substrate regions
the spec asserts, and its internal nets that carry no label (the number
`extract-device-count.json` records).
"""
from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gds_shapes  # noqa: E402
from run_lvs import CannotVerify, pinned_klt  # noqa: E402

SPEC = HERE / "erc_request.json"
REPORT = HERE / "erc-modulator.report.json"
LAYOUT = HERE / "modulator.gds"
SUMMARY = HERE / "route-summary.json"
RING_CHECK = HERE / "ring-check.report.json"
TOP = "modulator"
DECK = "sky130"

NWELL_TIE = "nwell_vdda"
SUBSTRATE_TIE = "substrate_vssa"
NWELLS = 15
REGIONS = 6
UNLABELLED_NETS = 79

SHORT = "erc.supply_short"
LOST_SHORT = "erc.expected_short_missing"
UNCONNECTED = "erc.unconnected_net"
UNLABELLED = "erc.unlabelled_conductor"
TIE = "erc.missing_tie"
ROUTING = ["li1", "met1", "met2", "met3", "met4"]
WELL = (None, NWELL_TIE)
SUBSTRATE = (None, SUBSTRATE_TIE)


class Control(NamedTuple):
    """A supply spec corrupted (or, for the one positive control, extended)
    and run against the committed layout, and what `klt erc` must answer:
    the ``erc_status``, the exact findings by ``(rule, net, other_net,
    layer)``, the ``erc_coverage.skipped`` and ``inapplicable`` ids that must
    appear, whether the run names the deck, a phrase one finding's
    description must carry, the island counts named nets must resolve to, and
    the unlabelled remainder they must measure."""

    name: str
    what: str
    mutate: Callable[[dict], None]
    status: str
    findings: Mapping[tuple, int]
    skipped: Sequence[str] = ()
    inapplicable: Sequence[str] = ()
    deck: bool = True
    mention: str | None = None
    islands: Mapping[str, int] = {}
    unlabelled: Mapping[str, int] = {}


def _named(entries: list[dict], name: str) -> dict:
    found = [entry for entry in entries if entry["name"] == name]
    if len(found) != 1:
        raise RuntimeError(f"expected exactly one entry named {name!r}, found {len(found)}")
    return found[0]


def _comparator_rails(spec: dict, vdd: str | None, gnd: str | None) -> None:
    """Declare the comparator's own names for the two rails; ``None`` leaves a
    name a plain supply, otherwise it is the rail the name is declared one
    node with."""
    spec["nets"] += [{"name": "VDD", "kind": "supply", **({"same_net_as": vdd} if vdd else {})},
                     {"name": "GND", "kind": "supply", **({"same_net_as": gnd} if gnd else {})}]


def _phantom_rail(spec: dict) -> None:
    spec["nets"].append({"name": "VDDD", "kind": "supply"})


def _two_islands(spec: dict) -> None:
    _named(spec["nets"], "vdda")["islands"] = 2


def _roles_claimed(spec: dict) -> None:
    for net in spec["nets"]:
        net["roles"] = list(ROUTING)


def _tie_on_rail(tie_name: str, rail: str) -> Callable[[dict], None]:
    def mutate(spec: dict) -> None:
        _named(spec["ties"], tie_name)["net"] = rail
    return mutate


def _empty_region(spec: dict) -> None:
    _named(spec["ties"], SUBSTRATE_TIE)["well_boxes"].append([600.0, 100.0, 700.0, 200.0])


def _drop_via(spec: dict, name: str) -> None:
    """Leave one cut out of the stack: every junction it made is severed."""
    kept = [via for via in spec["vias"] if via["name"] != name]
    if len(kept) == len(spec["vias"]):
        raise RuntimeError(f"the spec declares no via named {name!r}")
    spec["vias"] = kept


def _bare_tap(spec: dict) -> None:
    del _named(spec["ties"], NWELL_TIE)["tap_is_dedicated"]


CONTROLS = (
    Control("comparator-rails-joined", "the comparator's VDD and GND declared one node "
            "with vdda and vssa",
            partial(_comparator_rails, vdd="vdda", gnd="vssa"), "clean", {},
            islands={"vdda": 1, "vssa": 1, "VDD": 1, "GND": 1}),
    Control("comparator-rails-crossed", "the comparator's VDD declared one node with vssa",
            partial(_comparator_rails, vdd="vssa", gnd="vssa"), "violations",
            {(LOST_SHORT, "VDD", "vssa", None): 1, (SHORT, "VDD", "vdda", None): 1}),
    Control("comparator-rails-undeclared", "the comparator's VDD and GND declared as "
            "supplies of their own",
            partial(_comparator_rails, vdd=None, gnd=None), "violations",
            {(SHORT, "GND", "vssa", None): 1, (SHORT, "VDD", "vdda", None): 1}),
    Control("phantom-digital-rail", "VDDD declared as a supply of this block",
            _phantom_rail, "violations",
            {(UNCONNECTED, "VDDD", None, None): 1}),
    Control("island-count", "vdda declared as two islands",
            _two_islands, "violations",
            {(UNCONNECTED, "vdda", None, None): 1}),
    Control("nwell-on-vssa", "the n-well tie asked for vssa",
            _tie_on_rail(NWELL_TIE, "vssa"), "violations",
            {(TIE, "vssa", *WELL): NWELLS}),
    Control("substrate-on-vdda", "the substrate tie asked for vdda",
            _tie_on_rail(SUBSTRATE_TIE, "vdda"), "violations",
            {(TIE, "vdda", *SUBSTRATE): REGIONS}),
    Control("empty-substrate-region", "a substrate region asserted east of the ring",
            _empty_region, "violations",
            {(TIE, "vssa", *SUBSTRATE): 1}, mention="tap contact drawn inside it"),
    Control("trunk-cut", "via3 left out of the stackup: every met4 trunk severed",
            partial(_drop_via, name="via3"), "violations",
            {(UNCONNECTED, "vdda", None, None): 1, (UNCONNECTED, "vssa", None, None): 1,
             (TIE, "vdda", *WELL): 1, (TIE, "vssa", *SUBSTRATE): 1}),
    Control("rail-cut", "mcon left out: rails and taps cut off the labels",
            partial(_drop_via, name="mcon"), "violations",
            {(TIE, "vdda", *WELL): NWELLS, (TIE, "vssa", *SUBSTRATE): REGIONS}),
    Control("roles-claimed", "vdda and vssa made to own every routing layer",
            _roles_claimed, "violations",
            {(UNLABELLED, "vdda", None, "met3"): 1, (UNLABELLED, "vssa", None, "met3"): 1},
            unlabelled={"vdda": UNLABELLED_NETS, "vssa": UNLABELLED_NETS}),
    Control("bare-tap", "tap_is_dedicated withheld from the n-well tie",
            _bare_tap, "clean_partial", {}, skipped=(f'erc.missing_tie:["{NWELL_TIE}"]',)),
    Control("no-deck", "run without --deck sky130", lambda spec: None, "clean", {},
            inapplicable=(SHORT,), deck=False),
)


def substrate_regions(summary: Mapping, ring_width: float) -> list[list[float]]:
    """The boxes the substrate tie asserts, in micrometres: each placed cell's
    extent, then the four bars of the guard ring's tap loop."""
    boxes = [[cell["bbox_um"][k] for k in ("x0", "y0", "x1", "y1")]
             for cell in summary["cells"].values()]
    taps = summary["guard_ring"]["taps_um"]
    x0, x1 = taps["TAP_W"][0] - ring_width / 2, taps["TAP_E"][0] + ring_width / 2
    y0, y1 = taps["TAP_S"][1] - ring_width / 2, taps["TAP_N"][1] + ring_width / 2
    return boxes + [[x0, y0, x0 + ring_width, y1], [x1 - ring_width, y0, x1, y1],
                    [x0, y1 - ring_width, x1, y1], [x0, y0, x1, y0 + ring_width]]


def declared_layers(spec: Mapping) -> set[tuple[int, int]]:
    """Every ``<layer>/<datatype>`` the spec names, as ``(layer, datatype)``."""
    named = []
    for entry in spec.get("stackup", []):
        named += [entry.get("layer"), entry.get("label_layer"), entry.get("active_layer")]
    named += [entry.get("layer") for entry in spec.get("vias", [])]
    for tie in spec.get("ties", []):
        named += [tie.get("well_layer"), tie.get("tap_layer")]
        named += list(tie.get("tap_requires") or []) + list(tie.get("tap_excludes") or [])
    return {tuple(int(part) for part in value.split("/")) for value in named if value}


def spec_drift(spec_path: Path = SPEC, summary_path: Path = SUMMARY,
               ring_check_path: Path = RING_CHECK, layout_path: Path = LAYOUT) -> list[str]:
    """How the committed supply spec no longer describes the committed layout:
    a layer it names that the stream does not draw, a net it declares that
    the stream does not label, or substrate regions that are not the floorplan
    record's. Empty while the spec is fresh."""
    try:
        spec = json.loads(Path(spec_path).read_text())
    except (OSError, ValueError) as exc:
        return [f"{spec_path} cannot be read: {exc}"]
    layout = gds_shapes.read_layout(layout_path)
    drawn = {(layer, datatype) for layer, datatype, *_ in gds_shapes.flatten(layout, TOP)}
    labels = gds_shapes.labels(layout, TOP)
    drawn |= {(layer, datatype) for layer, datatype, *_ in labels}
    texts = {text for _, _, text, _, _ in labels}
    drift = []
    missing = sorted(f"{layer}/{datatype}"
                     for layer, datatype in declared_layers(spec) - drawn)
    if missing:
        drift.append("declared layer(s) the stream does not draw: " + ", ".join(missing))
    unlabelled = [net["name"] for net in spec.get("nets", []) if net["name"] not in texts]
    if unlabelled:
        drift.append("declared net(s) the stream does not label: " + ", ".join(unlabelled))
    ring_width = json.loads(Path(ring_check_path).read_text())["guard_ring"]["params"]["ring_width_um"]
    regions = substrate_regions(json.loads(Path(summary_path).read_text()), ring_width)
    substrate = _named(spec.get("ties", []), SUBSTRATE_TIE)
    if substrate.get("well_boxes") != regions:
        drift.append(f"{SUBSTRATE_TIE}'s asserted regions are not the floorplan record's "
                     "(route-summary.json cells and ring-check.report.json guard ring)")
    return drift


def finding_counts(report: Mapping) -> dict[tuple, int]:
    """The report's findings, counted by ``(rule, net, other_net, layer)``."""
    return dict(Counter((f.get("rule"), f.get("net"), f.get("other_net"), f.get("layer"))
                        for f in report.get("erc_findings") or []))


def format_counts(counts: Mapping[tuple, int]) -> str:
    """``finding_counts`` output on one line, in a stable order."""
    return "; ".join(f"{key} x{count}" for key, count in sorted(counts.items(), key=str))


def report_problems(report: Mapping) -> list[str]:
    """Why a `klt erc` report is not the clean supply verdict item 11 cites."""
    problems = []
    status = report.get("erc_status")
    if status != "clean":
        problems.append(f"erc_status is {status!r}")
    findings = report.get("erc_findings") or []
    if findings:
        problems.append(f"{len(findings)} finding(s): " + ", ".join(sorted({f["rule"] for f in findings})))
    coverage = report.get("erc_coverage") or {}
    for key in ("skipped", "inapplicable"):
        entries = coverage.get(key) or []
        if entries:
            plural = "entry" if len(entries) == 1 else "entries"
            problems.append(f"erc_coverage.{key} names {len(entries)} {plural}")
    undeclared = coverage.get("layers_in_stream_without_declaration") or []
    if undeclared:
        problems.append("drawn conducting layers the spec does not declare: " + ", ".join(undeclared))
    for net in report.get("nets") or []:
        if net.get("matched_islands") != net.get("expected_islands"):
            problems.append(f"{net.get('name')!r} resolves to {net.get('matched_islands')} "
                            f"island(s), expected {net.get('expected_islands')}")
    return problems


def control_problems(control: Control, report: Mapping | None) -> list[str]:
    """Why a corrupted spec's report is not what its control says must come out."""
    if report is None:
        return ["no report"]
    problems = []
    status = report.get("erc_status")
    if status != control.status:
        problems.append(f"erc_status is {status!r}, expected {control.status!r}")
    got = finding_counts(report)
    if got != dict(control.findings):
        problems.append(f"findings are [{format_counts(got)}], "
                        f"expected [{format_counts(control.findings)}]")
    coverage = report.get("erc_coverage") or {}
    for key, wanted in (("skipped", control.skipped), ("inapplicable", control.inapplicable)):
        listed = {entry.get("id") for entry in coverage.get(key) or []}
        for name in wanted:
            if name not in listed:
                problems.append(f"{name} is not in erc_coverage.{key}")
    if control.mention and not any(control.mention in f.get("description", "")
                                   for f in report.get("erc_findings") or []):
        problems.append(f"no finding mentions {control.mention!r}")
    nets = {net.get("name"): net for net in report.get("nets") or []}
    for key, expected in (("matched_islands", control.islands),
                          ("unlabelled_islands", control.unlabelled)):
        for name, count in expected.items():
            got = (nets.get(name) or {}).get(key)
            if got != count:
                problems.append(f"{name!r} has {key} {got!r}, expected {count}")
    return problems


def mutated(spec: Mapping, control: Control) -> dict:
    """A deep copy of ``spec`` with the control's corruption applied."""
    corrupted = copy.deepcopy(spec)
    control.mutate(corrupted)
    return corrupted


def run_spec(klt: Sequence[str], spec: Mapping, *, deck: bool = True) -> dict | None:
    """One `klt erc` of the committed stream against ``spec``, written to a
    scratch directory: the report, or ``None`` when klt printed none."""
    with tempfile.TemporaryDirectory() as scratch:
        spec_path = Path(scratch) / "spec.json"
        spec_path.write_text(json.dumps(spec))
        cmd = [*klt, "erc", str(LAYOUT), str(spec_path), "--top", TOP,
               *(["--deck", DECK] if deck else []), "--omit-antenna-tables", "--format", "json"]
        r = subprocess.run(cmd, cwd=scratch, text=True, capture_output=True)
        sys.stderr.write(r.stderr)
        try:
            return json.loads(r.stdout)
        except ValueError:
            return None


def _spec_drift_reported() -> list[str]:
    drift = spec_drift()
    for line in drift:
        print(f"spec drift: {line}", file=sys.stderr)
    return drift


def regenerate(klt: Sequence[str]) -> int:
    """Write the report; 0 only on a clean supply verdict. The committed
    report is replaced only by a clean one, and `--check` fails on the hash of
    a stream or spec it no longer describes, so a failed run cannot leave
    green-looking evidence behind."""
    if _spec_drift_reported():
        return 3
    r = subprocess.run([*klt, "erc", LAYOUT.name, SPEC.name, "--top", TOP, "--deck", DECK,
                        "--omit-antenna-tables", "--format", "json"],
                       cwd=HERE, text=True, capture_output=True)
    sys.stderr.write(r.stderr)
    try:
        report = json.loads(r.stdout)
    except ValueError:
        print(f"run_erc.py: klt erc printed no report (exit {r.returncode}): "
              f"{r.stdout[:500]}", file=sys.stderr)
        return r.returncode or 1
    problems = report_problems(report)
    print(f"report: {REPORT.name}")
    print(f"erc_status: {report.get('erc_status')}")
    print(f"nets: {[(n.get('name'), n.get('matched_islands')) for n in report.get('nets') or []]}")
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    if problems:
        return 1
    staged = REPORT.with_name(REPORT.name + ".tmp")
    staged.write_text(r.stdout)
    staged.replace(REPORT)
    return 0


def check(klt: Sequence[str], *, rerun: bool) -> int:
    if _spec_drift_reported():
        return 3
    cmd = [*klt, "erc", "--check", REPORT.name, *(["--rerun"] if rerun else [])]
    return subprocess.run(cmd, cwd=HERE).returncode


def negative_controls(klt: Sequence[str]) -> int:
    """Fail unless every corrupted spec is judged as its control says."""
    spec = json.loads(SPEC.read_text())
    failed = 0
    for control in CONTROLS:
        report = run_spec(klt, mutated(spec, control), deck=control.deck)
        problems = control_problems(control, report)
        failed += bool(problems)
        answered = (f"{report.get('erc_status')} [{format_counts(finding_counts(report))}]"
                    if report is not None else "nothing")
        print(f"{control.name:28s} {control.what}")
        print(f"{'':28s} expected {control.status:13s} got {answered}  "
              f"{'ok' if not problems else 'FAIL'}")
        for problem in problems:
            print(f"{'':28s} {problem}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="re-hash the committed report's layout and spec and compare the "
                           "committed spec against the committed layout; write nothing")
    mode.add_argument("--rerun", action="store_true",
                      help="--check plus a full ERC re-run diffed against the committed report")
    mode.add_argument("--negative-controls", action="store_true",
                      help="run corrupted supply specs against the committed layout and fail "
                           "unless each is judged as its control says")
    parser.add_argument("--klt", default=None,
                        help="klt executable to run (default: the pinned klt)")
    args = parser.parse_args(argv)
    try:
        klt = pinned_klt(args.klt)
    except CannotVerify as exc:
        print(f"run_erc.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    if args.check or args.rerun:
        return check(klt, rerun=args.rerun)
    if args.negative_controls:
        return negative_controls(klt)
    return regenerate(klt)


if __name__ == "__main__":
    sys.exit(main())
