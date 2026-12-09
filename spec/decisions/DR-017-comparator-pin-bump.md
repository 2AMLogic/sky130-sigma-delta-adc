# DR-017: Move the `sky130-comparator` pin to `67105a8dd507`

- **Status**: proposed; ratified when the PR carrying it (issue #511) is
  Judge-approved and merged
- **Date**: 2026-12-09
- **Decided by**: Builder agent, issue #511
- **Extends**: [DR-003](DR-003-sibling-reuse.md), whose Decision (adopt the
  sibling comparator by pinned reference) is unchanged; a pin bump needs a
  record, and this is it. **Discharges**:
  [DR-014](DR-014-vendored-comparator-drc-waiver.md)'s lapse condition "the
  comparator pin moves".

## Context

`reuse.lock.json` pinned `2AMLogic/sky130-comparator` at
`a0767fa5a4bedc9128a7e95b8b512075536522c8` (2026-10-17). Under the klt 0.10.0
curated deck its layout stream reported 158 DRC markers, waived for T1 item 3
by DR-014. The sibling's `main`, `67105a8dd507d9634a5ee930fec88c1c7f0782dd`
(2026-12-08), reports 0 under the same deck, so the waiver had a clean
successor upstream.

## What changed between the two commits

Read from `git diff a0767fa 67105a8dd507` in the sibling, 2026-12-09.

| Artifact | At the pin | At `67105a8dd507` |
|---|---|---|
| Schematic `design/comparator.sch` | sha256 `bbcf7430…a69b` | **identical** |
| Netlist `sim/comparator-decision/testbench/comparator_core.spice` | sha256 `e83be11d…5ab4` | **identical** |
| Layout stream `layout/comparator.gds` | 32,284 bytes, sha256 `53e36442…1362`, outline 40.59 x 82.04 um | 36,124 bytes, sha256 `d626061f…434c`, outline 40.78 x 82.64 um |
| `met1.pin` labels | `VDD VINP VINN OUTP OUTN GND CLK` | the same seven names; `VDD`, `GND`, `VINP`, `VINN` at the same coordinates, `CLK` 1.0 um lower (y 43.5), `OUTP`/`OUTN` 0.5 um further apart (y 40.0 / 50.0) |

The one commit in that range that touched the stream is `b215c1bc`, "widen router metal to
clear klt 0.8.0 via enclosure rule"; its `gen_comparator.py` was also
restructured and its layout evidence regenerated. Nothing in the device set
changed, so every artifact derived from the schematic or the netlist
(`comparator.spice`, `comparator.sym`, the item-1 inventory's device lines and
every bench bound to the netlist) is the same bytes.

## Decision

1. `reuse.lock.json` pins the comparator at `67105a8dd507d9634a5ee930fec88c1c7f0782dd`.
2. `layout/analog/comparator/comparator.gds` is the sibling's stream at that
   commit, byte for byte; `design/modulator/comparator/comparator.sch` and
   `comparator_core.spice` are unchanged because the sibling's are. Both
   `PROVENANCE.md` files name the new commit.
3. **Evidence regenerated in the same PR**, under klt 0.10.0 / klayout 0.30.13:
   `layout/analog/modulator.gds` (858,654 bytes, `sha256:050a0599…2ad6`,
   `gen_modulator.py --check` reproduces it), `layout/analog/` DRC, LVS, ERC
   reports and the ERC spec's comparator region, `layout/top/adc_top.gds` and
   its reports, `sim/modulator-pex/report.json`, the T1 item-1 and item-2
   analog envelopes, the item-8 envelope, `measurements/characterization.md`
   and the verdict of record.
4. **The waiver ends.** `layout/analog/drc_waivers.json` is deleted; every
   item-3 report is `clean` with no waiver file; `layout/run_drc.py` refuses a
   report that applied one. DR-014 is discharged by this record.

## Results, as simulated or computed, not measured

- DRC: `modulator.gds` 0 violations, `adc_top.gds` 0, the comparator stream
  alone 0, deck `sha256:325e3e39…`.
- LVS: `match`, 0 errors, against the same T1 item-1 netlists.
- ERC: `clean` after the ERC spec's comparator region moved to the new
  placement (the cell is 0.19 um wider and 0.60 um taller).
- Post-layout (item 7, 7 anchors, transistor-level simulated): row 13 `P_ana`
  0.4308-0.6179 mW (was 0.4275-0.6184), row 11 still fails as on the
  schematic (integrator 1 2.888-3.214 Vpp), row 5 passes. The schematic leg
  is unchanged, as the netlist is.
- Benches bound to the comparator netlist
  (`sim/comparator-decision/`, the transient and behavioural-model records)
  are **not re-run**: the netlist they simulate is the same bytes. They are
  re-bound by that fact, not re-simulated; a post-layout comparator decision
  time is not claimed.

## Alternatives considered

- **Keep the pin and the waiver.** Rejected: the waiver was always the stopgap
  (107 of 158 markers were findings the foundry runset makes too).
- **Cherry-pick only the stream.** Rejected: a pin is one commit; taking the
  layout from one and the netlist from another would break the provenance
  tables, and the netlist is identical anyway.

## Spec lines affected

None. No value of [`modulator-adc.md`](../modulator-adc.md) changes.

## Consequences

- The block no longer ships a comparator layout with under-enclosed via1
  positions.
- The old stream's reports stay committed (append-only) and are cited by
  nothing.
