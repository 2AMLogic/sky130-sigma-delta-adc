# Work Log

Chronological record of merged PRs and closed issues, maintained by the Guide role.

## Entries

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)

### 2026-12-28

- **PR #582**: chore(loom): resync installed Loom to v0.20.196

### 2026-12-27

- **PR #581**: chore(loom): resync installed Loom to v0.20.192

### 2026-12-26

- **PR #579**: chore(loom): resync installed Loom to v0.20.187
- **PR #578**: Share the LVS scratch compare and native check across the analog and top drivers
- **PR #577**: refactor: share decimator STA report input checks
- **PR #574**: feat(sim): record assembled-bias settling over the 45-corner grid and grade it against the DR-001 anchors
- **PR #573**: chore(loom): resync installed Loom to v0.20.186
- **Issue #576** (closed): Validate DEF, SPEF and corner identity once for decimator STA
- **Issue #575** (closed): Share LVS retry and freshness dispatch across the analog and top drivers
- **Issue #532** (closed): Assembled modulator biases each OTA at 2.5 uA, where the committed step leaves 2.2 % — settling records are at 5 uA

### 2026-12-25

- **PR #571**: chore(loom): resync installed Loom to v0.20.184
- **PR #569**: Repair the decimator's slow-corner electrical-rule violations (all but one net)
- **PR #568**: Remove layout/digital/run_drc.sh, superseded by layout/run_drc.py
- **PR #567**: layout: move placed-block bbox/ports() into layout_common.PlacedBlock
- **PR #564**: Run LVS on the assembled adc_top stream against a joined two-partition reference
- **PR #563**: Declare the decimator's block-boundary I/O timing budget (DR-019)
- **Issue #565** (closed): Remove layout/digital/run_drc.sh: superseded by layout/run_drc.py, and its default mode overwrites a historical report
- **Issue #566** (closed): Consolidate the duplicated placed-block bbox/ports() in gen_clkgen and gen_integrator into layout_common
- **Issue #559** (closed): Repair the decimator's max-capacitance and max-transition violations at the slow corners
- **Issue #558** (closed): Run LVS on the assembled adc_top stream against a joined two-partition reference
- **Issue #560** (closed): Declare the decimator's block-boundary I/O timing budget and time its 17 unconstrained outputs

### 2026-12-24

- **PR #555**: chore(loom): resync installed Loom to v0.20.176

### 2026-12-22

- **PR #553**: refactor(sim): derive transient and PEX scalar names from the cards
- **PR #551**: chore(loom): resync installed Loom to v0.20.165
- **Issue #550** (closed): Derive transient and PEX scalar measurement names from the modulator bench
- **PR #547**: chore(loom): resync installed Loom to v0.20.164

### 2026-12-19

- **Issue #301** (closed): judge.md's merge-tree conflict recipe silently reports zero conflicts on git >= 2.38

### 2026-12-17

- **PR #545**: Bump Repo Skills 0.26.1 -> 0.29.20

### 2026-12-16

- **PR #544**: chore(loom): resync installed Loom to v0.20.144
- **PR #542**: chore(loom): resync installed Loom to v0.20.136

### 2026-12-13

- **PR #540**: chore(loom): resync installed Loom to v0.20.125

### 2026-12-11

- **PR #536**: feat(sim): characterize nominal integrator settling at the shared OTA bias
- **PR #538**: fix: cite open characterization blockers for rows 2 and 3
- **Issue #537** (closed): Re-grade characterization rows 2 and 3 after #138's closure — main is red on the cited-issue gate (blocks PR #536)

### 2026-12-10

- **PR #535**: feat(sim): OTA resize stops 17 dB short of the DR-009 1/f line; 45-corner assembled grades (#143)
- **PR #530**: test(comparator-decision): trip probe saves cross-check mismatches
- **PR #534**: fix(comparator-decision): generate the unbracketed-corner pointers
- **Issue #138** (closed): First-integrator flicker noise: analysis, DR-009 allocation, and OTA resize screen
- **Issue #143** (closed): First integrator: evaluate an OTA resize against the §5.3 noise budget and re-run OTA-dependent benches
- **Issue #409** (closed): comparator-decision: test that the trip probe saves comparable mismatches
- **Issue #202** (closed): comparator-decision: make record.json's unbracketed-corner pointers regenerable from run_decision.py
- **PR #199**: comparator-decision: settle the sf/1.620V/-40C trip corner by measurement (DR-012, grounds reporting)
- **PR #175**: docs(spec): add DR-009 amplifier 1/f line to the 5.3 noise budget, total unchanged
- **PR #529**: feat(layout): move the comparator pin to 67105a8dd507 and end the DR-014 DRC waiver
- **Issue #150** (closed): comparator-decision: the trip staircase does not bracket the comparator's trip point at sf/1.620V/-40C
- **Issue #142** (closed): Decision record: add an amplifier 1/f line to the spec 5.3 noise budget without changing the 80 dB total
- **Issue #511** (closed): Bump the sky130-comparator pin: the successor layout stream is DRC-clean under the klt 0.10.0 deck, the pinned one carries 158 markers

### 2026-12-09

