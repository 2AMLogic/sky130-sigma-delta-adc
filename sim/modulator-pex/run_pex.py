#!/usr/bin/env python3
"""Post-layout verification runner for T1 item 7 (analog; issue #35).

`klt pex` over layout/analog/modulator.gds: the short full-modulator
transient re-run on the extracted netlist at the DR-002 anchor corners, beside
the same bench on the schematic and on a parasitic-free extraction, with one
schematic-vs-extracted delta per corner and measurement. See README.md.

    python3 -I sim/modulator-pex/run_pex.py --probe    # one corner, short record, local; keeps nothing
    python3 -I sim/modulator-pex/run_pex.py            # batch fleet: extract, run every leg, collect
    python3 -I sim/modulator-pex/run_pex.py --resume   # re-launch only the legs a lost shard left unrun
    python3 -I sim/modulator-pex/run_pex.py --collect  # admit the envelope a finished run left under .pex/
    python3 -I sim/modulator-pex/run_pex.py --check    # the committed report still binds; no simulation

The multi-corner run goes to the batch fleet and never falls back to a local
grid. It blocks until every leg has returned, so start it where it can run
for a few hours; a shard the fleet refuses for capacity comes back lost, and
`--resume` re-attaches the finished shards and re-launches only those. The
run is blocking on purpose: `klt pex --submit-only` (the collect-later form)
refuses the device-only leg this bench measures (`pex_async_unsupported`).

A report is written only when every admission gate in `report_problems`
passes; a corner that fails a limit is recorded as failing, never dropped.
An existing report is never overwritten, whatever `--record-name` names: the
run refuses before it launches anything, and again at the write.

Exit codes: 0 the report was written, or the committed one still binds; 1 a
refused or failed run; 2 the pinned klt or the pinned PDK cannot be resolved
here; 3 the committed report drifted (`--check`); 4 `klt pex`'s own code when
nothing could be admitted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import artifacts
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import make_request as mk  # noqa: E402
import settling_common as sc  # noqa: E402

SCRATCH = HERE / ".pex"            # gitignored: klt pex's working tree and submit manifest
REPORT = HERE / "report.json"
NETLIST = HERE / "modulator.pex.spice"
DEVICE_ONLY = NETLIST.with_name(NETLIST.stem + ".device-only.spice")   # klt's own sibling name
EXTRACT_EVIDENCE = REPO / "layout/analog/extract-device-count.json"
BASELINE = REPO / "sim/modulator-tran/report.json"
PROBE_REQUEST = HERE / "probe_request_pex.json"      # gitignored with the other benches' probe copies
KLT_PIN = (REPO / ".github/klt-version").read_text().strip()

# The scalar rows: the names of this bench's request's own measurement cards,
# in its order -- the transient bench's scalar cards with their nodes moved
# onto the DUT's ports -- so both benches' admission checks read the one
# definition in sim/modulator-tran/make_request.py.
KEYS = tuple(m["name"] for m in mk.measurements())

CORNER_RE = re.compile(r"^(?P<p>[a-z]+)/(?P<supplies>[^/]+)/(?P<t>-?\d+)C$")
STAR_RE = re.compile(r"^(?P<net>.+__t\d+)$")


def sha256(path) -> str | None:
    """Hex digest of a file's bytes, or None when it does not exist."""
    try:
        return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def read_text(path) -> str:
    return pathlib.Path(path).read_text() if pathlib.Path(path).exists() else ""


def repo_relative(path) -> str:
    """A path as the envelope spells it: repo-relative, forward slashes."""
    path = pathlib.Path(path)
    try:
        return path.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def corner_anchor(corner_id: str):
    """The DR-002 anchor a `klt sim` corner id names: (process, Vdda, temperature)."""
    m = CORNER_RE.match(corner_id)
    if m is None:
        return None
    supplies = dict(kv.split("=") for kv in m["supplies"].split("_"))
    return m["p"], float(supplies["vdda"].rstrip("V")), int(m["t"])


