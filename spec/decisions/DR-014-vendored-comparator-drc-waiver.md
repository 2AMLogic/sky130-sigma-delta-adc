# DR-014: The vendored comparator's DRC markers are waived in the analog partition's item-3 evidence

- **Status**: proposed; ratified when the PR carrying it (issue #31) is
  Judge-approved and merged. **Discharged** by [DR-018](DR-018-comparator-pin-bump.md)
  (issue #511): the comparator pin moved, the waiver file is deleted and every
  item-3 report is clean without one
- **Date**: 2026-12-09
- **Decided by**: Builder agent, issue #31
- **Extends**: [DR-003](DR-003-sibling-reuse.md)'s decision to adopt
  `sky130-comparator` by pinned reference. DR-003's Decision is unchanged.

## Context

T1 item 3 grades the analog partition on a `klt drc` report with
`status: clean`. Read at `5002d49`, 2026-12-09, under klt 0.10.0, klayout
0.30.13 and the curated `sky130` deck
(`sha256:325e3e3961a67f0ea98be5aa5157fff686d63cad5943c2c18bcc8ac5d0f2f1fc`):

- **The assembly's own geometry is clean.** `klt drc` on
  `layout/analog/modulator.gds`
  (`sha256:64c4af36f541c912f34a82e6da8d6fd1a3966e35121c570770691b1d9584c109`)
  reports 158 markers, and every one of them is inside the vendored
  comparator instance (#29 recorded the same 158 and none of the
  assembly's own).
- **They are the pinned stream's.** The comparator
  (`layout/analog/comparator/comparator.gds`, `sha256:53e36442…1362`, the
  sibling's `layout/comparator.gds` at the `reuse.lock.json` pin
  `a0767fa`) reports the same 158 when it is checked alone under the same
  deck, at the same rule and place.
- **The sibling signed that stream off under an older deck.** Its own
  report at the pin reads `clean` under klt 0.7.0; the pinned deck models
  rules the stream does not meet.
- **This repo does not edit the cell** (DR-003), so the markers cannot be
  fixed here, and the assembly cannot reach `status: clean` without
  disposing of them.

What the PDK's own deck says. One run of `sky130A.lydrc` (klt 0.10.0
`--engine klayout`, standalone KLayout 0.30.12, deck
`sha256:81cf4f99…2372`) on the bare pinned stream:

| Rule (curated deck) | Count | PDK-native deck on the bare cell |
|---|---|---|
| `met1.enclosing_adjacent.via.1` | 61 | `via1.5a` 61, same marker positions |
| `met2.enclosing_adjacent.via.1` | 46 | `m2.5` 46, same marker positions |
| `poly.endcap.diff.1` | 45 | not reported |
| `psdm.width.1` | 3 | not reported |
| `rpm.width.1` | 3 | not reported |

107 of the 158 are therefore findings the foundry runset makes too: real
under-enclosure of via1 by met1 and met2, accepted knowingly. The other 51
were not reported by the native deck in that one run. That does not make
them false: it leaves a curated-deck over-approximation and a rule the
native deck does not evaluate equally open, and this record decides
nothing between the two.

The successor is clean. The sibling's `main` stream
(`67105a8dd507`, `sha256:d626061f…434c`) reports 0 markers under the same
deck and build. Moving the pin regenerates the analog layout and
everything bound to it, so it is its own work: #511.

## Decision

1. **The analog partition's item-3 evidence is the assembly's `klt drc`
   report run with `layout/analog/drc_waivers.json`.** It reads
   `status: clean`, 0 violations, 158 waived, `unused_waivers: []`.
2. **The waiver is exact.** One entry per cell definition and rule id,
   21 in all, each with a justification that says whether the PDK's own
   deck reports the rule. No globs, no cell-wide entry, nothing on a rule
   the vendored cell does not break.
3. **The waiver covers the vendored comparator's own markers and nothing
   else.** `klt drc` does not check this (2AMLogic/klayout-tools#9548);
   `layout/run_drc.py` does, and refuses to write or accept a report
   otherwise:
   - every waived marker is one of the bare cell's violations, at the same
     rule and place once moved to where the assembly places the cell
     (`route-summary.json` → `cells.xcmp`);
   - the bare-cell report is committed beside the assembly report and
     hashed the committed comparator stream;
   - every waiver entry matched a marker, and no (cell, rule) pair is
     waived that the markers do not name.
4. **One entry is filed under a cell of this block's own.** The bare
   cell's one unattributed marker, a `poly.endcap.diff.1` whose polygon
   reaches 0.13 um below the placed comparator's bounding box, is
   attributed by bounding-box containment to `GUARDRING__core`, the guard
   ring's container cell, which also holds this block's top-level wiring.
   The entry is admitted only by rule 3: the marker touches the placed
   comparator and the bare cell reports it at that place.
5. **Nothing is relaxed.** The deck is unchanged, no rule is dropped,
   `--rules` is not used, and the vendored stream is not edited.
6. **The claim states the waiver wherever it states the verdict**, and
   the coverage quote is graded: the manifest sets
   `require_coverage_disclosure`, so `klt signoff` renders item 3
   `unmet` / `coverage_undisclosed` the day the claim and the envelope
   disagree.

## Lapse

The waiver stops applying, and this record is discharged, when any of
these happens; each one fails `layout/run_drc.py --check` or CI until the
evidence is regenerated:

- the comparator pin moves (#511): the stream's hash changes, so
  `modulator.gds` and every report on it are regenerated, and the analog
  partition is re-cited with no waiver;
- the vendored cell's rule counts move, or it breaks a sixth rule: the
  bare-cell report no longer matches the waived markers;
- the assembly grows a violation of its own: nothing waives it, the
  report reads `violations`, and item 3 is `unmet`;
- the deck moves so that the cell alone no longer reports the same set.

## Alternatives considered

- **Edit the vendored stream here.** Rejected: DR-003 imports it by pin
  and never edits it; an edited copy is neither the sibling's cell nor a
  recorded design of this repo.
- **Move the pin now.** Rejected for this record, not for the project:
  it is the exit (#511), and it regenerates the analog layout, the item-1
  and item-2 envelopes and every bench bound to the comparator netlist.
- **A `foundry_cell_exceptions` entry.** Rejected: that exception is an
  operator ruling for unmodified foundry-library cells, and the
  comparator is a sibling project's generated cell. It would also not
  grade: the marker of rule 4 is not attributed beneath the cell.
- **Leave item 3 / analog `unmet` until the pin moves.** Rejected: the
  assembly's own geometry is clean and has been since #29, the failing
  geometry belongs to a pinned dependency, and a disclosed, gated waiver
  states exactly that. An `unmet` row would say no DRC evidence exists.

## Spec lines affected

None. No value of [`modulator-adc.md`](../modulator-adc.md) changes.

## Consequences

- T1 item 3 / analog reads `met` on a waived-clean report.
  `klt signoff`'s citation does not show that
  (2AMLogic/klayout-tools#9549), so `layout/README.md` carries the waived
  count and this record's number beside the verdict.
- The block ships a comparator layout with 107 under-enclosed via1
  positions unless #511 lands before tape-out. #511 is the risk's exit,
  not this record.
- The digital partition's report, committed at klt 0.8.0, was `met` while
  `klt drc --check` on it exited 3 (2AMLogic/klayout-tools#9550). It is
  re-run under the pin, and CI now runs `klt drc --check` on every cited
  DRC report.
- The assembled top is not covered: it does not exist until #122, and
  its DRC is #31's remaining item.