- **PR #528**: docs: re-grade item-8 row 14 after analog DRC closure
- **PR #525**: docs(spec): DR-017 declares digital-in-place post-layout grade a T1 item 7 gap
- **Issue #527** (closed): Re-grade item-8 envelope row 14 after #31's closure — main is red on the cited-issue gate (blocks PRs #525, #526)
- **PR #518**: feat(layout): parasitic-annotated decimator STA and P_dig bench (T1 item 5 digital)
- **PR #522**: feat(layout): gate and cite a waived-clean klt drc report for the assembled top
- **Issue #31** (closed): T1 item 3 (DRC clean): klt drc clean on both partitions and the assembled ADC, coverage quoted
- **Issue #524** (closed): run_drc.py: the top waiver gate's placement translation is only ever tested at a zero offset
- **PR #521**: fix(attest): drop closed #122 from row 14 Remaining and regenerate envelope
- **PR #519**: feat(layout): assemble the ADC top and decide the VDDA-to-VDDD crossing (DR-015)
- **PR #514**: feat: add analog-partition ERC supply evidence for T1 item 11
- **Issue #520** (closed): Re-grade characterization row 14 after #122's closure — main is red on the cited-issue gate (blocks PR #518)
- **Issue #122** (closed): Assembled ADC top: one stream with the modulator and the decimator placed per DR-004, and the VDDA to VDDD crossing decided
- **Issue #39** (closed): T1 item 11 (power delivery): klt erc supply spec for VDDA/VSSA and VDDD/VSSD, PDN and LVS power verdicts
- **PR #516**: fix(sim): modulator-pex append-only refusal and scoped baseline claim
- **PR #513**: feat(sim): post-layout klt pex of the modulator at the DR-002 anchors (T1 item 7, analog)
- **PR #512**: feat(layout): add T1 item-3 DRC evidence for both partitions (DR-014)
- **PR #510**: feat: add analog-partition LVS and refresh decimator LVS at klt 0.10.0
- **PR #508**: feat(layout): assemble the modulator layout per DR-004 and attest it as T1 item 2 (analog)
- **Issue #515** (closed): sim/modulator-pex: scope the schematic-leg-vs-baseline claim to the rows it covers, and refuse any existing --record-name target
- **Issue #32** (closed): T1 item 4 (LVS clean): klt lvs match of the modulator against its schematic and the decimator against its gate-level netlist
- **Issue #29** (closed): T1 item 2 (layout, analog partition): modulator layout per the DR-004 floorplan, generated GDS

### 2026-12-08

- **PR #507**: refactor(analog): share pin-header parsing and family bucketing in layout_common
- **PR #505**: fix(ci): run the layout/analog/clkgen test suites in check-ci.sh
- **PR #502**: refactor(layout): share orientation helpers between clkgen and integrator generators
- **PR #501**: chore(loom): resync installed Loom to v0.20.112
- **PR #498**: feat: generate the clkgen cell layout on the shared router
- **PR #497**: chore(loom): resync installed Loom to v0.20.108
- **Issue #504** (closed): Share extract pin-header parsing and family bucketing across the analog generators
- **Issue #503** (closed): layout/analog/clkgen tests are never run by CI: unittest discover -s layout/analog does not recurse into the cell directory
- **Issue #499** (closed): Consolidate duplicated orientation helpers between gen_clkgen and gen_integrator
- **Issue #121** (closed): Analog layout 3/3: generated GDS of the non-overlapping clock generator cell (clkgen)

### 2026-12-07

- **PR #495**: refactor(attest): retire check_analog_netlists.py for native klt netlist --check
- **PR #494**: refactor(analog): drop dead layout_common imports and their pin tests
- **PR #493**: feat(ci): gate the signoff record with klt --check and a pin check
- **PR #492**: chore(loom): resync installed Loom to v0.20.103
- **PR #491**: refactor: reuse shared request defaults in swing and modulator-tran
- **PR #488**: refactor(analog): pass the pinned routing column to the shared connectors
- **PR #486**: chore(loom): resync installed Loom to v0.20.101
- **PR #485**: chore: bump the klt pin to 0.10.0 and regenerate the envelopes and analog streams it touches
- **Issue #489** (closed): Keep OTA swing and modulator transient request defaults in the shared builder
- **Issue #487** (closed): Pass the integrator’s pinned routing column directly to the shared connectors
- **Issue #483** (closed): signoff.yml: use the pinned klt's native signoff --check for the verdict of record instead of the hand-rolled render-and-cmp, and run it in check-ci.sh
- **Issue #482** (closed): Drop the two re-export pin tests and the 11 dead imports they force into the analog layout generators
- **Issue #474** (closed): Retire check_analog_netlists.py now that klt pin is 0.9.2 (native --check suffices)
- **Issue #330** (closed): Bump the klt pin to the first release containing klayout-tools PR 6059, record the DR-008 re-read, and un-park #121 (clkgen layout)
- **PR #484**: test: drop "not committed yet" skip guards from evidence pins
- **PR #480**: refactor(layout): use klt's native drc --check/--rerun in run_drc.sh
- **PR #478**: refactor: share MiM riser routing in layout_common.Router
- **Issue #481** (closed): Drop the spent "not committed yet" skip guards: a missing record now skips six evidence pins green
- **Issue #479** (closed): run_drc.sh: use the pinned klt's native drc --check/--rerun instead of the hand-rolled re-run-and-compare (as run_lvs.sh and run_erc.sh do)
- **Issue #445** (closed): Consolidate duplicated MiM riser routing (connect_cap / connect) into layout_common.Router

### 2026-12-05

- **PR #473**: chore(loom): resync installed Loom to v0.20.92

### 2026-12-04

- **PR #471**: refactor(decimator): generate the cross-check tone tail with Model B
- **Issue #469** (closed): Use tone_input to generate the decimator cross-check’s six-period sine tail
- **PR #464**: fix(bmodel): analyse the full requested output record in model B
- **Issue #114** (closed): run.py analyses two output samples fewer than the record length it reports, so the tone is not coherent
- **PR #466**: chore(loom): resync installed Loom to v0.20.87
- **PR #115**: fix(spec): correct the section 5.1 ideal ceiling for the single-bit full-scale convention
- **Issue #345** (closed): DR-007 and spec §5.1 state the N = 16 quantizer-convention difference as 0.0003 dB; it is 0.00013 dB
- **Issue #108** (closed): Ideal B-model peak SNDR sits ~8 dB below the spec section 5.1 quantization-noise ceiling
- **PR #459**: chore(loom): resync installed Loom to v0.20.84