# --------------------------------------------------------------- extraction --
def fold(text: str) -> list[str]:
    """Non-comment cards of a SPICE file, continuation lines joined."""
    cards, buf = [], None
    for line in text.splitlines():
        if line.startswith("+") and buf is not None:
            buf += " " + line[1:].strip()
            continue
        if buf is not None:
            cards.append(buf)
            buf = None
        if not line.strip() or line.startswith("*"):
            continue
        buf = line.strip()
    if buf is not None:
        cards.append(buf)
    return cards


def subckt_header(text: str, name: str) -> list[str] | None:
    """The `.SUBCKT <name>` pin list of a netlist, in declared order."""
    cards = fold(text)
    for i, card in enumerate(cards):
        t = card.split()
        if t and t[0].lower() == ".subckt" and len(t) > 1 and t[1].lower() == name.lower():
            return t[2:]
    return None


def device_cards(text: str, star_to_net: dict[str, str] | None = None) -> list[list[str]]:
    out = []
    for card in fold(text):
        t = card.split()
        if not t or t[0][0] not in "XMQRD" or not any("sky130" in tok for tok in t):
            continue
        if star_to_net:
            t = [star_to_net.get(tok, tok) for tok in t]
        out.append(t)
    return out


def device_cards_agree(parasitic: str, device_only: str) -> bool:
    """True when the device-only netlist is the parasitic one without its R/C.

    The parasitic netlist reaches every device terminal through a per-terminal
    star node (`<net>__tN`, one series R to the net's hub). Mapping each star
    node back through its own R card must give exactly the device-only cards.
    """
    star_to_net = {}
    for card in fold(parasitic):
        t = card.split()
        if t[0].startswith("R") and len(t) >= 4:
            m = STAR_RE.match(t[1])
            if m:
                star_to_net[t[1]] = t[2]
    a = device_cards(parasitic, star_to_net)
    b = device_cards(device_only)
    return bool(a) and a == b


