# comparator.gds -- provenance

The quantizer's layout is **imported by pinned reference, never redrawn or
edited here** (DR-003, `spec/decisions/DR-003-sibling-reuse.md`; issue #29).
It is the sibling repository's own committed stream at the commit
`reuse.lock.json` already pins for the schematic and netlist
(`design/modulator/comparator/PROVENANCE.md`), fetched byte for byte.

| Field | Value |
|---|---|
| Repo | `2AMLogic/sky130-comparator` |
| Commit | `a0767fa5a4bedc9128a7e95b8b512075536522c8` (2026-10-17T21:28:41Z), equal to the `reuse.lock.json` `imports[block=comparator].commit` pin |
| Path at the commit | `layout/comparator.gds` -> `layout/analog/comparator/comparator.gds` here |
| Size | 32,284 bytes |
| sha256 (the bytes here) | `53e3644202f0c0f8dc6617236cc6dfbd077e48e790b783b65d900b1bf3771362` |
| Git blob id at the commit | `fadcb0e26b178d411f75ef64adcd500987d14c4b` (`git hash-object` of the same bytes; what the tree listing at the pin names) |
| Top cell | `gen_compose_0` (the sibling's `layout/README.md`; one top cell in the stream) |
| How fetched | `gh api -H "Accept: application/vnd.github.raw" "repos/2AMLogic/sky130-comparator/contents/layout/comparator.gds?ref=a0767fa5a4bedc9128a7e95b8b512075536522c8" > layout/analog/comparator/comparator.gds`, 2026-12-08 |

Re-fetch and check it (from the repository root):

```sh
PIN=$(python3 -c "import json; print([i['commit'] for i in json.load(open('reuse.lock.json'))['imports'] if i['block']=='comparator'][0])")
gh api -H "Accept: application/vnd.github.raw" \
  "repos/2AMLogic/sky130-comparator/contents/layout/comparator.gds?ref=$PIN" \
  > layout/analog/comparator/comparator.gds
sha256sum layout/analog/comparator/comparator.gds   # 53e36442...1362
git hash-object layout/analog/comparator/comparator.gds   # fadcb0e26b178d411f75ef64adcd500987d14c4b
```

`layout/analog/gen_modulator.py` pins the sha256 (`CELL_STREAMS["xcmp"]`)
and refuses to generate against any other bytes, so a pin bump is a new
`reuse.lock.json` entry, a re-fetch, a refreshed hash and a regenerated
`modulator.gds`, in one PR.

## What the stream carries, as read at the pin

- 22 cells, 471 polygons, dbu 0.001 um, outline 40.59 x 82.04 um
  (x 0.00-40.59, y 4.39-86.43), layers up to met2 (69/20) and via1 (68/44);
  nothing on met3 or above.
- Seven `met1.pin` (68/5) labels, all in the stream's own frame:
  `VDD` (3.9, 46.0), `GND` (1.3, 45.0), `CLK` (37.9, 44.5), `VINP` (9.1, 45.0),
  `VINN` (5.1, 45.0), `OUTP` (13.6, 40.5), `OUTN` (14.1, 49.5).
- The labels are the sibling's own net names, in upper case. `wrap_comparator.sh`
  binds the same device lines under `.subckt comparator vdda vssa clk vinp vinn
  outp outn`, renaming only `VDD`/`GND` to the analog rails, so each label is
  its subcircuit port upper-cased: `VDD` is `vdda`, `GND` is `vssa`. The
  top-level wiring connects them to `vdda`/`vssa` (DR-004 item 1: the
  comparator sits on the analog rails), and `klt extract` of `modulator.gds`
  reports `VDD` sharing a net with `vdda` and `GND` with `vssa`
  (`layout/analog/extract-device-count.json`, `label_groups`).
- The stream is not DRC-clean *here*: under the klt 0.10.0 deck it reports 158
  markers, in context as part of `modulator.gds` and alone. T1 item 3 waives
  exactly those (issue #31): [DR-014](../../../spec/decisions/DR-014-vendored-comparator-drc-waiver.md)
  and `layout/analog/drc_waivers.json`. The sibling's `main` stream is clean under
  the same deck, so the pin move (#511) ends the waiver. Its topology is compared
  with the schematic by #32.

## What is checked

- The sha256 above, before every generation (`gen_modulator.py`, step 0).
- That the stream's `met1.pin` labels are exactly the seven subcircuit
  ports upper-cased, before anything is drawn (`Cell.place`).
- That every one of those labels sits on a conductor a via ladder up to
  met4 can legally leave (klt `ports_from_labels` + `access`, step 2).