### 2026-12-03

- **PR #458**: feat(sim): record post-switch kT/C grid and pin its verdict
- **Issue #456** (closed): Re-run sampling-switch kT/C across DR-002 on the post-DR-010 integrator
- **PR #450**: chore(loom): resync installed Loom to v0.20.69

### 2026-12-02

- **PR #446**: fix: require both input lengths for span seed-spread records
- **Issue #437** (closed): Remove the pre-#306 fallback from the span seed-spread runner
- **PR #443**: fix: share simulation record helpers and isolate klt fixture lookups
- **Issue #442** (closed): Share klt_version, append-only output refusal, and db in settling_common; stop spawning klt in fixture tests
- **PR #439**: refactor(analog): share Router.columns and per-cell routing policies
- **Issue #400** (closed): Consolidate Router add_met1, add_met, and columns into layout_common.Router
- **PR #440**: fix: require a complete cocotb suite before recording RTL results
- **Issue #436** (closed): Share the cocotb result check so skipped RTL tests cannot count as passes
- **PR #430**: refactor(analog): hoist add_met1/add_met into layout_common.Router
- **Issue #404** (closed): Hoist duplicated add_met1/add_met from the two analog Router subclasses into layout_common.Router

### 2026-12-01

- **PR #406**: chore(loom): resync installed Loom to v0.20.59
- **PR #423**: refactor(sim): share one time_window mask helper across the three make_request benches
- **Issue #422** (closed): Share one ngspice time-window mask helper across the make_request benches; record why masked min/max copies must stay
- **PR #421**: fix(bmodel): keep make_item5_envelope stdlib-only and drop xcheck's unused datetime import
- **Issue #419** (closed): sim/bmodel import hygiene: make_item5_envelope.py now needs numpy to hash files, and xcheck.py imports datetime unused
- **PR #418**: refactor(sim): adopt the remaining shared helpers and drop dead bindings
- **Issue #417** (closed): Finish shared helper adoption and drop dead parameters/constants across sim/ and sim/bmodel/
- **PR #415**: test: share from-partials tests and patch hooks in runner_test_common
- **Issue #414** (closed): Finish consolidating duplicated RunnerCase hooks, --from-partials tests, and helpers into runner_test_common

### 2026-11-30

- **PR #411**: feat: fail CI when two decision records share a DR number
- **Issue #408** (closed): spec/decisions: three open PRs each claim DR-007 (and two claim DR-009) and the duplicate merges without a conflict
- **PR #412**: feat(sim/bmodel): add report-only code_sha256 drift checker for B-model records
- **Issue #410** (closed): B-model evidence records stamp a code_sha256 map that nothing verifies against the tree
- **PR #402**: chore: resync installed Loom surfaces

### 2026-11-26

- **PR #395**: fix: share the DR-002 anchor coverage gate between the anchor benches
- **Issue #393** (closed): Share DR-002 anchor validation between the modulator transient and OTA swing runners

### 2026-11-24

- **PR #371**: docs: drop ROADMAP's drifting status stamp; graded record states as-of-ness
- **Issue #370** (closed): ROADMAP.md's status stamp drifts while its counts are CI-gated
- **PR #390**: refactor: remove unused flat met1 placement list from production routers
- **Issue #367** (closed): Remove the write-only metal-1 placement list from the analog routers

### 2026-11-23

