# DR-011: Model B analyses the full requested output record

- **Status**: proposed; ratified when the PR carrying it (issue #114) is
  Judge-approved and merged
- **Date**: 2026-12-04
- **Decided by**: Builder agent, issue #114
- **Supersedes**: the measured `sinc^3` figures
  [DR-007](DR-007-single-bit-ideal-ceiling.md) reports for the −6 dBFS run,
  which were taken on a window two samples shorter than the record. DR-007's
  Decision, its closed-form figures, its brick-wall reading and its half-scale
  headroom figures stand; DR-007 itself is left as ratified. No ratified row
  value changes.

## Context

`sim/bmodel/run.py` asked for `--record-len N` output samples and recorded
`record_len: N`, but handed the FFT N − 2 of them. `sndr.sinc3_decimate`
returns `(len(y) - len(kern)) // decim + 1` samples for a kernel of
`3*decim - 2` clocks, and `model.tone_input` generated exactly
`(N + 8) * decim` clocks: enough for N settled samples after the eight
discarded for start-up only if the filter consumed no tail.

At the ideal −6 dBFS point, N = 2^16, source B, simulated (verified
2026-12-04 at `90a2a53`, NumPy 1.26.4, by wrapping `sndr.sndr_db` and
counting the samples it received):

```
requested          65,536 output samples
analysed           65,534   = out[8 : 8 + 65536], clipped
tone               1639 cycles over 65,536 samples = 1638.95 in the window
bin bandwidth      1.220740379 Hz   = 80000 / 65534
peak SNDR          86.170506374 dB
```

Two things were wrong. `record_len` and `bin_bw_hz` in the record disagreed
about N. And the tone, placed by `sndr.odd_cycles` on an odd bin of an
N-point FFT, was no longer coherent in the window actually analysed, which
§1.2 requires ("coherent sampling of the input tone to an integer number of
cycles in the record", a power-of-two record of at least 2^16 for B). The
4-term Blackman-Harris window and the ±4-bin lobe exclusion absorbed most of
the leakage, so the error was small, but it grew with the tone: +0.0003 dB at
−60 dBFS and +0.0925 dB at −6 dBFS.

DR-007 measured the window effect directly on the −6 dBFS stream (its
"window-length comparison": +0.092488 dB) and left the runner unchanged so
that its decomposition stayed the figure `run.py` recorded, noting that
#114 tracks the length `run.py` uses.

## Decision

1. **The runner supplies the filter tail.** `model.tone_input` takes
   `tail_out`, output periods appended past the analysed clocks at the same
   frequency and phase, with jitter drawn for them as for every other clock.
   `run.py` generates two (`FILTER_TAIL_OUT`). At decimation 64 the last
   analysed sample needs `2*decim - 2` = 126 clocks past the analysed window;
   two whole output periods are 128. The eight-output warm-up is unchanged,
   and `tail_out=0` keeps the old clock count for callers that want it.
2. **A short window is an error.** `run.settled_record` checks the length of
   the stream it is about to measure and raises `ValueError` when it holds
   fewer than `WARMUP_OUT + n_out` samples, so a later change to the filter
   or the tone builder cannot shorten the FFT silently.
3. **Records name the window.** Every `run.py` record carries
   `analysed_samples`, `tone_cycles_in_analysed_window` and
   `filter_tail_clocks` beside `record_len`; `bin_bw_hz` is
   `fout / analysed_samples`.
4. **The decomposition measures the same window.** `ceiling_gap.py`'s
   primary `sinc^3` path is `run.run_point`'s record, bit for bit. The
   separate `sinc3_coherent` reading #115 added to price the short window is
   removed with the short window. The brick-wall comparison keeps its clock
   interval.
5. **Citations follow the figures** (below): §5.1's −6 dBFS `sinc^3` figure,
   the ideal row-2 note in `measurements/characterization.md`, the constants
   in `sim/bmodel/test_bmodel.py`, and the settling-threshold evidence, which
   is re-recorded under a fresh filename.

### Routes rejected

- **State the analysed length in the record and keep the figure.** The
  record becomes honest and the window stays wrong: 65,534 samples for a
  2^16 request, with a tone that is not coherent in it, against both halves
  of §1.2. The issue offered this as the alternative; rejected.
- **Generate `3*decim - 2` clocks, the tail the issue first sized.** 190
  clocks also work, but the minimum is `2*decim - 2`: output sample k reads
  clocks `decim*k` to `decim*k + 3*decim - 3`, and the last analysed sample
  starts at `(N + 7)*decim`. Two whole output periods cover it, and keep the
  tone builder's unit the output sample. For a fixed input and noise realization through
  the last required clock, all tails of at least 126 clocks yield identical
  samples. The ideal simulation meets that condition. With both jitter and
  kT/C noise enabled, changing the tail length shifts the noise draws.
- **Change `sinc3_decimate` to return more samples.** The filter, its length
  and the decimator structure are out of scope (#114), and the RTL-model
  cross-check (`verification/decimator/bmodel_xcheck.py`) slices the same
  decimator by its own discard policy.
- **Re-record the seven-corner sweeps and the charge-injection runs.** They
  are pre-#114 readings and are identified as such where cited, and their
  within each set, both sides use the same estimator and 65,534-sample window. The
  corner parameters are invalidated by the open #148 and #138, and the
  charge-injection parameters are re-extracted under #266 (DR-010); the
  re-runs belong to that work.

## Figures that moved

All source B, simulated, ideal parameters, 4-term Blackman-Harris, band
0–20 kHz, DC bins 0–4 and tone bins 1635–1643 excluded, N = 2^16, tone
2000.73 Hz, OSR 128. Old: 65,534 analysed outputs, 1638.95 cycles,
1.220740 Hz/bin. New: 65,536 analysed outputs, 1639 cycles, 1.220703 Hz/bin.

| Quantity | Old (dB) | New (dB) | Δ (dB) |
|---|---:|---:|---:|
| Peak SNDR, −6 dBFS, `run.py` | 86.170506 | 86.262995 | +0.092488 |
| `sinc^3` reading of the same stream, `ceiling_gap.py` | 86.170506 | 86.262995 | +0.092488 |
| Brick-wall reading of the same stream | 85.020369 | 85.020369 | 0 |
| Deficit against spec §5.1 as written (94.245716) | 8.075210 | 7.982722 | −0.092488 |
| 1. formula full-scale convention | +6.020600 | +6.020600 | 0 |
| 2. single-bit loop | +3.204747 | +3.204747 | 0 |
| 3. `sinc^3` decimator | −1.150137 | −1.242625 | −0.092488 |
| Fold prediction minus measured `sinc^3` | +0.082737 | −0.009751 | −0.092488 |

The whole amplitude sweep of the ideal record moved, by less at lower
levels where less tone leaks: −60 dBFS +0.000302, −50 +0.000081, −40
+0.000345, −30 +0.000555, −24 +0.002727, −18 +0.009649, −14 +0.025849, −12
+0.034455, −10 +0.059078, −8 +0.072780, −7 +0.079169, −6 +0.092488 dB. The
peak stays at −6 dBFS, the top of the sweep.

The brick-wall path already spanned exactly 1,639 cycles, so it did not
move, and neither did the fold prediction (86.253243 dB) or the
describing-function cross-check (84.542742 dB). What moved is the residual
between the fold prediction and the measured `sinc^3` reading: DR-007
reported it as +0.08 dB and named the short window as a likely part; on the
full window it is −0.010 dB. Adding alias powers omits the cross terms between their
complex amplitudes. This could contribute to the residual. The predictor
also windows the input before frequency weighting, while the direct path
filters through 126 extra clocks before windowing the decimated output.
The comparison measures the combined difference.

At N = 2^13, where the unit tests run, the three terms are now
+6.02 / +3.20 / −1.33 dB (they were +6.02 / +3.20 / −1.24 on the short
window); the requested-length dependence of the decimator term stays 0.09 dB.

Records (append-only; the old ones are kept as recorded):

- Old ideal run: `sim/bmodel/records/20261113T142853Z-f8b2fa44.json`, last
  reproduced as `20261130T201422Z-f8b2fa44.json` and
  `20261203T200546Z-f8b2fa44.json`.
- Old decomposition: `sim/bmodel/records/20261203T200537Z-ceiling-gap-f8b2fa44.json`.
- New ideal run: `sim/bmodel/records/20261204T075818Z-f8b2fa44.json`
  (`git_commit` `3457d3a`, clean tree).
- New decomposition: `sim/bmodel/records/20261204T075821Z-ceiling-gap-f8b2fa44.json`
  (same commit; written while the ideal record was still untracked, so its
  `git_dirty` is true).

Both carry a `code_sha256` map equal to the blobs of `3457d3a` for all four
hashed files, so each number is tied to the committed code.

The new ideal record's −6 dBFS point equals the `sinc3_coherent` reading of
the old decomposition record to the last digit (86.26299457359849 dB), so
the figure DR-007 already quoted for the extended stream is the figure the
runner now records.

## Spec lines affected

In `modulator-adc.md`, as of `90a2a53`:

| Line(s) | Was | Becomes |
|---|---|---|
| 246–254 (§5.1, the −6 dBFS paragraph) | `sinc^3` reference "86.17 dB over 65,534 outputs"; "extending the same tone through the filter tail gives 86.263 dB over 65,536 outputs"; link to the old decomposition record | `sinc^3` reference 86.263 dB over 65,536 outputs, named as the full requested record since DR-011; the 65,534-sample reading kept as what the runner measured before the correction; link to the new decomposition record |

§1.2 already required the window this record delivers; it does not change.
No row of §1.1 changes, and §1.3 row 2, §4 and §5.3, which quote the
half-scale settled figures (86.352 dB through `sinc^3`, 84.672 dB through the
row-10 RTL model), are untouched: `bmodel_xcheck.py` builds its own filter
tail and discards 12 outputs, so its readings do not move.

## Consequences

- **What DR-007's figures now mean.** Its "committed `sinc^3` path 86.17 dB
  (65,534 samples)", its `sinc^3` decimator term of −1.15 dB and its deficit
  of 8.08 dB describe the window `run.py` used before this record. On the
  window the runner uses now they are 86.26 dB (65,536 samples), −1.24 dB and
  7.98 dB. Everything else in DR-007 stands.
- **Records before this one are short-window readings.** Every `run.py`
  record in `sim/bmodel/records/` written before 2026-12-04 carries
  `bin_bw_hz` 1.220740379 Hz, which names the 65,534-sample window: the ideal
  runs, the seven `20261116T202*` corner records behind
  `sim/bmodel/item5-model-run.json` (71.35–73.24 dB peak), the
  `20261113T1456*` charge-injection pair and the two `20261113T1432*`
  threshold brackets, and beside them every earlier ceiling-gap record's
  `sinc3` path and `sim/integrator-settling/bmodel-threshold-i107.json`.
  They are correct for the window they state and are not re-run here.
  Like-for-like comparisons require the same estimator convention as well
  as the same window. At −6 dBFS the October 23 ideal record reads 89.19 dB
  and the November 13 record reads 86.17 dB on the same 65,534 samples.
  Issue #107 removed a 3.02 dB equivalent-noise-bandwidth correction.
- **Settling budget at the row-11 input limit.** With the full FFT window
  and a sweep up to exact half-scale, `settling_error` 0.50 gives
  80.155312 dB. At 0.51, the best permitted input gives 79.673327 dB.
  This is the 80 dB crossing on the 0.01 grid for the constant linear
  gain-error model with standalone parameters. It gives no bound on
  signal-dependent transistor settling.
  [Scan](../../sim/integrator-settling/bmodel-threshold-half-scale.json) · [Passing sweep](../../sim/bmodel/records/20261204T084132Z-7a30291f.json) · [Failing sweep](../../sim/bmodel/records/20261204T084132Z-8bbcf282.json)
- **Window-only comparison at the historical diagnostic amplitude.** At
  −6 dBFS (0.501187 · `VREF`) the full window gives 80.506739 dB at 0.49
  and 79.969709 dB at 0.50, up 0.024931 and 0.021908 dB from the short
  window. The original 08:04 UTC records misidentified these standalone
  parameters as T-extracted. Re-running the same sweeps with corrected
  provenance reproduces every amplitude point. At 0.50, exact half-scale
  raises SNDR by 0.185603 dB over the −6 dBFS diagnostic.
  [Diagnostic scan](../../sim/integrator-settling/bmodel-threshold-i114.json) · [0.49](../../sim/bmodel/records/20261204T083631Z-bd79c8f1.json) · [0.50](../../sim/bmodel/records/20261204T083659Z-7a30291f.json)
- A run with both jitter and kT/C noise non-zero now draws 128 more jitter
  samples than before the change, so its kT/C sequence starts 128 draws
  later in the seeded stream. No committed record carries a non-zero
  `jitter_rms_s`, so none is affected.
- The ideal and decomposition records bind the code at `3457d3a`. The four
  corrected settling sweeps bind the runner at `0fd8af3`, and the in-range
  summary also binds the scan driver. Each record retains its source hashes.

## Consequences if not ratified

Every new B record keeps reporting a `record_len` two samples longer than
the window it measured and a `bin_bw_hz` derived from the shorter one, the
tone stays off-bin in the window the FFT sees, and the model-B evidence for
row 2 keeps failing §1.2's coherence clause by construction.
