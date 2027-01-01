#!/usr/bin/env python3
"""Digital-partition place-and-route: rtl/netlist/decimator_synth.v -> routed GDS.

    python3 layout/digital/run_pnr.py [--pdk-root ROOT] [--check | --resume]

Runs `klt place-and-route` on layout/digital/pnr_request.json against the pinned PDK
(sim/pdk.json) and copies the routed GDS, DEF, as-built netlist and post-route SDF next
to the request.
--check writes no evidence. It exits 3 if the fresh GDS SHA-256 differs from the
selected artifact digest or, for a tracked layout, the checkout digest. This comparison
needs no broker. The flow takes tens of minutes (detailed routing).
A non-check run also commits the klt response envelope itself as
pnr-decimator.response.json (issue #333), with the producing checkout's absolute
paths rewritten to repo-relative. For an interrupted post-route stage,
recover_pnr_power.py can recover item-11 power evidence from a hash-bound route. --check never writes
the response (timing fields make it non-reproducible; the GDS is the byte-for-byte
receipt).
--resume asks klt to reuse validated stage checkpoints from an interrupted run.
All four artifacts must be readable before the runner replaces any committed file.
Exit 2 = the PDK klt recorded in the report (provenance.pdk.version) is absent or
differs from the sim/pdk.json pin; 1 = flow failed.
"""
import argparse, hashlib, json, pathlib, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import artifacts as store

OUT = {"gds_path": "decimator.gds", "def_path": "decimator.def", "verilog_path": "decimator_pnr.v",
       "sdf_path": "decimator.sdf"}
RESPONSE = "pnr-decimator.response.json"


def out_source(rep, key):
    """The fresh artifact path a report key names, or None when klt wrote none.

    An absent or renamed key returns None so main fails with the missing
    artifact diagnostic before publishing any output.

    `sdf_path` is the one nested oddity: `post_route_sdf` writes it inside the
    `spef_sta` block (klt #948/#1002), not at the top level the other three
    keys use.
    """
    if key == "sdf_path":
        return (rep.get("spef_sta") or {}).get(key)
    return rep.get(key)


def scrub_paths(value, root):
    """Rewrite the producing checkout's absolute paths out of a JSON value.

    `klt` names its artifacts relative to the request's repo, but other
    fields (an engine command line, a --pdk-root) can carry the producing
    checkout's absolute path. The committed response must be free of them
    (issue #333 step 5): `<root>/` becomes repo-relative and a bare
    `<root>` becomes `.`, recursively; every other value passes through
    unchanged.
    """
    if isinstance(value, str):
        return value.replace(root + "/", "").replace(root, ".")
    if isinstance(value, list):
        return [scrub_paths(v, root) for v in value]
    if isinstance(value, dict):
        return {k: scrub_paths(v, root) for k, v in value.items()}
    return value


def report_pdk_stamp(rep):
    """The PDK stamp `klt` recorded in a report, or None when it recorded none.

    `klt` writes it at `provenance.pdk.version` -- the variant's SOURCES file
    verbatim, the same string the thirteen tree-reading runners compare against
    `sim/pdk.json`'s `sources_stamp` (sim/smoke/run_smoke.py:34). A klt report
    has no top-level `pdk` key, and `provenance.pdk` is null on a check that
    resolved no PDK install (layout/digital/drc-decimator.report.json), so both
    levels are read defensively -- but never defaulted to the pin: an absent
    stamp is an unverified PDK, not a pass.
    """
    return ((rep.get("provenance") or {}).get("pdk") or {}).get("version")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdk-root")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="compare, do not overwrite")
    mode.add_argument("--resume", action="store_true", help="reuse validated klt stage checkpoints")
    a = ap.parse_args()
    entries = store.selected(REPO)
    pin = json.load(open(REPO / "sim/pdk.json"))
    cmd = ["klt", "place-and-route", str((HERE / "pnr_request.json").relative_to(REPO)),
           "--pdk", pin["variant"], "--format", "json"]
    if a.pdk_root:
        cmd += ["--pdk-root", a.pdk_root]
    if a.resume:
        cmd.append("--resume")
    # cwd = repo root: a containerised openroad only mounts $PWD, and the netlist is under rtl/
    o = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO)
    if o.returncode:
        print(o.stdout + o.stderr, file=sys.stderr)
        return 1
    rep = json.loads(o.stdout)
    stamp = report_pdk_stamp(rep)
    if stamp != pin["sources_stamp"]:
        print(f"REFUSE: report PDK is '{stamp}', pinned '{pin['sources_stamp']}'", file=sys.stderr)
        return 2
    artifacts = {}
    for key, name in OUT.items():
        v = out_source(rep, key)
        if not v:
            print(f"{name}: klt reported no {key} (spef_sta null or SDF not "
                  f"written; is post_route_sdf set?)", file=sys.stderr)
            return 1
        src = pathlib.Path(v["path"] if isinstance(v, dict) else v)
        src = src if src.is_absolute() else REPO / src
        try:
            artifacts[name] = src.read_bytes()
        except OSError as exc:
            print(f"{name}: cannot read klt output: {exc}", file=sys.stderr)
            return 1

    drift = False
    for name, data in artifacts.items():
        dst = HERE / name
        h = hashlib.sha256(data).hexdigest()
        have = store.expected(REPO, dst.relative_to(REPO).as_posix(), entries)
        print(f"{name}: fresh {h}{'' if have is None else ' (committed matches)' if have == h else ' (committed DIFFERS)'}")
        drift |= name == OUT["gds_path"] and have != h
    if a.check:
        return 3 if drift else 0

    response = json.dumps(scrub_paths(rep, str(REPO)), indent=1) + "\n"
    artifacts[RESPONSE] = response.encode()
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".pnr-publish-") as staging:
        directory = pathlib.Path(staging)
        for name, data in artifacts.items():
            (directory / name).write_bytes(data)
        for name in artifacts:
            (directory / name).replace(HERE / name)
    print(f"{RESPONSE}: written (producing checkout's absolute paths removed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