- **PR #386**: chore: remove unread sim/toolchain.json and point docs at checked tool-version lists
- **Issue #96** (closed): Remove sim/toolchain.json: a tool-version pin file that no code reads and that has gone stale
- **PR #383**: refactor: share every PDK-pin call site as settling_common helpers
- **Issue #376** (closed): Consolidate PDK-pin resolve_root and REFUSE blocks across 15 runners (re-file of #43)
- **PR #366**: refactor: share the settling measurement list in settling_common
- **Issue #95** (closed): Share the settling measurement list between the OTA and integrator benches: two copies, one already out of step with its request
- **PR #381**: test: sort the MiM riser ahead of the pad in the pin-label test
- **PR #379**: refactor(analog): consolidate net finishing, compose/DRC steps and MiM constants into layout_common
- **Issue #380** (closed): test_net_finishing: the label-plane ordering test does not pin the behaviour it names
- **Issue #377** (closed): Consolidate net-finishing, compose/DRC pipeline, and MiM constants across gen_ota_fd and gen_integrator
- **PR #375**: test: share corner and bitstream fixtures across B-model cross-check suites
- **PR #373**: refactor: adopt settling_common helpers in remaining sim runners, drop two dead parameters
- **PR #369**: signoff: cite 11.digital power-delivery evidence and grade it met
- **PR #368**: refactor: share the PDK pin check as settling_common.require_pinned_pdk
- **PR #365**: refactor(sim/bmodel): drop xcheck's duplicate git_state/write_record and unused run.load_params
- **PR #364**: test(verification): commit SDF-annotated decimator fv evidence, cite T1 item 7 digital
- **PR #362**: fix(fv): resolve decimator SDF fv cell models at run time
- **PR #361**: test: dedupe the module-by-path test loaders into shared helpers
- **Issue #374** (closed): Share the corner and bitstream fixtures in the B-model cross-check tests
- **Issue #372** (closed): Finish settling_common helper adoption in non-attested sim runners and drop two dead parameters
- **Issue #360** (closed): fv_sdf_request.json locates the PDK cell library by relative escape, not klt pdk find
- **Issue #358** (closed): Remove duplicate git_state/write_record in sim/bmodel/xcheck.py and unused run.load_params
- **Issue #355** (closed): Dedupe nine copies of the module-by-path test loader
- **Issue #333** (closed): T1 item 11, digital only: klt erc supply spec for VDDD/VSSD on the routed decimator, plus the P&R response, cited for 11.digital
- **Issue #162** (closed): T1 item 7, digital only: SDF-annotated klt functional-verification of the routed decimator, cited for 7.digital
- **Issue #81** (closed): Consolidate 7 copies of the klt pdk find lookup into one helper
- **PR #357**: test(attest): pin verify_issues()'s three-way gh classification offline
- **PR #342**: feat(pnr): commit post-route decimator.sdf, saved P&R response, and klt 0.9.2 GDS reproduction receipt
- **PR #359**: refactor: fold the four runners' multi-variant klt-sim loop into settling_common
- **PR #356**: fix(attest): exit 3, not a traceback, when item-8 checker cannot start gh
- **PR #352**: test: migrate the four unmigrated sim bench tests onto runner_test_common
- **Issue #43** (closed): Deduplicate PDK-pin helpers copy-pasted across three runners
- **Issue #218** (closed): Unit-test verify_issues()'s three-way gh classification (open / closed / could-not-run)
- **Issue #332** (closed): T1 item 7 digital, slice 1 of 2: one P&R re-run that commits decimator.sdf with its GDS reproduction receipt, so #162 fits a Builder step
- **Issue #354** (closed): Consolidate the multi-variant klt-sim submission and .partials/ loop into settling_common.py
- **Issue #328** (closed): Report exit 3 when the item-8 citation checker cannot start gh
- **Issue #350** (closed): Consolidate duplicate test helpers in 4 sim bench tests onto runner_test_common
- **PR #213**: ci: run the item-8 cited-issue check on every push and pull request
- **Issue #187** (closed): CI never runs item8_envelope.py --verify-issues, so characterization.md can cite a closed issue indefinitely
- **PR #348**: refactor(analog): consolidate collect_anchors and guard-ring sizing into layout_common
- **Issue #347** (closed): Consolidate duplicated collect_anchors and ring_params between gen_ota_fd and gen_integrator

### 2026-11-21

- **PR #344**: fix: ignore loom-daemon Codex account-ranking state via regenerated managed gitignore block
- **PR #343**: fix(sim): gate OTA swing records on a complete ota-gain reference
- **PR #341**: fix: fail run_erc.sh regeneration when klt erc exits 0
- **PR #339**: feat(layout): ERC supply evidence for the digital partition; keep the P&R response envelope
- **PR #336**: refactor(layout): run both generators' klt gen blocks through one shared runner
- **PR #334**: feat(sim): OTA swing/gain-compression bench across the DR-002 anchors (sim/ota-swing)
- **Issue #340** (closed): run_erc.sh exits 0 when klt erc exits 0, silently keeping the stale committed report
- **Issue #338** (closed): Compute the OTA swing gain comparison once and require all seven reference corners
- **Issue #337** (closed): Sync Loom's managed gitignore so check-main-clean accepts Codex account-ranking state
- **Issue #335** (closed): Reuse the OTA block generator for integrator devices and guard rings
- **Issue #331** (closed): OTA output swing and gain-compression bench across the DR-002 anchors (step 1 of the operator ruling on #148)

### 2026-11-18

- **PR #326**: ci: run the signoff check on merge_group events
- **Issue #325** (closed): Merge queue: add the merge_group trigger to the required-check workflow(s)
- **PR #323**: attest: hash the gate's command list - add scripts/check-ci.sh to item 10 hygiene
- **Issue #321** (closed): item-10 attestation no longer hashes the file holding the gate's command list (scripts/check-ci.sh)
- **PR #320**: bmodel: sweep the span seed spread over the landed long-record inputs
- **PR #317**: ci: single-source the tool-free gate in check-ci.sh; signoff.yml calls it
- **PR #316**: docs: cite the span-leg seed-spread record beside the span verdict
- **PR #314**: bmodel: record the span_10pct leg's seed-realisation spread at every DR-002 anchor
- **PR #306**: feat(cross-check): DR-001 corrigendum 01 — 4096-clock long-record T transient, in-band SNDR leg failing robustly at 5 of 7 anchors, indeterminate at tt and sf
- **Issue #319** (closed): Re-run the span_10pct seed-spread sweep over the long-record inputs once #306 lands
- **Issue #318** (closed): attestation: no regression test pins verify_issues' exit-3 'could not run' path
- **Issue #315** (closed): Cite the span-leg seed-spread record from measurements/characterization.md's span sentence
- **Issue #312** (closed): Single-source the local gate: signoff.yml calls scripts/check-ci.sh
- **Issue #311** (closed): DR-001 span_10pct leg: the B-side span's own seed-realisation spread (~13% on o2) exceeds its 10% gate
- **PR #310**: gate: run the klt signoff --check re-hash steps locally in check-ci.sh
- **Issue #308** (closed): No local gate catches a commit that touches an item-9 inventory file without regenerating the envelope

### 2026-11-17