# --------------------------------------------------------------- admission --
def report_problems(report: dict, *, request=HERE / mk.REQUEST, reference=HERE / mk.REFERENCE,
                    deck=HERE / mk.DECK, netlist=NETLIST, device_only=DEVICE_ONLY,
                    layout=REPO / mk.LAYOUT, evidence=EXTRACT_EVIDENCE, pin=None) -> list[str]:
    """Why a `klt pex` envelope is not a report this bench may commit.

    Every gate names the one thing it checks. A row that fails its limit is
    not a problem here: it is the result, and it is recorded as failing.
    """
    problems = []

    def say(msg):
        problems.append(msg)

    if report.get("schema_version") != 2:
        say(f"schema_version is {report.get('schema_version')!r}, expected 2")
    if report.get("status") not in ("pass", "fail"):
        say(f"status is {report.get('status')!r}: nothing was compared")
    if report.get("errored"):
        say(f"{report['errored']} delta row(s) errored")
    if report.get("unfinished"):
        say(f"{len(report['unfinished'])} leg(s) lost shards")
    if report.get("backend_failure"):
        say(f"backend failure: {json.dumps(report['backend_failure'])[:300]}")
    for key in ("pin_count_mismatch", "flat_dut_mismatch", "pin_order_mismatch"):
        if report.get(key) is not None:
            say(f"{key}: {(report.get(key) or {}).get('detail', '')[:300]}")
    if report.get("measurement", {}).get("mode") != "testbench":
        say(f"measurement.mode is {report.get('measurement', {}).get('mode')!r}")
    if report.get("flatten_schematic"):
        say("the schematic leg was flattened")

    if report.get("layout") != {"path": mk.LAYOUT, "scope": "repo"}:
        say(f"layout is {json.dumps(report.get('layout'))}")
    prov = report.get("provenance") or {}
    if sha256(layout) is None or prov.get("input", {}).get("content_hash") != "sha256:" + sha256(layout):
        say("provenance.input.content_hash is not the committed layout's sha256")
    if pin is not None and prov.get("klt_version") != pin:
        say(f"provenance.klt_version is {prov.get('klt_version')!r}, the pin is {pin}")
    if (prov.get("deck") or {}).get("name") != "sky130":
        say(f"provenance.deck is {json.dumps(prov.get('deck'))[:200]}")

    # What ran: the committed request, deck, schematic DUT and extracted netlists.
    tb = (report.get("testbenches") or [{}])[0]
    if report.get("reference_netlist") != {"path": repo_relative(reference), "scope": "repo"}:
        say(f"reference_netlist is {json.dumps(report.get('reference_netlist'))}")
    for label, got, path in (
            ("reference_netlist_sha256", report.get("reference_netlist_sha256"), reference),
            ("schematic_netlist_sha256", tb.get("schematic_netlist_sha256"), reference),
            ("request_sha256", tb.get("request_sha256"), request),
            ("netlist_sha256 (deck)", tb.get("netlist_sha256"), deck),
            ("extraction.netlist_sha256", (report.get("extraction") or {}).get("netlist_sha256"), netlist),
            ("device_only_netlist_sha256", report.get("device_only_netlist_sha256"), device_only)):
        digest = sha256(path)
        if digest is None:
            say(f"{path.name} is missing")
        # klt prefixes every digest with "sha256:" but extraction.netlist_sha256.
        elif not isinstance(got, str) or got.removeprefix("sha256:") != digest:
            say(f"{label} does not match {path.name}")

    # The positional contract: both extracted headers are the one the deck binds.
    for label, path in (("extracted", netlist), ("device-only", device_only)):
        header = subckt_header(read_text(path), mk.TOP)
        if header != mk.extracted_header():
            say(f"the {label} .SUBCKT {mk.TOP} header is not the pin list the deck binds: {header}")
    if (report.get("netlist") or {}).get("path") != repo_relative(netlist):
        say(f"netlist path is {json.dumps(report.get('netlist'))}")
    if report.get("device_only_netlist") is None:
        say("no device-only leg was measured")

    # Coverage: every DR-002 anchor, every scalar row, compared on all three legs.
    rows = report.get("delta") or []
    anchors = {}
    for row in rows:
        anchors.setdefault(corner_anchor(row.get("corner_id")), set()).add(row.get("measurement"))
    want = set(mk.tran.ANCHOR_POINTS)
    got = {a for a in anchors if a is not None}
    if got != want:
        say(f"corners are {sorted(got)}, expected the DR-002 anchor set {sorted(want)}")
    for anchor, names in sorted(anchors.items(), key=str):
        if names != set(KEYS):
            say(f"{anchor}: measurements {sorted(names ^ set(KEYS))} differ from the scalar rows")
    if len(rows) != len(want) * len(KEYS):
        say(f"{len(rows)} delta rows, expected {len(want) * len(KEYS)}")
    if any(r.get("device_only_value") is None for r in rows):
        say("a delta row carries no device-only value")

    # The extraction is the one items 2 and 4 were graded on.
    ev = json.loads(read_text(evidence))
    extraction = report.get("extraction") or {}
    if extraction.get("device_count") != sum(ev["raw_counts"].values()):
        say(f"device_count is {extraction.get('device_count')}, the extract evidence says "
            f"{sum(ev['raw_counts'].values())}")
    if extraction.get("net_count") != ev["net_count"]["extracted"]:
        say(f"net_count is {extraction.get('net_count')}, the extract evidence says "
            f"{ev['net_count']['extracted']}")
    body = report.get("body_bias") or {}
    if body.get("status") not in ("biased", "tied"):
        say(f"body_bias.status is {body.get('status')!r}")
    if not device_cards_agree(read_text(netlist), read_text(device_only)):
        say("the device-only netlist is not the parasitic one without its R/C")
    return problems


