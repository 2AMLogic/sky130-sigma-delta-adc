#!/usr/bin/env python3
"""Recover the item-11 P&R power evidence from the completed route.

The full klt response is written only after the expensive post-route extraction.
When that step is interrupted, the committed route receipt and DEF can still
prove the earlier PDN work. Re-merge the DEF with klt, require byte equality
with the committed GDS, and use klt's own P&R power-delivery audit on that DEF.
Emit an explicitly derived, P&R-compatible item-11 receipt. The full historical
P&R response is a different artifact and is never overwritten by this command.

Run with the pinned klayout-tools and its tested KLayout in the Python environment.
"""
import argparse
import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1] / "scripts"))
    import artifacts
    artifacts.driver(__file__, [artifacts.DIGITAL, artifacts.DEF],
                     replace=("pnr-decimator.power-recovery.json",))

import run_spef as rs
REQUEST = HERE / "pnr_request.json"
SWEEP = HERE / "pnr-decimator.route-sweep.json"
REPORT = HERE / "pnr-decimator.power-recovery.json"
ARTIFACTS = ("pnr_request.json", "decimator.def", "decimator.gds", "decimator_pnr.v")


def verify_route(sweep, directory=HERE):
    """The recovery must be tied to the actual #588 route checkpoint receipt."""
    if (sweep["stage"] != "route" or sweep["klt_version"] != rs.KLT_PIN
            or sweep["pdk_sources_stamp"] != rs.PDK_PIN["sources_stamp"]):
        raise ValueError("route receipt is not from the pinned completed route")
    for name in ARTIFACTS:
        if sweep["content_sha256"][name] != rs.sha256(directory / name):
            raise ValueError(f"route receipt hash differs for {name}")


def measured_power(request, def_path):
    """Resolve the original preset, then require its rails and taps in the DEF."""
    from klayout_tools.place_and_route_cell_libraries import _FILLER_CELLS, _TAPCELL_CELLS
    from klayout_tools.place_and_route_power_audit import audit_power_delivery
    from klayout_tools.place_and_route_power_request import _validate_power

    library = request["pdk"]["cell_library"]
    power = _validate_power(request["power"], library)
    tap, endcap, _ = _TAPCELL_CELLS[library]
    fillers = _FILLER_CELLS[library]
    placed = audit_power_delivery(
        def_path=str(def_path), unavailable_reason=None, tapcell_master=tap,
        endcap_master=endcap, filler_masters=fillers, power_net=power["power_net"],
        ground_net=power["ground_net"], expect_fillers=True,
    )
    layers = {strap["layer"] for strap in power["straps"]}
    nets = {net["name"]: net for net in placed["special_nets"] or []}
    if placed["status"] != "complete":
        raise ValueError(f"incomplete DEF power-delivery audit: {placed['missing']}")
    for name, use in ((power["power_net"], "POWER"), (power["ground_net"], "GROUND")):
        net = nets[name]
        if net["use"] != use or not layers.issubset(net["stripe_layers"]):
            raise ValueError(f"{name} lacks the requested power-grid layers or use")
    placed["def_path"] = "layout/digital/decimator.def"
    return {
        "preset": power["preset"], "pdn": True,
        "power_net": power["power_net"], "ground_net": power["ground_net"],
        "tapcell_master": tap,
        "straps": [{"layer": strap["layer"]} for strap in power["straps"]],
        "placed": placed,
    }


def main():
    from klayout_tools._provenance import build_provenance
    from klayout_tools.pdk import find_pdk
    from klayout_tools.place_and_route_merge_only import run_merge_from_def

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk-root")
    args = parser.parse_args()
    request = json.loads(REQUEST.read_text())
    sweep = json.loads(SWEEP.read_text())
    verify_route(sweep)
    pdk = find_pdk(variant=rs.PDK_PIN["variant"], root=args.pdk_root)
    provenance = build_provenance(pdk=pdk, input_path=str(rs.GDS))
    if rs.producer_problems({"provenance": provenance}):
        raise ValueError("KLayout-tools/PDK differs from the repo pins")
    if provenance["klayout_version"] != "0.30.13":
        raise ValueError("use the KLayout engine that produced the routed GDS (0.30.13)")
    power = measured_power(request, rs.DEF)
    # Merge-only cannot consume post_route_spef/sdf (they require an ODB).
    # It only uses the top, PDK views, and any merge-time configuration.
    merge_request = dict(request)
    merge_request.pop("post_route_spef")
    merge_request.pop("post_route_sdf")
    with tempfile.TemporaryDirectory(prefix="pnr-power-") as work:
        path = pathlib.Path(work) / "request.json"
        path.write_text(json.dumps(merge_request))
        merge = run_merge_from_def(str(path), str(rs.DEF),
                                   pdk_variant=rs.PDK_PIN["variant"], pdk_root=args.pdk_root)
        gds_hash = rs.sha256(pathlib.Path(merge["gds_path"]))
        if (merge["status"] != "ok" or gds_hash != rs.sha256(rs.GDS)
                or merge["from_def"]["def_content_hash"] != f"sha256:{rs.sha256(rs.DEF)}"):
            raise ValueError("DEF-to-GDS re-merge does not reproduce the committed route")
    # The route stage and its engine identity come from the existing receipt;
    # power is a fresh audit. This is not a claim to have rerun OpenROAD P&R.
    report = {
        "schema_version": 1, "evidence_method": "recovered_route_power_audit",
        "status": "ok", "stage_reached": sweep["stage"],
        "hdl_toplevel": request["hdl_toplevel"],
        "route_receipt": {"file": SWEEP.name, "sha256": rs.sha256(SWEEP)},
        "route_openroad_version": sweep["openroad_version"],
        "content_sha256": sweep["content_sha256"],
        "def_merge": {"status": merge["status"], "gds_sha256": gds_hash,
                      "def_content_hash": merge["from_def"]["def_content_hash"]},
        "power": power, "provenance": provenance,
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{REPORT.name}: byte-identical DEF merge and complete power audit")


if __name__ == "__main__":
    main()
