# DR-017: The post-layout grade with the decimator in place (DR-004 item 5, row 14) is a declared gap for T1 item 7, not evidence

- **Status**: proposed; ratified when the PR carrying it (issue #35) is
  Judge-approved and merged
- **Date**: 2026-12-09
- **Decided by**: Builder agent, issue #35
- **Extends**: [DR-004](DR-004-mixed-signal-floorplan.md) item 5. DR-004's
  Decision is unchanged: this record says which part of that grading plan the
  toolchain can evidence today and which part it cannot, and does not relax it.

## Context

DR-004 item 5 plans the post-layout grade as: extract parasitics from the full
layout with the digital block placed, simulate the modulator with a digital
activity vector (the decimation filter switching on a modulator bitstream) at
the [DR-002](DR-002-pvt-corners.md) anchors, compare against the pre-layout
run, and report rows 2 and 13 as "post-layout simulated". Row 14 of the spec
asks for the same. The question left open by #513 and #518 was whether that
grade is evidenced or a declared gap. Read on 2026-12-09 at `c995214`:

1. **What exists.** `layout/top/adc_top.gds` and `layout/top/assembly.json`
   (#122, closed as completed) place the modulator and the routed decimator in
   one stream. `sim/modulator-pex/report.json` (#513) is `klt pex` of the
   modulator stream alone at the seven DR-002 anchors, `body_bias.status:
   biased`. `layout/digital/sta-spef-decimator.report.json` and
   `layout/digital/power/` (#518) are the decimator's own parasitic-annotated
   timing and `P_dig`.
2. **What no `klt` verb can do.** The gap was filed as
   `2AMLogic/klayout-tools#9559` (friction protocol): in testbench mode
   `klt pex` runs one testbench byte-for-byte on both legs, so a digital
   aggressor cannot be added to the extracted leg alone; `klt extract
   --parasitics` is scoped to one top cell with no coupling across the
   boundary between two placed cells and no substrate network. That issue
   closed through its PR #9570 (merged 2026-12-09), which did **not** build a
   route: it added a way for a manifest to declare `spec_rows."7"` gaps beside
   a passing `pex` citation and grades the item `unmet` /
   `partial_coverage` rather than `met`.
3. **The pin does not carry that form.** `.github/klt-version` is `0.10.0`
   (released 2026-12-05); PR #9570 merged after it. A `spec_rows."7"` key
   graded under the pin is not part of what the pin documents, so this repo
   does not add one to the manifest.

## Decision

1. **The mixed-signal reading of T1 item 7 is a declared gap in this repo, not
   evidence.** The post-layout grade with the decimation filter in place and a
   digital activity vector (DR-004 item 5, spec row 14) is **not evidenced**,
   and none of the committed reports is cited as if it were. `7.analog` keeps
   citing `sim/modulator-pex/report.json` as what it is: the modulator
   extracted alone, without its neighbour.
2. **Nothing is simulated to cover it.** No ad hoc deck is hand-built to add
   switching current to the extracted netlist: the `klt pex` envelope the
   grader accepts for item 7 could not carry it (it would be a result outside
   any graded report), and the activity vector for `P_dig` in #518 is one
   activity and one duty per stream applied by `klt sta`, which is not a
   current waveform at the analog block's boundary. Substituting either for the
   grade would read a different quantity as this one.
3. **Characterization says so.** `measurements/characterization.md` row 14
   names this record's path for the digital-in-place part, and the item-8
   envelope binds `measurements/characterization.md` by `report_sha256`, so
   the reference is tamper-evident; this record's own bytes are not bound by
   the envelope (its generator harvests no path from a row's Remaining cell).
   Row 14 stays `partial`; it is not promoted.
4. **The manifest declaration waits for the pin.** When `.github/klt-version`
   moves to a release that grades `spec_rows."7"`, the same change declares
   the row (the justified form, citing this record as the rationale artifact
   and the issue below as the one that would close it) and regenerates the
   verdict of record. Until then item 7 (analog) is graded by `7.analog`
   alone, which is `unmet` / `check_failed` for row 11 (#148), and this record
   is the prose that says the digital-in-place claim is not made.
5. **It reopens** when `klt` gains an aggressor stimulus on the extracted leg
   or a multi-cell extraction with cross-cell coupling and substrate network.
   Then the grade is run per DR-004 item 5 at the DR-002 anchors against the
   pre-layout run and reported as post-layout simulated, with record length
   and activity vector named. A failed cross-check there is a finding.

## Alternatives considered

- **Declare the row in the manifest now.** Rejected: the pinned `klt` 0.10.0
  does not grade it (a declaration it silently ignores is the failure the
  declared-gap form exists to prevent). Item 4 above carries it to the pin
  bump.
- **Build the aggressor deck by hand and cite it as evidence.** Rejected, per
  Decision 2: it would be a simulated number outside any graded envelope, on a
  quantity (coupling through a substrate the extractor models as one tied net)
  the extraction cannot represent.
- **Wait with no record.** Rejected: leaving the question open-ended is how a
  gap reads as pending work that someone owes. It is a limit of today's tools,
  stated with its reopening condition.
- **Relax DR-004 item 5.** Rejected: the plan stands; this record only says it
  is not yet executable.

## Spec lines affected

None. Row 14's wording and DR-004's grading plan are unchanged.

## Consequences

- No verdict of record moves: item 7 (analog) stays `unmet` with
  `check_failed`, item 7 (digital) stays `met`.
- `measurements/characterization.md` row 14 and `layout/README.md` cite this
  record; the item-8 envelope is regenerated.
- Row 2's post-layout long-record cross-check is a separate gap owned by #290,
  and row 11's failure by #148; neither is changed here.

## Provenance

- Verified against `origin/main` @ `c995214`, 2026-12-09, by Builder on issue
  #35: `layout/top/adc_top.gds` and `layout/top/assembly.json` exist; #122
  is closed; `.github/klt-version` reads `0.10.0`; `klayout-tools` v0.10.0
  was published 2026-12-05 and PR #9570 merged 2026-12-09T07:29:48Z (`gh`).
- Upstream: `2AMLogic/klayout-tools#9559`, PR #9570.