- **Issue #169** (closed): Confirm klayout-tools#1962 actually describes the #121 blocker that parks analog items 2, 3, 4, 7, 11
- **PR #298**: docs: sync ROADMAP T1 counts and row states to the verdict of record, gate prose counts in CI
- **Issue #221** (closed): ROADMAP.md T1 counts and row 4 are stale vs the verdict of record; nothing in CI gates a prose count
- **PR #300**: docs: prune landed rows and stale klt-pin prose from ROADMAP's Now table
- **Issue #297** (closed): ROADMAP.md residual prose drift: Now-table rows for landed work and stale klt 0.8.0 pin mentions
- **PR #295**: docs: add DR-008 corrigendum 03 and re-point the STA-gap citation off closed #131
- **PR #292**: chore(loom): resync installed Loom to v0.19.1306
- **PR #289**: fix(integrator-layout): route sump/sumn as a matched pair, gating 3% symmetry
- **PR #291**: docs: re-point characterization's closed-#33 citations at open owners
- **PR #287**: docs: point GEOMETRIES comment at extract-device-count.json instead of stale counts
- **PR #285**: docs: refresh integrator section of layout/README.md from committed post-#274 artifacts
- **PR #283**: Regenerate the integrator layout for the #147 50-device netlist
- **PR #281**: test: re-derive the tg half-current sum on every committed probe row
- **PR #280**: fix: fail signoff gate when a tracked Python file cannot parse
- **PR #278**: fix: set the tg half-current sum bound to 1e-4 relative, clear of the print floor
- **PR #273**: ci: fail signoff on undefined names via pinned pyflakes
- **Issue #293** (closed): Closed-issue citations outside characterization.md: DR-008 consequence prose, item9-inventory, ROADMAP, and the #131 line-17 citation
- **Issue #284** (closed): The integrator's summing-node routing symmetry dropped from 3% to 9.3% when the #147 field widened, and nothing tracks recovering it
- **Issue #288** (closed): Re-grade characterization rows after #33's closure (curator verdict of record) — unblocks PR #213's cited-issue CI
- **Issue #286** (closed): gen_integrator.py's GEOMETRIES comment still says "44 devices cost 9 klt gen calls" (now 50 / 11)
- **Issue #282** (closed): layout/README.md's integrator section has been stale since #129 and nothing tracks it
- **Issue #279** (closed): switch-probe README overstates what the half-current sum check's tests pin
- **Issue #277** (closed): CI: the signoff pyflakes gate passes green on a Python file that cannot be parsed
- **Issue #275** (closed): switch-probe: the half-current sum refusal aborts a whole sweep at a tolerance that sits on the print-rounding floor
- **Issue #274** (closed): The committed integrator layout is stale against the #147 cell (50 devices vs the 44 it pins) and nothing tracks it
- **Issue #272** (closed): CI: add a pyflakes step — a NameError in a fleet-only runner path reached main and cost a completed batch run
- **Issue #33** (closed): T1 item 5 (corner verification): transistor-level PVT SNDR/power sweep of the modulator, plus decimator STA and klt functional-verification
- **PR #270**: feat(sim): retain the raw modulator-tran klt sim report and cite it for row 11
- **PR #269**: sim: probe the Sci top-plate hold, give Sci/Scr the PMOS half the sweep says they need
- **PR #268**: fix(design): make the Sin input gate a low-Vth pair, sized and graded per DR-010
- **Issue #263** (closed): T1 item 5 analog: retain a citable klt sim report for the modulator transient and cite rows 5, 11, 12, 13
- **Issue #147** (closed): Sci top-plate hold: 98% of the fs/1.620 V/-40 C sampling error at 0.6 V is Sci, not Sin, and Sci has never been probed
- **Issue #129** (closed): Sin pass gate: decide the remedy for the input-sampling error now that the grid exists (54.3% unsampled at ss/1.620 V/-40 C, and level-dependent)
- **PR #267**: docs: record the klt-pin reopen trigger's re-read at the 0.9.2 pin
- **PR #262**: refactor: share the --check CLI driver between the cell generators via layout_common.run_cli
- **PR #261**: docs: correct Router by_net comment; shared finish_trunks tags every cell's met2 trunks
- **PR #259**: fix: register manifests and sim/modulator-tran tool-free steps in check-ci.sh CHECKS
- **PR #255**: refactor: delegate runners' shas/load_partial/save_partial to settling_common
- **PR #247**: ci: collapse signoff.yml's two overlapping layout/analog test steps into one
- **Issue #258** (closed): Share the --check CLI driver between gen_integrator.py and gen_ota_fd.py: two ~145-line main() copies
- **Issue #253** (closed): Finish settling_common consolidation: drop hand-rolled shas/partial/sha256 copies in 4 runners
- **Issue #250** (closed): Record the DR-008 klt-pin re-read at the 0.9.2 pin (corrigendum 01's reopen trigger, fired by #244)
- **Issue #246** (closed): check-ci drift guard fails on main: manifests and sim/modulator-tran tool-free steps are not registered in CHECKS
- **Issue #239** (closed): layout_common.Router: by_net comment says the OTA cell's dict stays empty, but the shared finish_trunks tags every trunk
- **Issue #211** (closed): signoff.yml's two layout/analog unittest steps overlap: the DRC-guard step's test_*.py pattern already runs test_layout_common.py

### 2026-11-16

