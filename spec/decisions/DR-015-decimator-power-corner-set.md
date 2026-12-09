# DR-015: The decimator's power row is reported on the DR-008 corner set with its activity basis named; the other 35 DR-002 points are a declared gap for it too

- **Status**: proposed; ratified when the PR carrying it (issue #35) is
  Judge-approved and merged
- **Date**: 2026-12-09
- **Decided by**: Builder agent, issue #35
- **Extends**: [DR-008](DR-008-digital-timing-corners.md)'s corner set to
  the digital partition's power. DR-008's Decision is unchanged: it scopes
  *timing* results, and this record does not read power into it.

## Context

Spec row 13 asks that `P_dig`, the decimation filter's power on `VDDD`, be
"reported separately as `P_ana` ... never summed into it and never omitted".
No limit is set on it. §2 and [DR-002](DR-002-pvt-corners.md) give 45 points,
and `measurements/characterization.md` has carried the decimator table's
power row as pending since the item-5 tracker closed (DR-008 corrigendum 03
names #35 its owner).

No power bench existed. As of this record one does
([`../../layout/digital/power/`](../../layout/digital/power/README.md)):
`klt sta` runs OpenSTA's `report_power` on the routed DEF with the extracted
SPEF, once per input vector, and reads `estimated_power_mw`. Three facts
bound what it can report, each read on 2026-12-09 at `f907a83`:

1. **The liberty set is the same one DR-008 records.** `report_power` reads
   the library's internal-power and leakage tables, so it needs the same
   per-corner liberty file timing does. The pinned `sky130_fd_sc_hd` ships 18
   files and no more (DR-008's Context, re-listed from the install); six are
   below 1.60 V and two are CCS-noise twins, leaving the ten DR-008 declares.
   The bench reached those ten and no others: 10 of the 45 DR-002 points are
   reported and 35 are misses, each recorded with its reason
   (`power-decimator.json`, `points[]`).
2. **The activity is part of the number.** Power is switching plus internal
   plus leakage, and the first two scale with how often the nets toggle. At
   one corner the report gives 0.3510 mW under OpenSTA's built-in default
   activity and 0.5205 mW under the measured one. A `P_dig` without its
   activity basis is therefore not one number.
3. **The activity is a global model.** `klt sta` takes one activity and one
   duty for every pin (`constraints.power_activity`); it has no per-pin or
   per-instance input. The bench derives the pair from a zero-delay
   gate-level run of the routed netlist on each of the seven long
   transistor-level streams (`sim/modulator-tran/samples-long/`, 4096 clocks,
   source T). The seven pairs sit within 0.4 % of each other (activity
   0.3081–0.3091, duty 0.4891–0.4922), so `P_dig` at a liberty corner moves
   by under 0.2 % across them.

## Decision

### 1. `P_dig` is reported on the ten declared liberty corners

The corner set is DR-008's, each corner a stand-in for one DR-002 point by the
normative map in [`../../layout/README.md`](../../layout/README.md), which
this record does not duplicate. A point's own transistor-level vector is used
where the long record has one (five points), and the range over all seven
where it has none (five points), stated as such.

### 2. The other 35 DR-002 points are a declared, unclosable gap for power

They are recorded as not evidenced, on the ground DR-008 records for timing —
the pinned library cannot express them — and `measurements/characterization.md`
reads them that way citing this record. As in DR-008, no run can close the
gap under the pinned PDK and it reopens if a pin bump ships the files.

### 3. A reported `P_dig` names its activity basis

Beside the number: the vector's source and record length, and the model that
turned its toggles into the activity the power tool consumed. This is the
power counterpart of the SNDR convention in §1.2 of `modulator-adc.md`; a
`P_dig` without it is not evidence. The basis is a property of the evidence
and not a limit: a later bench with a finer activity model reports under its
own, named.

## Alternatives considered

- **Leave the power row pending.** Rejected. It would close with a record
  that covers ten corners, or stay open forever on a gap no run can close —
  the outcome DR-008 rejected for timing.
- **Derive liberty at the 35 points.** Rejected on DR-008's grounds: liberty
  this repo invented is what DR-002 rules out.
- **Report one number with no activity basis.** Rejected: the OpenSTA default
  and the measured activity differ by half again at the nominal corner.
- **Wait for a finer activity model before reporting anything.** Rejected.
  The global model is the tool's only input today; its limit is stated with
  the number, and stating a model's limit is not hiding a result.

## Spec lines affected

None. Row 13's limit is `P_ana`'s; `P_dig` is to be reported, and this record
says where and with what stated. §2 and DR-002 are unchanged.

## Consequences

- `measurements/characterization.md` reads the decimator's power like its
  Fmax: one `evidenced` row on the ten declared corners and one
  `declared-gap` row for the other 35 citing this record, which the item-8
  envelope binds by sha256.
- No T1 item grades power, so no verdict of record moves on this account.
- DR-008's Consequences bullet lists "the decimator power row pending" among
  the reasons the item-8 envelope stays `fail`. That clause is spent once the
  bench lands; the envelope stays `fail` for the `partial` rows it carries.
- The gap reopens with a PDK pin bump that ships liberty at the missing
  points, exactly as DR-008's does; the power bench then re-runs per corner.

## Provenance

- Verified against `origin/main` @ `f907a83`, 2026-12-09, by Builder on
  issue #35: the pinned install (`open_pdks f6eeac7…`, per `sim/pdk.json`)
  holds 18 `sky130_fd_sc_hd__*.lib` files, the ten declared ones among them;
  `layout/digital/power/power-decimator.json` reports 10 of 45 DR-002 points
  and records 35 misses; `uvx --from "klayout-tools==0.10.0" klt sta --help`
  documents `constraints.power_activity` as a global pair and "Not VCD/SAIF
  input".
- Precedent: [DR-008](DR-008-digital-timing-corners.md) for the corner set
  and the form of a declared gap; DR-008 corrigendum 03 for the power row's
  owner.
