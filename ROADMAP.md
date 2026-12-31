# Roadmap

A second-order, single-bit switched-capacitor delta-sigma ADC with its decimation
filter on sky130, carried to T1 (sim-validated) evidence as graded by `klt signoff`.

Every figure is simulated; none is measured. The verdict of record is
[`manifests/sky130-sigma-delta-adc.signoff.json`](manifests/sky130-sigma-delta-adc.signoff.json)
and wins over this file. Tracking issue: #3 (its hand-kept checklist is stale).
`WORK_PLAN.md` is the label-generated queue; this file gives the order and why.

## Where it stands

`klt signoff` (pinned klt 0.10.0) grades 22 rows, 11 items by two partitions:
**16 met, 1 not applicable, 5 unmet.**

| T1 item | Analog (modulator) | Digital (decimator) |
|---|---|---|
| 1 Design sources | met: `design/attest/item1-analog-envelope.json` (#116) | met |
| 2 Layout | met: `layout/analog/modulator.gds` (#29; envelope `design/attest/item2-analog-envelope.json`) | met: `layout/digital/decimator.gds` |
| 3 DRC clean | met: `layout/analog/drc-modulator-20261229T202618Z.report.json` (#31, #511, #588; no waiver, DR-018) | met: `layout/digital/drc-decimator-20261229T202618Z.report.json` (#31, #588) |
| 4 LVS clean | met: `layout/analog/lvs-modulator.report.json` (#32) | met: `layout/digital/lvs-decimator.report.json` (#82) |
| 5 Corner verification | unmet (`check_failed`): envelope fails row 11 (integrator swing, #148) | met at ten liberty corners (#132; parasitic-annotated in #35); 35 DR-002 points uncovered, #131 |
| 6 Monte Carlo | unmet: #34 | not applicable, hash-bound statement (#134) |
| 7 Post-layout | unmet: #35 | met per signoff. All 8 functional tests passed on the #588 gate netlist. Partial SDF annotation added zero delay ([run report](verification/decimator/fv-sdf-decimator.report.json), #162). |
| 8 Characterization report | unmet (`check_failed`): rows still `partial`/`pending` in `measurements/characterization.md` | same envelope |
| 9 Testbenches shipped | met | met |
| 10 Repo hygiene | met | met |
| 11 Power delivery | met: `layout/analog/erc-modulator.report.json` with the LVS report (#39) | met: #588 ERC, LVS, and recovered P&R power audit on the reproduced route (#333, #588) |

Evidence on `main` that does not yet move a row:

- Spec ratified, decision records DR-001 to DR-006 (`spec/`). Behavioural model B:
  ideal peak SNDR 86.26 dB (`sim/bmodel/records/`), after the estimator fix of #109
  and the full-record analysis window of #114 (86.17 dB before it).
- Transistor-level schematics and netlists of the OTA, integrator, clock generator
  and top-level modulator (`design/`); the comparator is imported from
  `sky130-comparator` by pinned commit (`reuse.lock.json`, DR-003).
- 45-corner records: OTA settling (`sim/ota-settling/`), integrator settling after
  the low-Vth PMOS switch halves (#93, #99), charge injection (#111), and comparator
  decision time, offset, hysteresis and kickback (#151).
- `ota_fd` generated GDS, DRC-clean on the curated deck, device count matching the
  netlist (`layout/analog/ota_fd/`), built at the CI pin
  (`.github/klt-version`; regenerated there by #330).

## Now (can start today, or already in a pull request)

| What | Done when | Issue | State |
|---|---|---|---|
| Comparator trip staircase that brackets at sf/1.620 V/-40 C | DR-012 records the historical 44/45 grid and the lack of an offset bound at this corner. On the revised modulator the original sweep brackets it at clocks 8 and 19 (`trip-probe-i150-d07a9014.json`, one corner). | #150 | PR #199 in review |

## Next (unblocked by a named item above)

- **Item 5, analog**: #125 to #128 landed and #33 closed; the item stays
  `unmet` while the committed envelope fails row 11 (integrator swing, #148)
  and the DR-001 cross-check gap keeps row 2 uncovered. #34 (Monte Carlo) follows.
- **First-integrator noise**: sampled-data referral of 1/f noise (#140, after #126),
  a 1/f line in the spec 5.3 budget by decision record (#142, after #140), then the
  OTA flicker fix and re-run of the OTA-dependent benches (#143). Parent #138: the
  cell misses the 5.3 thermal budget by 16 to 18 dB at all 45 corners.
- **Sampling switches and swing**: remedy for the `Sin` sampling error (#129) and a
  probe of the `Sci` top plate (#147), after #106; integrator swing against spec
  5.4 (#148), after #125.
- **After the modulator layout** (#29): DRC of the assembled top (#31, on
  `layout/top/adc_top.gds`), post-layout `klt pex` with the decimator in place (#35; the modulator alone and the decimator's own SPEF STA are recorded). Power delivery
  (#39) is met in both partitions; the assembled top's own supply check
  follows #122, whose stream now exists.
- **Comparator pin move** (#511, done, DR-018): the comparator is pinned at `67105a8dd507`, the DR-014 DRC
  waiver is discharged, and the analog layout and the evidence bound to it are regenerated.
- **Decimator electrical rules** (#559, #588). The route carries a 0.5 ns max-transition
  constraint derived from the measured tt-to-ss slew ratio
  ([DR-020](spec/decisions/DR-020-decimator-electrical-rules.md), proposed).
  Parasitic-annotated STA reports zero max-transition and max-capacitance violations
  across all ten declared corners. The power records, standalone SDF export, and recovered P&R power
  audit cover the #588 route. The full in-flow P&R response remains historical at #559.
  All 8 functional tests passed on the #588 gate netlist. The SDF export contains
  14,167 `INTERCONNECT` entries, all zero-delay. The interconnect-only mode excluded
  14,933 `IOPATH` cell-delay entries. The report records 924 `TIMINGCHECK` sections
  dropped due to Icarus's timing-check limitation. The SDF contributed zero delay
  to the functional run ([gate-level report](verification/decimator/fv-sdf-decimator.report.json)).
  Under DR-021 (#562), `din` hold closure at the two slow 1.60 V corners remains provisional.
- **Item 8**: turns `met` only when rows 1 to 3, 5 and 11 to 14 of
  `measurements/characterization.md` leave `partial`/`pending` (#34, #35).

## Later (each needs its question answered first)

- **Does the transistor-level modulator reach 80 dB?** Model B reaches 86.26 dB
  ideal (86.17 dB on the shorter pre-#114 window), and PR #115 puts the corrected
  ceiling at 88.2 dB at -6 dBFS; the noise miss (#138) and the swing finding (#148)
  both spend that margin.
- **How do `bs` and the clock cross from `VDDA` to `VDDD`?** Answered by DR-015 (#122): no
  level shifter while both rails are one supply, the decimator's own root clock buffer is
  the buffer on `VDDD`, and the bitstream crosses once on a `vssa` shield. That record
  leaves three questions open: the rail difference (#39), the coupling grade (#35), and the
  block-boundary I/O timing budget (DR-008 item 3; proposed in DR-019, with `din` hold open in #562).
- **How is digital timing graded at the 35 DR-002 points with no liberty file?**
  `sky130_fd_sc_hd` ships no `sf`/`fs` corner and nothing above 100 C (#131).
- **Which klt pin grades the analog layout?** Settled by #330: the `ota_fd` and
  `integrator` streams are regenerated at the CI pin (`.github/klt-version`), so an
  item-2 analog envelope can cite them against the repo pin once #29 assembles them.

## Blocked and waiting

- **PR #115 (DR-007, spec 5.1 ceiling correction)**: approved, held because merging
  ratifies a decision record; it waits on a maintainer and is stale against `main`.
  Holds #108 and #114 (coherent record length in `run.py`).
- **#121 clock generator cell GDS**: parked on
  [klayout-tools#1962](https://github.com/2AMLogic/klayout-tools/issues/1962):
  `klt gen-compose` cannot wire a multi-unit `mos_array` row into a logic gate. The
  alternative (draw the intra-gate wiring with `klt draw`, under a decision record)
  needs a maintainer decision. This is the one external blocker on #29, and through
  it on analog items 2, 3, 4, 7 and 11.
- **Cleanup proposals awaiting a maintainer ruling**: #95, #43; #81 waits on #43, #153 on PR #145.
- **klayout-tools#5550**: the functional-verification report carries no provenance
  block, so the manifest pins no `content_hash` for that citation.

Which open issues are ready for a builder is the label-generated queue in
`WORK_PLAN.md`, regenerated from the forge labels; this file asserts no snapshot
of that state here. The holds above need a human decision, not a label change.

## Not planned

- Voltage reference and bias generation: inputs at the block boundary (DR-005).
- Anti-alias filtering ahead of the sampler beyond what the modulator provides.
- A comparator designed here: it is imported from `sky130-comparator` at a pinned
  commit (DR-003, `reuse.lock.json`).
- Relaxing a ratified spec row to close a gap; changes go by a new decision record.