- **PR #256**: fix: fold SPICE continuation lines before parsing extracted X-devices
- **PR #244**: feat: per-corner model-B evidence and DR-001 cross-check for item 5 analog
- **PR #220**: chore(loom): resync installed Loom to v0.19.1302
- **Issue #204** (closed): parse_extract_devices silently drops an X-line whose model token sits on a SPICE continuation line
- **Issue #203** (closed): check-ci drift guard fails on main: the analog-generator test step (44e8cee) is not registered in CHECKS
- **Issue #128** (closed): T1 item 5 (analog 4/4): per-corner model B parameters, DR-001 cross-check on the anchors, and the item-5 analog citation
- **PR #249**: docs: add DR-008 corrigendum 01 — klt-pin scope of the characterize ground
- **PR #245**: fix(test): pin ota_fd merge counts to parser-independent check.expected
- **PR #130**: sim: extract Sin input-sampling completeness over PVT and its Ron-vs-input curve
- **Issue #227** (closed): DR-008's `klt characterize` rejection ground is pinned to klt 0.8.0 and goes stale at the next klt pin bump
- **Issue #210** (closed): test_layout_common.py mis-attributes check.found as a parser-independent source (it is parse_extract_devices' own output)
- **Issue #106** (closed): Input sampling switch Sin is ~46% incomplete near vcm at ss/1.620 V/-40 C
- **PR #242**: fix: regenerate item9 attest under the klt pin and document the rule
- **PR #156**: spec: record the digital-timing corner set and declare the 35-corner gap
- **Issue #223** (closed): item9-envelope provenance.klt_version now names an unpinned klt dev build; .github/klt-version pins 0.8.0
- **Issue #131** (closed): Decimator STA: 35 of the 45 DR-002 corners have no liberty file, and the block-boundary I/O timing budget is undeclared
- **PR #240**: fix: report a non-object manifest as a violation, not a traceback
- **PR #238**: refactor: unify connect_met1, finish_trunks and add_shape into the shared Router base
- **PR #235**: fix: treat a non-object cited JSON file as provenance-less in content-hash check
- **PR #149**: feat(sim): short full-modulator transient bench on the DR-002 anchor set
- **Issue #237** (closed): check_content_hashes.py: a non-object manifest top level crashes check_manifest with a traceback
- **Issue #234** (closed): check_content_hashes.py: a cited JSON file whose top level is not an object crashes provenance_input_hash
- **Issue #201** (closed): gen_ota_fd/gen_integrator: two of the seven kept Router overrides differ only by a default budget and a one-sided message, and finish_trunks disagrees on a zero-height trunk
- **Issue #125** (closed): T1 item 5 (analog 1/4): short full-modulator transistor-level transient on the DR-002 anchor set, with power and swing limits
- **PR #222**: fix: enforce both directions of the manifest content_hash iff invariant
- **Issue #215** (closed): check_content_hashes.py enforces only half the documented content_hash "if and only if" invariant
- **Issue #216** (closed): Merge pipeline stalled: strict required-status-checks policy blocks every behind PR and nothing updates them
- **Issue #224** (closed): ngspice_version() has no committed test for its no-argument path, the one three probe runners use
- **Issue #225** (closed): Move duplicated assert_drc_clean into layout_common: two byte-identical copies in the analog generators
- **Issue #146** (closed): ota_fd layout: MiM plate orientation differs from the netlist's terminal order for one cap group; README row table quotes ring extents
- **Issue #153** (closed): Two more ngspice-version lookups could reach settling_common.ngspice_version() (log-first variant)
- **Issue #155** (closed): Manifest content_hash for item8-envelope.json is stale, and the field's meaning is undefined for a generic envelope
- **Issue #163** (closed): README status and maturity position are stale: state what the verdict of record says, and re-attest item 10
- **Issue #182** (closed): Share the Rect/Anchor/Router classes copy-pasted between gen_ota_fd.py and gen_integrator.py
- **Issue #186** (closed): Pin klayout in the --check uvx resolution: the gate degrades to CANNOT VERIFY on the next klayout release
- **Issue #190** (closed): comparator-decision: pass_criterion prose claims a +/-3.5 mV span requirement that bracketed() does not enforce
- **Issue #191** (closed): layout/analog/layout_common.py has no CI-executed test: the parsers behind both cells' device-count evidence are never run by signoff.yml
- **Issue #192** (closed): sim/ota-settling/request.json is intentionally stale: record-pinned; regeneration drifts by capacity_wait_s
- **Issue #198** (closed): DR-006's Consequences bullet is stale: it says record.json predates the gap line, but the committed record carries it
- **Issue #212** (closed): Share the unmeasured/corner_set/call test helpers: three near-identical copies in sim/ test benches
- **Issue #226** (closed): layout_common's router/DRC-spacing core has no CI-executed test: #191 closed the gap for the parsers only
- **PR #231**: test: pin ngspice_version()'s no-argument path in NgspiceVersion
- **PR #229**: refactor: dedupe assert_drc_clean into layout_common
- **PR #177**: fix(manifest): drop the unverifiable item-8 content_hash pins and gate the pin invariant
- **PR #180**: docs: README status matches the verdict of record; item-10 envelope re-attested
- **PR #195**: comparator-decision: state the trip gate as implemented in pass_criterion
- **PR #197**: refactor(layout): share the Rect/Anchor/Router core via layout_common
- **PR #205**: test: CI-execute layout_common's extracted-netlist parsers with captured klt fixtures
- **PR #206**: docs(spec): corrigendum for DR-006's stale record.json Consequences bullet
- **PR #207**: ota_fd: emit row extents from place_rows, requote the README table, record the cap-plate LVS probe
- **PR #208**: refactor(sim): fold the log-first ngspice version lookup into settling_common.ngspice_version()
- **PR #214**: test(sim): share one unmeasured/corner_set/call fixture harness across the benches
- **PR #217**: test: guard every committed record's request_sha256 pin from orphaning
- **PR #219**: fix: pin the klayout axis in the --check gates' uvx resolution
- **PR #228**: test: pin layout_common's Rect/Router geometry core with 26 unit tests

### 2026-11-15

