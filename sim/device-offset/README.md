# Device input offset under sky130 mismatch

This bench extracts the input-referred offset of the vendored comparator and
one integrator OTA at VCM = 0.9 V. It reports schematic simulation in volts
and Model B units. It uses the pinned sky130A PDK from `sim/pdk.json`.

## Input nulls

Each search alters one independent differential source inside the same
ngspice process and mismatch draw. Its initial range is ±80 mV and each
final bracket is at most 10 µV wide.

- **Comparator.** The bench precharges the clocked latch, holds a DC input
  through the rising clock edge, and reads the differential output 80 ns
  into evaluation. Each output drives an ideal 5 fF load. Two searches find
  the inputs where the output difference crosses −VDDA/2 and +VDDA/2.
  The interval from the last definite negative to the first definite positive
  includes any unresolved region between these two levels.
- **OTA.** An ideal 5 µA source biases one OTA per DR-005 corrigendum 02.
  Differential unity feedback keeps the output in range around its own
  common mode. The actual differential input equals the trial voltage minus
  the output difference. At the trial voltage where the outputs are equal,
  the feedback term vanishes. Bisection thus brackets the differential input
  null, including finite OTA gain in the solve.

The record uses the negative of the input-null midpoint as additive offset.
It gives the worst sample half-bracket beside each sigma. A misplaced bracket,
failed solve or missing draw prevents publication of that population. The
runner reports the affected sample indices and retains the attempt under the
campaign directory. Widen an inadequate search range and repeat with the same
seed and population so the outliers remain represented.

## Campaign and records

The pilot estimates each device's offset standard deviation at all seven
DR-002 anchors with 32 draws per anchor. The production sample uses an
independent seed and 200 draws at TT and that device's two highest-sigma
non-TT pilot anchors. These are empirical rankings with sampling uncertainty.
The mismatch-off control repeats eight seeds at the three production anchors
with `mc_mm_switch` set to zero through `mismatch_scale`. Its resolved
offset must be identical across draws at each anchor.

At TT, each attribution run enables mismatch for one named device group with
64 draws. The deck generator takes the device cards verbatim from the current
subcircuit and exposes them at top level for klt's instance selection. It
checks that the groups partition the entire DUT. The record ranks groups by
their offset variance and reports their members. The ranking includes the
effect of the rest of the circuit on each group's offset. Interactions can
make the isolated variances non-additive.

All populations include the sample mean, sample standard deviation (n−1
denominator), standard errors and signed sample offsets in index order.
The mean SE is s/√n. The sigma SE uses the independent-normal approximation
s/√(2(n−1)). Each request records its base seed and uses klt's point-scoped
sample seeds. Each run preserves klt's device-family coverage. A family with
unknown activity, including an unverified MIM capacitor family, is marked as
uncovered.

The record's `model_b` object contains the converted distributions and the
sign and gain derivations. One FS unit corresponds to 1.2 V differential.
Each sampled stage-1 signal and DAC capacitor transfers the OTA summing-node
displacement once per clock, giving a nominal coefficient of 0.5 + 0.5.
Model B accepts this ideal stage-1 contribution in `ci_offset`. It has no
separate stage-2 offset parameter. Use a device draw as a static offset over
each converter simulation.

## Reproduction

Use ngspice 47 and a klt client supporting batch per-instance mismatch gating
(bench and request checks used klt 0.10.14). On a host with the batch-submit
profile, from the repository root, give the prepared inputs a fresh directory
and the append-only record an unused filename.

```sh
python3 -I sim/device-offset/prepare.py /tmp/offset-589
python3 -I sim/device-offset/run_campaign.py /tmp/offset-589 sim/device-offset/records/offset-589.json
```

The runner submits through `klt sim --backend batch`. Repeating the second
command reuses completed reports with matching request and deck hashes.
The run directory holds the generated requests, klt logs and compressed
per-sample reports. The completed record binds the source netlists, PDK,
requests and reports by SHA-256 and lists the batch job IDs. A separate
single-draw probe checks the bench wiring without creating a campaign record.

```sh
python3 -I sim/device-offset/prepare.py --probe /tmp/offset-589-probe
klt sim /tmp/offset-589-probe/comparator-probe.json
klt sim /tmp/offset-589-probe/ota-probe.json
```
