# comparator.gds -- provenance

The quantizer's layout is **imported by pinned reference, never redrawn or
edited here** (DR-003, `spec/decisions/DR-003-sibling-reuse.md`; issue #29).
It is the sibling repository's own committed stream at the commit
`reuse.lock.json` already pins for the schematic and netlist
(`design/modulator/comparator/PROVENANCE.md`), fetched byte for byte.

| Field | Value |
|---|---|
| Repo | `2AMLogic/sky130-comparator` |
| Commit | `67105a8dd507d9634a5ee930fec88c1c7f0782dd` (2026-12-08T10:48:28Z), equal to the `reuse.lock.json` `imports[block=comparator].commit` pin |
| Path at the commit | `layout/comparator.gds` -> `layout/analog/comparator/comparator.gds` here |
| Size | 36,124 bytes |
| sha256 (the bytes here) | `d626061fb4c125432fdba3f8a35aa5c9ee541d0ade0266e65ad86c12cd56434c` |
| Git blob id at the commit | `1b0a41a2b1ad43082ae441ca89218bc8fb936c75` (`git hash-object` of the same bytes; what the tree listing at the pin names) |
| Top cell | `gen_compose_0` (the sibling's `layout/README.md`; one top cell in the stream) |
| How fetched | `gh api -H "Accept: application/vnd.github.raw" "repos/2AMLogic/sky130-comparator/contents/layout/comparator.gds?ref=67105a8dd507d9634a5ee930fec88c1c7f0782dd" > layout/analog/comparator/comparator.gds`, 2026-12-08 |

Re-fetch and check it (from the repository root):

```sh
PIN=$(python3 -c "import json; print([i['commit'] for i in json.load(open('reuse.lock.json'))['imports'] if i['block']=='comparator'][0])")
gh api -H "Accept: application/vnd.github.raw" \
  "repos/2AMLogic/sky130-comparator/contents/layout/comparator.gds?ref=$PIN" \
  > layout/analog/comparator/comparator.gds
sha256sum layout/analog/comparator/comparator.gds   # d626061f...434c
git hash-object layout/analog/comparator/comparator.gds   # 1b0a41a2b1ad43082ae441ca89218bc8fb936c75
```

`layout/analog/gen_modulator.py` pins the sha256 (`CELL_STREAMS["xcmp"]`)
and refuses to generate against any other bytes, so a pin bump is a new
`reuse.lock.json` entry, a re-fetch, a refreshed hash and a regenerated
`modulator.gds`, in one PR.

## What the stream carries, as read at the pin

- 22 cells, 538 shapes (polygons, boxes and the seven labels), dbu 0.001 um, outline 40.78 x 82.64 um
  (x 0.00-40.78, y 4.09-86.73), layers up to met2 (69/20) and via1 (68/44);
  nothing on met3 or above.
- Seven `met1.pin` (68/5) labels, all in the stream's own frame:
  `VDD` (3.9, 46.0), `GND` (1.3, 45.0), `CLK` (37.9, 43.5), `VINP` (9.1, 45.0),
  `VINN` (5.1, 45.0), `OUTP` (13.6, 40.0), `OUTN` (14.1, 50.0).
- The labels are the sibling's own net names, in upper case. `wrap_comparator.sh`
  binds the same device lines under `.subckt comparator vdda vssa clk vinp vinn
  outp outn`, renaming only `VDD`/`GND` to the analog rails, so each label is
  its subcircuit port upper-cased: `VDD` is `vdda`, `GND` is `vssa`. The
  top-level wiring connects them to `vdda`/`vssa` (DR-004 item 1: the
  comparator sits on the analog rails), and `klt extract` of `modulator.gds`
  reports `VDD` sharing a net with `vdda` and `GND` with `vssa`
  (`layout/analog/extract-device-count.json`, `label_groups`).
- The stream is DRC-clean under the klt 0.10.0 deck, alone and in context as part of
  `modulator.gds` (0 markers; the pin move of #511, DR-017). The stream at the previous
  pin `a0767fa` reported 158 and was waived by DR-014, now discharged. Its topology is
  compared with the schematic by #32.

## What is checked

- The sha256 above, before every generation (`gen_modulator.py`, step 0).
- That the stream's `met1.pin` labels are exactly the seven subcircuit
  ports upper-cased, before anything is drawn (`Cell.place`).
- That every one of those labels sits on a conductor a via ladder up to
  met4 can legally leave (klt `ports_from_labels` + `access`, step 2).