- **PR #193**: refactor(sim): share one measurement-dict helper across the six benches
- **Issue #185** (closed): Share the measurement-dict helper e(): six identical copies in sim/*/make_request.py
- **PR #181**: refactor: share the .partials/ sha staleness gate in settling_common.py
- **Issue #174** (closed): Consolidate the triplicated .partials/ staleness gate into settling_common.py
- **PR #200**: test: dedupe the by-path module loader into runner_test_common.load_runner
- **Issue #165** (closed): Two by-path runner loaders remain in sim/ after #152: test_settling_common.py and comparator-decision/test_run_decision.py
- **PR #189**: fix(layout): abort the analog generator flows on a non-clean klt drc verdict
- **Issue #164** (closed): gen_integrator.py records klt drc but never asserts it, so a regeneration can emit a DRC-dirty stream with exit 0
- **PR #196**: docs: grade characterization row 9 evidenced per DR-006, drop stale #18 citation
- **Issue #170** (closed): characterization.md row 9 still cites #18 as pending, but #18 closed completed and DR-006 ratified the reading
- **PR #188**: feat(layout): klt lvs the routed decimator against its as-built netlist and grade 4.digital met
- **Issue #161** (closed): T1 item 4, digital only: klt lvs the routed decimator against its as-built netlist and cite it for 4.digital
- **PR #184**: fix: evaluate gen --check at the klt build recorded in the cell's own provenance
- **Issue #172** (closed): gen_ota_fd.py --check cannot pass: the committed ota_fd.gds no longer reproduces under a newer klt
- **PR #179**: refactor: share the layout/analog generator plumbing in one layout_common module
- **Issue #176** (closed): Share the plumbing copy-pasted between gen_ota_fd.py and gen_integrator.py: four identical helpers, and two extract parsers that have already drifted
- **PR #178**: fix: one column-reservation site; route summaries report reserved met2 columns
- **Issue #168** (closed): gen_ota_fd.py: one column-reservation site, and a met2_columns that does not count met2 columns (117 vs 105)
- **PR #167**: fix(pnr): refuse on the PDK stamp klt actually records, and test it
- **Issue #158** (closed): run_pnr.py's PDK-pin refusal can never fire: it reads a top-level `pdk.version` that klt reports do not have
- **PR #160**: docs: roadmap as of 2026-11-13
- **PR #154**: evidence(sta): grade the decimator with a propagated clock, not an ideal one
- **Issue #136** (closed): Decimator STA: cite the propagated-clock run so the hold verdict includes clock-tree latency
- **PR #145**: refactor(sim): share the SPICE joiner, figure-of-merit block, deck fill and baseline read across the issue #92 probe runners
- **Issue #105** (closed): Share the pasted helpers in the issue #92 probe runners: three copies of the SPICE line joiner, two of the figure-of-merit block

### 2026-11-14

- **PR #173**: refactor(layout): drop the never-called mcon spacing guard and the wrong DELIVERABLES tuple
- **Issue #166** (closed): Remove the never-called mcon/met2 spacing guard and the wrong DELIVERABLES tuple from gen_ota_fd.py
- **PR #171**: sim: measure the integrate-phase noise where it accumulates, and split it per device
- **Issue #140** (closed): First-integrator amplifier noise: sampled-data-correct referral of 1/f noise and a per-device flicker/thermal split (sim/integrator-noise)
- **PR #159**: feat(layout): generate the SC integrator cell GDS with the OTA instantiated
- **Issue #119** (closed): Analog layout 2/3: generated GDS of the SC integrator cell with its capacitors and switches
- **PR #157**: test(sim): share one klt-sim runner harness across the two benches
- **Issue #152** (closed): Share the two klt-sim runner test harnesses: RunnerCase and the issue #94 admission test class are copied per bench
- **PR #151**: sim: measure the comparator's decision time, offset, hysteresis and kickback over the DR-002 grid
- **Issue #127** (closed): T1 item 5 (analog 3/4): comparator decision time, systematic offset and hysteresis in the modulator over the 45-corner grid
- **PR #139**: feat(sim): extract OTA DC gain and integrator thermal noise over the 45-corner grid
- **Issue #126** (closed): T1 item 5 (analog 2/4): OTA DC gain and integrator thermal noise over the 45-corner grid, as model B parameters
- **PR #134**: feat(signoff): bind a not_applicable record to T1 item 6 (digital)
- **Issue #123** (closed): T1 item 6 (digital partition): hash-bound not_applicable statement for decimator spec rows 6-10
- **PR #133**: chore: drop never-matched build ignores, ignore the cocotb runners' scratch
- **Issue #103** (closed): Prune .gitignore rules that match nothing, and ignore the build scratch the cocotb runners actually leave

### 2026-11-13