# ----------------------------------------------------------------- summary --
def summarise(report: dict) -> dict:
    """Per row: statuses over the anchors, the worst delta and its corner, and
    the worst representation / parasitic split of the device-only leg."""
    rows = report["delta"]
    out = {}
    for name in dict.fromkeys(r["measurement"] for r in rows):
        rs = [r for r in rows if r["measurement"] == name]
        worst = max(rs, key=lambda r: abs(r["delta_pct"] or 0.0))
        rep = max((r for r in rs if r.get("representation_delta_pct") is not None),
                  key=lambda r: abs(r["representation_delta_pct"]), default=None)
        par = max((r for r in rs if r.get("parasitic_delta_pct") is not None),
                  key=lambda r: abs(r["parasitic_delta_pct"]), default=None)
        out[name] = {
            "extracted": {s: sum(r["extracted_status"] == s for r in rs) for s in ("pass", "fail")},
            "schematic": {s: sum(r["schematic_status"] == s for r in rs) for s in ("pass", "fail")},
            "device_only": {s: sum(r.get("device_only_status") == s for r in rs) for s in ("pass", "fail")},
            "schematic_min": min(r["schematic_value"] for r in rs),
            "schematic_max": max(r["schematic_value"] for r in rs),
            "extracted_min": min(r["extracted_value"] for r in rs),
            "extracted_max": max(r["extracted_value"] for r in rs),
            "worst_delta_pct": {"value": worst["delta_pct"], "corner": worst["corner_id"]},
            "worst_representation_delta_pct": rep and {"value": rep["representation_delta_pct"],
                                                       "corner": rep["corner_id"]},
            "worst_parasitic_delta_pct": par and {"value": par["parasitic_delta_pct"],
                                                  "corner": par["corner_id"]},
        }
    return out


def baseline_differences(report: dict, baseline=BASELINE) -> dict:
    """How far the schematic leg sits from sim/modulator-tran's own run.

    Both are the same circuit, stimulus and window on the same fleet engine;
    the post-layout deck reaches the DUT's nets through five extra ports, and
    a single-bit loop is chaotic, so the two schematic legs agree in their
    statistics rather than clock for clock. Reported, not gated.
    """
    base = {}
    for corner in json.loads(baseline.read_text())["corners"]:
        base[corner["corner_id"]] = {m["name"]: m.get("value") for m in corner["measurements"]}
    out = {}
    for row in report["delta"]:
        want = base.get(row["corner_id"], {}).get(row["measurement"])
        if want is None or row["schematic_value"] is None:
            continue
        rel = abs(row["schematic_value"] - want) / max(abs(want), 1e-30)
        cur = out.setdefault(row["measurement"], {"max_rel": 0.0, "corner": None})
        if rel > cur["max_rel"]:
            cur.update(max_rel=rel, corner=row["corner_id"],
                       pex=row["schematic_value"], baseline=want)
    return out


def print_summary(report: dict) -> None:
    print(f"status {report['status']}: {report['passed']} passed, {report['failed']} failed, "
          f"{report['errored']} errored of {len(report['delta'])} delta rows at "
          f"{report['corner_count']} corners")
    print(f"body_bias {report['body_bias']['status']} "
          f"({report['body_bias']['unbiased_device_count']} unbiased device bodies)")
    print(f"{'row':14s} {'sch pass/fail':>13s} {'ext pass/fail':>13s} {'dev pass/fail':>13s} "
          f"{'sch min..max':>24s} {'ext min..max':>24s} {'worst d%':>22s} {'rep %':>9s} {'par %':>9s}")
    for name, s in summarise(report).items():
        def rng(lo, hi):
            return f"{lo:.6g}..{hi:.6g}"
        print(f"{name:14s} {s['schematic']['pass']:>6d}/{s['schematic']['fail']:<6d} "
              f"{s['extracted']['pass']:>6d}/{s['extracted']['fail']:<6d} "
              f"{s['device_only']['pass']:>6d}/{s['device_only']['fail']:<6d} "
              f"{rng(s['schematic_min'], s['schematic_max']):>24s} "
              f"{rng(s['extracted_min'], s['extracted_max']):>24s} "
              f"{s['worst_delta_pct']['value']:>9.3f} {s['worst_delta_pct']['corner'][:11]:<11s} "
              f"{(s['worst_representation_delta_pct'] or {'value': float('nan')})['value']:>9.3f} "
              f"{(s['worst_parasitic_delta_pct'] or {'value': float('nan')})['value']:>9.3f}")
    # The comparison is meaningful only for the committed 1024-clock record.
    diffs = {}
    if report.get("corner_count") == len(mk.tran.ANCHOR_POINTS):
        with artifacts.inputs(REPO, [artifacts.TRAN]) as root:
            diffs = baseline_differences(report, root / artifacts.TRAN)
    worst = max(diffs.values(), key=lambda d: d["max_rel"], default=None)
    if worst:
        print(f"schematic leg against sim/modulator-tran/report.json: largest relative "
              f"difference {worst['max_rel']:.3%} at {worst['corner']} ({worst['pex']!r} vs "
              f"{worst['baseline']!r})")


