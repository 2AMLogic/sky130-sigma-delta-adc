# DR-008 corrigendum 04: the `klt characterize` rejection's combinational-arcs clause no longer holds at the 0.10.0 pin

- **Status**: factual corrigendum to DR-008; records the klt-pin reopen
  trigger's second discharge, at the first released pin whose `klt
  characterize` Scope includes the sequential arcs the first ground said the
  tool cannot produce. It is **not** a spec change: it sets no value,
  changes no limit, and re-decides nothing. DR-008's `## Decision` section
  is unchanged and remains in force, and the rejection it documents still
  stands — on its second and third grounds.
- **Date**: 2026-12-07
- **Discharges**: the reopen trigger that DR-008 corrigendum 01
  (`spec/decisions/DR-008-corrigendum-01.md`) appended to DR-008's
  `## Consequences`, for the pin move `0.9.2` → `0.10.0` (issue #330).
  DR-008 itself is left byte-identical to its ratified version — it is bound
  into `attestation/item8-envelope.json` by sha256 precisely so it stays
  that way; no envelope regeneration is needed here, and this corrigendum
  is not an envelope-cited file.

## The trigger fired

Corrigendum 01's trigger requires a re-read of the first ground of the
`klt characterize` rejection whenever `.github/klt-version` changes,
recorded with the klt version observed and the date. The pin moved
`0.9.2` → `0.10.0` (issue #330, the first release containing
2AMLogic/klayout-tools PR 6059), so the trigger's exact condition is met
and this record is its second discharge (the first is corrigendum 02, at
the `0.9.2` pin).

## The re-read

Re-read 2026-12-07 at **klt 0.10.0** — the released version the pin now
records, run in a throwaway environment (`uvx --from
"klayout-tools==0.10.0" klt characterize --help`; `klt --version` →
`klt 0.10.0`; `git_tag` `v0.10.0`, `git_commit`
`9152898a2cde84ba0ec2d95b1053ba3274053108`). The Scope sentence is:

> Scope: one corner per invocation; every combinational timing arc, plus -- for a cell declaring `cell.clock_pin` (edge-triggered) or `cell.enable_pin` (level-sensitive latch) -- clock-to-output and enable-to-output arcs (issues #4755, #5521), a latch's transparent data-to-output arcs, and setup/hold constraint arcs for each pin in `cell.constrained_pins` (issue #4756), and -- for a clocked cell declaring `cell.async_pins` -- async set/reset arcs with their recovery/removal constraints (issue #5520). Still not emitted: the `ff`/`latch` state groups, latch time borrowing, min-pulse-width.

## What this changes about the first ground

DR-008's first ground has two clauses, "**combinational arcs only**" and
"**one corner per invocation**". At the `0.10.0` pin:

- **"Combinational arcs only" no longer holds on a released pin.** For a
  cell whose request metadata declares `cell.clock_pin` (edge-triggered) or
  `cell.enable_pin` (level-sensitive latch), `klt characterize` now emits
  clock-to-output and enable-to-output arcs, a latch's transparent
  data-to-output arcs, and setup/hold constraint arcs for each pin in
  `cell.constrained_pins` — the register-to-register setup and hold arcs
  DR-008 said were "exactly what it cannot produce". For a clocked cell
  declaring `cell.async_pins` it also emits async set/reset arcs with
  their recovery/removal constraints (issue #5520), two arc families
  corrigendum 01's dev-build re-read still listed as not emitted. The
  clause is therefore a statement about the `0.8.0` and `0.9.2` pins
  (corrigenda 01 and 02), not about the pin this repo now records.
- **"One corner per invocation" still holds**, so the second ground of the
  rejection (fleet cost: 35 corners of the cells a 5 390-instance design
  uses is a large fleet job) is unchanged.
- **Still not emitted** at `0.10.0`: the `ff`/`latch` state groups, latch
  time borrowing and min-pulse-width.
- Corrigendum 01 observed the expanded Scope on a `0.9.3.dev*` host build
  and corrigendum 02 showed released `0.9.2` still prints the `0.8.0`
  Scope line. This re-read settles the remaining question: the sequential
  arcs are a behaviour of a **released** klt, `0.10.0`.

## The rejection still stands

DR-008's `## Decision` — the ten shipped `sky130_fd_sc_hd` liberty
corners, the other 35 DR-002 points as a declared, unclosable gap, and
the block-boundary I/O budget at the assembled top — stands exactly as
ratified, and the "derive the missing 35 corners" alternative stays
rejected. Its third ground is decisive and is not a function of the tool
version: a derived library is liberty **this repo invented**, which
DR-002 rules out ("none may be invented"), and an interpolated or
characterized 1.98 V file would still be the weakest possible evidence at
the one point where the declared set is most exposed. The second ground
is unchanged by anything quoted above.

Nothing in this record licenses deriving the 35 corners or widens the
declared set. DR-008's `## Consequences` already name the only route by
which the gap may close — "a future record may close the gap by a route
this one rejects (vendor-supplied liberty at the missing points, or a
characterization flow whose output the spec accepts as evidence)". Whether
`0.10.0`'s sequential arcs are output the spec could accept as evidence is
that future record's question: it is a spec decision under DR-002, not a
factual corrigendum, and no such record is proposed here.

The trigger remains armed for the next pin change, exactly as
corrigendum 01 wrote it.

## Provenance

- Verified against `origin/main` @ `dce61ad`, 2026-12-07, by Builder on
  issue #330: `.github/klt-version` reads `0.9.2` there and `0.10.0` in
  the change carrying this record; `uvx --from "klayout-tools==0.10.0"
  klt characterize --help` prints the Scope sentence quoted above (quoted
  unwrapped; the terminal rendering re-wraps it by column width); `uvx
  --from "klayout-tools==0.9.2" klt characterize --help` still prints
  `Scope: one corner per invocation, combinational arcs only.`;
  `sha256sum spec/decisions/DR-008-digital-timing-corners.md` =
  `9fe14c8771e8d077bc477ca63832ca995a5ce635e891779f2c7ced387a5acd2d`,
  identical to the hash corrigendum 03 recorded;
  `python3 -I attestation/item8_envelope.py --check` passes with DR-008
  byte-identical and no envelope regeneration.
- Precedent: DR-008 corrigendum 01 (issue #227, PR #249), corrigendum 02
  (issue #250) and corrigendum 03 (issue #293) — factual corrections are
  recorded beside the record, never in it.
