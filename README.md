# sky130-sigma-delta-adc

A switched-capacitor delta-sigma ADC on
[SkyWater sky130](https://github.com/google/skywater-pdk), the 130 nm open
PDK — an oversampling modulator of switched-capacitor integrators and a
single-bit quantizer, followed by a digital decimation filter — designed by
AI agents driving [klayout-tools](https://github.com/2AMLogic/klayout-tools),
xschem + ngspice on the analog side and cocotb + Icarus, Yosys/OpenROAD on
the digital side.

**Status: spec ratified, full modulator simulated at seven corners.**
The behavioural modulator model (B)
and the decimation filter RTL are verified and recorded. The transistor-level
schematics and netlists of the OTA, integrator, clock generator and modulator
top are in `design/`; the three analog layout cells, the assembled
`modulator` layout and the routed decimator GDS are committed under
`layout/`; and the sub-blocks carry 45-corner transistor-level
records under `sim/`. The 4096-clock full-modulator simulation gives an
in-band SNDR at each of the seven DR-002 anchor corners. The behavioural
and transistor-level results differ by more than the 3 dB tolerance at
five anchors across all 20 noise seeds. At the typical (tt) and slow-fast
(sf) anchors, agreement depends on the seed. The 80 dB target remains
unverified. [Simulated cross-check results](sim/bmodel/xcheck-record-long-dc-excluded.json).

**Built agent-native.** Every specification, decision record, testbench, and
line of documentation here is produced by AI agents working from a ratified
spec and an append-only evidence trail — not human-authored work that agents
merely assisted with. Verification is the product: every claim traces to a
recorded result under PVT corners. Where the agents hit friction with the
open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction is
filed as a public issue against the tool itself, so the fix benefits everyone
using sky130, not just this repo.

## Why this block, on this PDK

The program's converters so far are Nyquist-rate SAR ADCs, which trade
resolution for capacitor matching. A delta-sigma converter makes the
opposite trade: it buys resolution with oversampling and noise shaping, so
its accuracy rests on integrator settling, switch charge injection, kT/C
noise, and the digital filter, not on a matched capacitor array. That moves
the hard part from layout matching to verification.

Verification is the honest centerpiece. A resolution claim needs a long
record — tens of thousands of output samples, each made of many modulator
clocks — and a transistor-level transient run of that length is expensive
in ngspice. How the evidence is split between a behavioural modulator model
and transistor-level runs, and how the two are reconciled, has to be stated
before any number is.

The block is also genuinely mixed-signal. The decimation filter is a
synthesized digital block on the same die, and its switching noise sits next
to the most sensitive analog nodes in the design.

## Scope

- **In scope**: the switched-capacitor modulator (integrators, quantizer,
  feedback DAC, clock generation with non-overlapping phases) and the
  decimation filter to the output word rate.
- **Not in scope**: the voltage reference and bias generation, which are
  inputs at the block boundary, and any anti-alias filtering ahead of the
  sampler beyond what the modulator itself provides.
- **Same-PDK siblings**: `sky130-opamp` (integrator amplifier),
  `sky130-comparator` (quantizer), and `sky130-bandgap` (reference) build
  sub-blocks this converter needs on this PDK. Adopt them or record why not;
  do not size a second one by accident. `sky130-sar-adc` is a different
  converter architecture, not a duplicate.

## Target specification

The ratified target specification is [`spec/modulator-adc.md`](spec/modulator-adc.md):
bandwidth, SNDR, modulator, OSR and clock, output, input range, supply and
analog power, and signoff, each as target / fallback / stretch with its
rationale and the evidence type that backs it. The decision records behind
it are in [`spec/decisions/`](spec/decisions/) (index:
[`spec/README.md`](spec/README.md)). The headline is unchanged: **80 dB SNDR
in 20 kHz** is the target, 70 dB the fallback, 90 dB the stretch. All
figures are simulated; none is measured.

| # | Parameter | Target | Fallback | Stretch |
|---|---|---|---|---|
| 1 | Signal bandwidth | 20 kHz | 10 kHz | 50 kHz |
| 2 | Peak SNDR over BW (simulated) | ≥ 80 dB | ≥ 70 dB | ≥ 90 dB |
| 3 | Modulator | 2nd-order, single-bit, SC | same | higher order or multi-bit |
| 4 | OSR | 128 | 256 | 64 |
| 5 | Modulator clock | 5.12 MHz | 5.12 MHz | 6.4 MHz |
| 6 | Output word rate | 80 kSps | 40 kSps | 200 kSps |
| 12 | Supply | 1.8 V ± 10 % | same | same |
| 13 | Analog power | ≤ 1 mW | ≤ 2 mW | ≤ 0.5 mW |

Rows are numbered as in the spec; the full table is there.

Maturity ladder: spec ratified → behavioural modulator and decimation filter
verified → transistor-level modulator simulated across PVT → layout
DRC/LVS-clean → post-layout re-verification → shuttle seat → measured
silicon. **Current position: spec ratified; behavioural modulator model and
decimation filter verified; transistor-level sub-blocks designed and recorded
across the DR-002 grid, with the analog modulator layout and the routed
decimator committed and both partitions LVS-clean against their netlists and
DRC-clean under the pinned deck (no waiver since the comparator pin moved, DR-018) and checked for supply structure by `klt erc`. The
full-modulator SNDR cross-check is recorded at seven anchors. The assembled
top and silicon measurements are still pending.**

## T1 evidence

The block's T1 tier state is graded by `klt signoff`, not read by hand. The
manifest is [`manifests/sky130-sigma-delta-adc.json`](manifests/sky130-sigma-delta-adc.json);
the verdict of record is
[`manifests/sky130-sigma-delta-adc.signoff.json`](manifests/sky130-sigma-delta-adc.signoff.json).
CI re-grades the manifest with the `klayout-tools` version pinned in
[`.github/klt-version`](.github/klt-version) and fails when the committed
record no longer reproduces (`klt signoff --check`, which names the drifted
fields) or when the record's `build.version` is not that pin.
The committed verdict grades 22 T1 rows — 11 items across the analog and
digital partitions — as 16 met, 1 not applicable and 5 unmet; the per-item
state is in the record.
Regenerate it with `python3 -I scripts/artifacts.py --render`. This runs
the pinned grader and keeps verdicts with unmet items.

[Stored revisions](manifests/artifacts.md) take precedence over any older
checkout bytes. The [selection](manifests/artifacts.json) is currently
empty. Once it names an output, grading and byte checks require access to
the artifact broker. The GDS reproduction checks can compare digests
offline when their generator inputs are available.

A manifest `content_hash` pin follows one invariant: a citation declares a
pin if and only if the cited file carries `provenance.input.content_hash`,
and then the pin equals it; a `not_applicable` `spec`/`statement` binding
instead pins the cited file's own sha256. Pins are per-entry claims, not
unique values — two entries may cite different files that attest the same
declared input.
[`manifests/check_content_hashes.py`](manifests/check_content_hashes.py)
asserts this in CI, in both directions (issues #155 and #215): a pin the
cited file cannot verify, and a missing pin where the file carries one,
both fail. `klt signoff` grades a pin it cannot verify as
`unverifiable_provenance` rather than comparing bytes, and while
an item also fails its own check that refusal never surfaces — so the
manifest is checked where the files it cites live.

## Repo layout

```
spec/          ratified spec + decision records
design/        modulator schematics / netlists (xschem)
rtl/           decimation filter and control
sim/           PDK/tool pins, modulator testbenches + PVT corner results (ngspice)
verification/  cocotb testbenches for the decimation filter
layout/        GDS + DRC/LVS reports (klayout-tools driven)
measurements/  T1 item-8 characterization report (simulated; measured data lands at tape-out)
attestation/   derived attestation envelopes (items 8, 9 and 10)
manifests/     the signoff manifest and its rendered verdict of record
scripts/       CI helper scripts
```

## Reproduce

The PDK revision is pinned in [`sim/pdk.json`](sim/pdk.json). Tool versions are
in the checked lists: the klayout-tools pin in
[`.github/klt-version`](.github/klt-version), the versions the benches were
attested with in
[`attestation/item9-inventory.json`](attestation/item9-inventory.json)
(`pins.tools`), and the version each run observed in that run's record. Each
PDK-dependent runner exits `2`
and refuses to run if the PDK's `SOURCES` stamp differs from the pin. The smoke
flows are fixtures ("smoke fixture, not design") that prove the toolchain runs
on the pinned PDK.

```
ciel enable --pdk-family sky130 f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7   # PDK, once
klt pdk find --pdk sky130A                                                 # confirm resolution
uv venv .venv && uv pip install --python .venv/bin/python numpy==1.26.4 cocotb==2.1.0

# smoke fixtures
python3 sim/smoke/run_smoke.py                       # analog: ngspice, tt/27 C/1.8 V
.venv/bin/python verification/smoke/run_smoke.py     # digital: cocotb + Icarus + klt synthesize

# behavioural modulator model B (numpy only; no EDA tools)
.venv/bin/python -I -m unittest discover -s sim/bmodel -p 'test_*.py'
.venv/bin/python -I sim/bmodel/run.py --params sim/bmodel/ideal.json   # appends a record

# decimation filter
.venv/bin/python verification/decimator/response.py       # spec rows 8-9, analytic; no EDA tools
.venv/bin/python verification/decimator/run_synth.py      # + cocotb RTL sim + klt synthesize
```

Committed records: `sim/smoke/record.json`, `verification/smoke/record.json`,
`sim/bmodel/records/*` (append-only; each `run.py` run adds one) and
`verification/decimator/record.json`. The smoke runners and `run_synth.py` add
`--record` to regenerate theirs. The smoke flows and `run_synth.py` need
`ngspice`, `iverilog`, `yosys` and `klt` on `PATH`; the unit tests and
`response.py` need only Python and numpy.

The transistor-level benches — OTA settling, integrator settling, charge
injection, comparator decision, OTA gain and integrator noise — each have
their own runner (`sim/<bench>/run_*.py`) and README with the run command;
[`sim/README.md`](sim/README.md) is the index. A full DR-002 grid (5 process
x 3 temperature x 3 Vdda) is one `klt sim` request per bench and runs on the
batch fleet; `--probe` runs one corner locally. The layout flows — decimator
place-and-route and STA, the analog cell generators with their DRC and
device-count reports — are documented in
[`layout/README.md`](layout/README.md).

The T1 item 10 (repo hygiene) attestation is derived, not asserted:

```
uvx --from "klayout-tools==$(cat .github/klt-version)" klt signoff --attest 10 \
    --inventory attestation/item10-inventory.json \
    --check attestation/item10-envelope.json
```

`--check` never rewrites the envelope: when a PR edits a file the envelope's
hygiene hashes pin (e.g. `.github/workflows/signoff.yml` or this README),
it reports the stale hash and exits 3. Regenerate and commit the envelope in
the same PR with the write form `-o`, which re-runs the inventory's
`local_only` audit checks and so needs Python and numpy:

```
uvx --from "klayout-tools==$(cat .github/klt-version)" klt signoff --attest 10 \
    --inventory attestation/item10-inventory.json \
    -o attestation/item10-envelope.json
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