# -------------------------------------------------------------------- main --
def resolve_tools(a):
    """The pinned klt and the pinned PDK root; exit 2 when either is unavailable."""
    try:
        klt = mk.run_lvs.pinned_klt(a.klt)
    except mk.run_lvs.CannotVerify as exc:
        print(f"run_pex.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        sys.exit(2)
    pin = json.loads((REPO / "sim/pdk.json").read_text())
    root, _ = sc.require_pinned_stamp(pin, a.pdk_root)
    return klt, root


def pex_command(klt, request: pathlib.Path, root: pathlib.Path, *, mode: list[str], outdir: pathlib.Path,
                netlist_out: pathlib.Path, envelope_out: pathlib.Path, local=False,
                capacity_wait_s=sc.CAPACITY_WAIT_S) -> list[str]:
    cmd = [*klt, "pex", str(REPO / mk.LAYOUT), str(request),
           "--deck", "sky130", "--pdk", "sky130A", "--pdk-root", str(root),
           "--top", mk.TOP, "--pins", mk.DECLARED_PINS,
           "--device-only-leg", "-o", str(netlist_out), "--outdir", str(outdir),
           "--envelope-out", str(envelope_out), "--format", "json"]
    if local:
        return cmd + ["--backend", "local"]
    return cmd + ["--backend", "batch", "--wait-for-capacity", str(capacity_wait_s),
                  "--max-units-per-job", str(mk.build_request()["batch"]["max_units_per_job"]),
                  "--max-concurrent-jobs", str(mk.MAX_CONCURRENT_JOBS), *mode]


def run_probe(a, klt, root) -> int:
    """One anchor, a short record, the local engine: proves the three legs bind."""
    request = PROBE_REQUEST
    probe = mk.build_request(n_rec=mk.PROBE_REC, probe=True)
    probe["options"]["keep_artifacts"] = True
    request.write_text(mk.dump(probe))
    outdir = SCRATCH / "probe"
    envelope = outdir / "report.json"
    try:
        cmd = pex_command(klt, request, root, mode=[], outdir=outdir, netlist_out=outdir / "modulator.pex.spice",
                          envelope_out=envelope, local=True)
        # The envelope goes to --envelope-out; stdout would only repeat it.
        with open(os.devnull, "w") as sink:
            subprocess.run(cmd, cwd=REPO, stdout=sink)
    finally:
        request.unlink(missing_ok=True)
    # klt's exit code follows the envelope's status (3 = a row failed its
    # limit, 4 = nothing compared); the envelope is what is read.
    if not envelope.exists():
        print(f"REFUSE: klt pex --probe wrote no envelope (see {outdir})", file=sys.stderr)
        return 1
    report = json.loads(envelope.read_text())
    print_summary(report)
    if report.get("errored") or report.get("corner_count") != 1:
        print("REFUSE: the probe did not compare every row on every leg", file=sys.stderr)
        return 1
    return 0


def write_report(envelope: pathlib.Path, out: pathlib.Path) -> int:
    if sc.refuse_existing_output(True, out, kind="evidence records"):
        return 1
    tmp = out.with_name(out.name + ".tmp")
    shutil.copyfile(envelope, tmp)
    os.replace(tmp, out)
    return 0


def collect(a, envelope: pathlib.Path, pin: str) -> int:
    """Admit a collected envelope and commit it beside its two netlists."""
    if not envelope.exists():
        print(f"REFUSE: klt pex wrote no envelope (see {SCRATCH})", file=sys.stderr)
        return 1
    report = json.loads(envelope.read_text())
    if report.get("status") == "submitted" or "error" in report:
        print(f"REFUSE: klt pex did not complete: {json.dumps(report)[:1500]}", file=sys.stderr)
        return 1
    problems = report_problems(report, pin=pin)
    for p in problems:
        print(f"REFUSE: {p}", file=sys.stderr)
    if problems:
        print(f"REFUSE: {len(problems)} admission gate(s) failed; report.json not written",
              file=sys.stderr)
        return 1
    print_summary(report)
    out = HERE / a.record_name
    rc = write_report(envelope, out)
    if rc == 0:
        print(f"wrote {out.name}")
    return rc


def run_fleet(a, klt, root, pin) -> int:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    envelope = SCRATCH / "report.json"
    envelope.unlink(missing_ok=True)
    cmd = pex_command(klt, HERE / mk.REQUEST, root, mode=["--resume"] if a.resume else [],
                      outdir=SCRATCH, netlist_out=NETLIST, envelope_out=envelope)
    print("klt pex: " + " ".join(cmd[1:]), flush=True)
    # stdout would only repeat the envelope --envelope-out writes.
    with open(SCRATCH / "stdout.json", "w") as sink:
        subprocess.run(cmd, cwd=REPO, stdout=sink)
    # klt's exit code follows the envelope's status (3 = a row failed its
    # limit); the envelope is what is read.
    return collect(a, envelope, pin)


def check(a) -> int:
    """The committed report still binds to the committed inputs."""
    if not REPORT.exists():
        print(f"REFUSE: {REPORT.name} is missing", file=sys.stderr)
        return 3
    problems = report_problems(json.loads(REPORT.read_text()), pin=KLT_PIN)
    for p in problems:
        print(f"DRIFT: {p}", file=sys.stderr)
    if problems:
        print(f"check: {REPORT.name} does not bind ({len(problems)} finding(s))", file=sys.stderr)
        return 3
    print(f"check: {REPORT.name} binds to the committed layout, request, deck, schematic DUT "
          f"and extracted netlists; graded under klt {KLT_PIN}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--probe", action="store_true",
                      help="one anchor, %d recorded clocks, the local engine; writes nothing kept"
                           % mk.PROBE_REC)
    mode.add_argument("--resume", action="store_true",
                      help="re-launch only the legs a lost shard left unrun, then collect")
    mode.add_argument("--collect", action="store_true",
                      help="admit the envelope a finished run left under .pex/, without running klt")
    mode.add_argument("--check", action="store_true",
                      help="re-verify the committed report against the committed inputs; no simulation")
    ap.add_argument("--record-name", default=REPORT.name,
                    help="report file name to write (default report.json; an existing file is "
                         "never overwritten, whatever its name)")
    ap.add_argument("--pdk-root")
    ap.add_argument("--klt", default=None, help="klt executable to run (default: the pinned klt)")
    a = ap.parse_args(argv)
    if a.check:
        return check(a)
    if not a.probe and sc.refuse_existing_output(True, HERE / a.record_name, kind="evidence records"):
        return 1
    if a.collect:
        return collect(a, SCRATCH / "report.json", KLT_PIN)
    klt, root = resolve_tools(a)
    if a.probe:
        return run_probe(a, klt, root)
    return run_fleet(a, klt, root, KLT_PIN)


if __name__ == "__main__":
    sys.exit(main())