- **PR #144**: ci: fetch full history so the pre-#92 fixture comparison runs
- **Issue #120** (closed): Make the pre-#92 fixture check run in CI: it is skipped on every run because the checkout is shallow
- **PR #141**: feat(layout): generate the ota_fd OTA cell GDS from the netlist
- **Issue #118** (closed): Analog layout 1/3: generated GDS of the fully-differential OTA cell (ota_fd)
- **PR #135**: feat(ci): run the tool-free signoff checks in the local check:ci gate
- **Issue #104** (closed): Make npm test run the tool-free tests CI already runs: check:ci parses two JSON files and runs no tests
- **PR #132**: feat(verification): grade decimator timing at ten liberty corners and cite item 5 digital
- **Issue #124** (closed): T1 item 5 (digital): klt sta on the routed decimator across the sky130_fd_sc_hd corners, plus a klt functional-verification report
- **Issue #27** (closed): T1 item 1 (design sources, analog partition): xschem schematic and derived netlist of the 2nd-order switched-capacitor modulator
- **PR #116**: feat(attest): attest the analog design sources for T1 item 1
- **Issue #42** (closed): T1 item 1 (analog 4/4): attestation inventory, manifest evidence, regenerated verdict
- **PR #112**: feat(bmodel): stamp a code_sha256 map in every B-model evidence writer
- **Issue #110** (closed): B-model records stamp a dirty base commit, not the code that produced the number
- **PR #111**: feat(sim): extract the integrator charge-injection residual and correct the sqrt(W L) argument
- **Issue #102** (closed): Extract integrator charge injection after the #92 PMOS switch halves
- **PR #109**: fix(bmodel): drop the ENBW factor from sndr_db and regenerate the B evidence
- **Issue #107** (closed): B-model SNDR estimator reads 3.0 dB high: sndr_db applies an ENBW factor to a lobe-summed signal
- **PR #100**: refactor(attest): move item-10 inventory and envelope under attestation/
- **Issue #91** (closed): Fold attest/ and evidence/ into attestation/: three directory conventions for one kind of file
- **PR #99**: fix(integrator): give the vcm switches a low-Vth PMOS half so the cell settles at 1.620 V
- **Issue #92** (closed): Integrator cell does not settle at Vdda=1.62 V (0/15 corners, both load variants): diagnose, then fix the OTA or the switches
- **PR #98**: test(sim): refuse a settling record built on a failed submit, and cover the record-validity gates
- **Issue #94** (closed): Settling runner: fixture test for measurements_present(), and surface a failed submit that fell back to a cached partial
- **PR #93**: feat(sim): record 45-corner integrator settling over PVT and extract the B-model settling budget
- **Issue #53** (closed): Settling of the SC integrator with ota_fd over PVT (OTA gm margin at beta 0.50)
- **PR #89**: docs: record klt netlist --check result for vendored comparator
- **Issue #60** (closed): Close klt netlist --check for vendored comparator.sch (needs xschem >= 3.4.5)

### 2026-11-12

- **PR #87**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-07

- **PR #84**: Bump Repo Skills 0.25.1 -> 0.25.10

### 2026-11-06

- **PR #83**: feat(layout): klt drc the routed decimator and grade 3.digital met
- **Issue #82** (closed): T1 item 3, digital only: klt drc the routed decimator GDS and cite it for 3.digital

### 2026-11-01

- **PR #78**: fix: refresh item-9 attestation envelope for updated response.py hash
- **Issue #77** (closed): main red: item-9 attestation drifted (response.py hash stale after DR-006)
- **PR #75**: test(decimator): end-to-end B-bitstream check and re-recorded row 9 floor
- **Issue #74** (closed): DR-006 follow-ups: record the 75 dB 'row 9 elsewhere' line durably; row 9 evidence column claims B evidence that does not exist
- **PR #23**: docs(spec): grade decimation stopband (row 9): 90 dB in alias bands, 75 dB floor elsewhere, DR-006
- **Issue #18** (closed): Spec owner: confirm row 9 stopband reading (alias bands vs every frequency fout-BW..fs/2)
- **PR #72**: Bump Repo Skills 0.24.7 -> 0.25.1

### 2026-10-28

- **PR #68**: feat(measurements): characterization report with item-8 envelope and CI re-check
- **Issue #67** (closed): T1 item 8 (characterization report): per-row characterization report with decimator Fmax/area/power and a klt signoff --attest 8 envelope

### 2026-10-27

- **PR #65**: feat(layout): reproducible routed GDS and item-2 envelope for the decimator
- **Issue #30** (closed): T1 item 2 (layout, digital partition): place-and-route of the decimator on VDDD/VSSD, committed routed GDS
- **PR #63**: refactor: share klt sim runner and request builder across settling benches
- **Issue #57** (closed): Consolidate duplicated klt-sim runner logic in sim/*-settling
- **PR #59**: feat(design): add clkgen, vendored comparator and top-level modulator schematic
- **Issue #41** (closed): T1 item 1 (analog 3/4): clock phases, pinned comparator import, top-level modulator schematic
- **PR #46**: feat: attest digital T1 item 1 with committed synthesized decimator netlist
- **Issue #28** (closed): T1 item 1 (design sources, digital partition): commit the decimator gate-level netlist and attest the RTL + netlist inventory
- **PR #58**: feat(design): linear resistive CMFB sense and doubled tail/branch currents close OTA step settling at 45 corners
- **Issue #51** (closed): OTA: CMFB sense and branch currents fail the 45-corner step-settling record
- **PR #56**: feat(sim): add integrator+ota_fd settling bench and 45-corner runner
- **PR #52**: feat(sim): OTA step-settling bench with failing 45-corner record
- **PR #47**: feat: attest T1 item 9 testbench inventory with klt signoff --attest
- **PR #54**: feat(design): add fully-differential SC integrator with 1-bit feedback DAC
- **Issue #48** (closed): Follow-on from PR #45: OTA slew-rate risk (~10 V/us vs 0.45 V per-side worst-case step)
- **Issue #36** (closed): T1 item 9 (testbenches shipped): testbench inventory over the smoke, model B, decimator and modulator benches, attested with klt signoff --attest 9
- **Issue #40** (closed): T1 item 1 (analog 2/4): SC integrator and 1-bit feedback DAC, schematic and netlist
- **PR #45**: feat(design): add fully-differential folded-cascode OTA with CMFB
- **PR #44**: feat: attest T1 item 10 repo hygiene with klt 0.8.0 and refresh README
- **Issue #38** (closed): T1 item 1 (analog 1/4): fully-differential OTA with CMFB, schematic and netlist
- **Issue #37** (closed): T1 item 10 (repo hygiene): README status and full reproduction, hygiene inventory attested with klt signoff --attest 10
