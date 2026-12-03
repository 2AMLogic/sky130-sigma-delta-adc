# DR-007: The section 5.1 ideal ceiling is corrected for the single-bit full-scale convention

- **Status**: proposed; ratified by the operator's approval of the PR that
  lands it (issue #108)
- **Date**: 2026-11-13
- **Decided by**: Builder agent, issue #108
- **Supersedes**: the quantizer term of §5.1 of `modulator-adc.md` as ratified
  on 2026-10-17, and the figures derived from it (listed under
  [Spec lines affected](#spec-lines-affected)). No ratified row value changes.

## Context

§5.1 of `modulator-adc.md` states the ideal quantization-noise ceiling as

    SQNR = 6.02·N + 1.76 − 10·log10(π^(2L)/(2L+1)) + (2L+1)·10·log10(OSR)

and reports 100.2 dB at full scale and **94.2 dB at the −6 dBFS input used in #108**
for `L` = 2, `N` = 1, `OSR` = 128. Rationale row 2 reads "80 dB
leaves about 20 dB for all non-idealities" off that derivation, §4 reads the
reachability of the 90 dB stretch off it, and §5.3 takes its quantization
share from it.

With the estimator fix of #107 on `main`, ideal behavioural model B reads
**86.17 dB** at the same operating point (source B, simulated, 65,534
analysed output samples, 4-term Blackman-Harris, bin 1.2207 Hz, 0–20 kHz,
`sim/bmodel/records/20261113T142853Z-f8b2fa44.json`; reproduced after
the November 30 merge as `sim/bmodel/records/20261130T201422Z-f8b2fa44.json`, same
86.17050637350252 dB, with `code_sha256` matching the sources then on disk).
That is 8.08 dB below the stated ceiling, and before this record the gap was unexplained (#108).
The distinction matters when budgeting the margin above 80 dB.

The #108 decomposition uses −6 dBFS (0.501187 · `VREF`). The separate row-11
run uses exactly 0.5 · `VREF` (−6.020600 dBFS), or 0.6 V peak differential
(0.424 V RMS) at the planning 1.2 V reference. Both simulate the ideal loop
at 2000.73 Hz, with a 4-term Blackman-Harris window over 0–20 kHz and no
transistor-level cross-check. DC bins 0–4 and tone bins 1635–1643 are excluded
from noise. The records bind the model and estimator sources by SHA-256.

| Input | Simulated path | FFT samples | Hz/bin | SNDR |
|---|---|---:|---:|---:|
| −6 dBFS (#108) | Brick wall at modulator rate | 4,194,304 | 1.220703 | 85.020 dB |
| −6 dBFS (#108) | Historical `sinc^3` (8 discarded) | 65,534 | 1.220740 | 86.171 dB |
| −6 dBFS (#108) | Coherent `sinc^3` (8 discarded, #108 extension) | 65,536 | 1.220703 | 86.263 dB |
| −6 dBFS (#108) | Settled `sinc^3` (12 discarded) | 65,536 | 1.220703 | 86.263 dB |
| −6 dBFS (#108) | Row-10 bit-exact RTL model (12 discarded) | 65,536 | 1.220703 | 84.614 dB |
| 0.5 · `VREF` (row 11) | Settled `sinc^3` (12 discarded) | 65,536 | 1.220703 | 86.352 dB |
| 0.5 · `VREF` (row 11) | Row-10 bit-exact RTL model (12 discarded) | 65,536 | 1.220703 | 84.672 dB |

Reproduce the decomposition with
`python3 -I sim/bmodel/ceiling_gap.py --params sim/bmodel/ideal.json --no-record`.
Run `python3 -I verification/decimator/bmodel_xcheck.py --row-11` for the
two-amplitude comparison. The tone starts eight word periods before phase
zero, as in #108. Six extra word periods keep the same loop running through
the end of the sinc³ filter. Both paths discard the first 12 outputs per
the RTL reset policy and analyse the next 65,536 (1639 complete cycles).
At half scale this gives 86.352248 dB through sinc³ and 84.671717 dB
through RTL. The record also binds the RTL and FIR coefficients.
[Reset policy](../../rtl/DESIGN_NOTE.md#reset-and-overflow-policy) ·
[Decomposition](../../sim/bmodel/records/20261203T173643Z-ceiling-gap-f8b2fa44.json) ·
[Decimator cross-check](../../verification/decimator/xcheck-row11-20261203T180224Z.json)

The three terms below refer to the historical −6 dBFS run.

    spec 5.1 as written                      94.25 dB   (closed form)
      level-count corrected                  88.23 dB   (closed form)
    brick-wall reading of the bitstream       85.02 dB   (simulated)
    committed sinc^3 path                     86.17 dB   (simulated)

    deficit, spec 5.1 to sinc^3                8.08 dB
      1. formula full-scale convention        +6.02 dB
      2. single-bit loop                      +3.20 dB
      3. sinc^3 decimator                     -1.15 dB

The three terms are successive differences along one chain of four figures, so
their closure is algebraic; the content is the two simulated intermediate
figures. Both are cross-checked:

- The sinc^3 figure is **predicted from the full-rate spectrum** by folding it
  through the decimator's own `(sin(πj/N)/(D·sin(πj/ND)))^3` response:
  86.25 dB against 86.17 dB simulated (+0.08 dB). Splitting that prediction
  into its `m` = 0 and `m` ≥ 1 folds gives 86.88 dB from passband droop alone
  and an alias power of 0.154 of the drooped in-band noise power.
- The single-bit term is cross-checked against a describing-function model
  using the simulated loop's effective quantizer gain and error variance
  (2.510 and 0.3062, against the 4.0 and 1/3 the unscaled derivation assumes):
  84.54 dB against 85.02 dB simulated (−0.48 dB).
- The small-angle step in the closed form is ruled out as a contributor: the
  exact band integral of `|(1−z^-1)^2|^2` differs from it by 0.0003 dB.

At N = 2^13 the three historical terms are +6.02 / +3.20 / −1.24 dB.
The requested-length dependence is largest in the decimator term (0.09 dB).

**Window-length comparison.** The original clock count gives 65,534 outputs
after filter warm-up, or 1638.95 tone cycles. Continuing the same sinusoid and
loop for 128 more modulator clocks gives 65,536 outputs and exactly 1639
cycles. The simulated change is 86.262995 − 86.170506 = **+0.092488 dB**
using the unrounded readings. The fold prediction exceeds the original
reading by **0.082737 dB**. The decomposition retains the original-length
reading to explain #108. Issue #114 tracks the length used by `run.py`.

### Why the formula is 6.02 dB high at `N` = 1

`6.02·N + 1.76` is `10·log10(1.5·2^(2N))`: signal power `A²/2` with
`A = 2^(N−1)·Δ` over an error variance `Δ²/12`. That amplitude is the edge of
the *conversion range*, half a step beyond the outermost quantizer level. For
`N` = 1 it is `Δ`, i.e. **twice** the ±1 feedback level that
`sim/bmodel/model.py` and row 11 define as full scale — a single-bit quantizer
has no level at ±Δ to reach. Taking the amplitude the outer levels actually
reach, `((2^N − 1)/2)·Δ`, gives `10·log10(1.5·(2^N − 1)²)`. The two forms
differ by `20·log10(2^N/(2^N − 1))`: 6.02 dB at `N` = 1, 0.001 dB at `N` = 13,
0.00013 dB at `N` = 16.

So the error is specific to the single-bit case, which is exactly the
architecture row 3 ratifies. §5.5's 16-bit arithmetic is unaffected.

### Why the remaining 3.2 dB is the loop, not the model's parameters

The brick-wall reading is 3.20 dB below the corrected closed-form bound. That
bound assumes a quantizer error that is white with variance `Δ²/12` = 1/3 and
a loop whose NTF is exactly `(1−z^-1)^2`. The 0.5/0.5 loop's NTF is
`(1−z^-1)^2 / (1 + (a2·k − 2)z^-1 + (1 − a2·k + a1·a2·k)z^-2)` for a quantizer
of gain `k`; only `k = 1/(a1·a2)` = 4 makes the denominator 1. The loop's
simulated gain is 2.510, which does not, and its error variance is 0.3062
rather than 1/3. The describing-function prediction from those two simulated
numbers lands 0.48 dB from the brick-wall figure.

**Not traced further.** The describing-function model is a
minimum-mean-square linearisation, not a derivation: the 0.48 dB residual is
not accounted for, the error spectrum's whiteness was not checked, and the
gain and variance apply to the −6 dBFS tone. The simulation establishes
the 3.20 dB difference. Its attribution to effective gain is indicative.

### The `sinc^3` reference decimator flatters the figure (and is not the row-10 chain)

The leading hypothesis in #108 was that `run.py`'s `sinc^3` reference
decimator's finite stopband aliases out-of-band shaped noise into 0–20 kHz,
costing SNDR. For that path it is refuted: the committed `sinc^3` path reads
**1.15 dB higher** than a brick wall, not lower. The uncompensated CIC's
passband droop reaches −2.74 dB at 20 kHz, where the shaped noise is largest,
and increases predicted SNDR by 1.86 dB against brick-wall. Predicted alias
power is 0.154275 times the drooped in-band noise, costing
`10·log10(1 + 0.154275)` = **0.623 dB**. The fold thus predicts 86.253 dB.
The fold sums powers per output bin, an **incoherent-fold assumption**: for a
deterministic stream the filtered complex amplitudes add first and the cross
terms are dropped. Replaying the historical −6 dBFS stream with phases kept
gives 0.613 dB of alias loss relative to droop alone and 86.263 dB, within
0.00001 dB of the equal-length direct coherent FFT; the power-sum prediction
(86.253 dB) is 0.0098 dB below that coherent result. The 0.623 dB is therefore
an estimate good to about 0.01 dB, not an identity. The +0.083 dB discrepancy
below is a separate, short-window comparison.
Its remaining +0.083 dB discrepancy is relative to the simulated 86.171 dB
short-window reading.

That +1.15 dB is, however, an artefact of `run.py`'s uncompensated `sinc^3`
reference decimator — not margin delivered by the row-10 decimator chain.
Row 8 forbids a −2.74 dB passband droop (ripple ≤ 0.1 dB), and the
implemented row-10 RTL chain (`rtl/decimator.v`: CIC order 4, R = 16, then a
droop-compensating 41-tap FIR ÷4) removes it. In the repo's committed
cross-check (`verification/decimator/xcheck-row11-20261203T180224Z.json`, source B +
bit-exact RTL model, simulated, N = 2^16, 4-term Blackman-Harris, bin
1.2207 Hz, 0–20 kHz) on the same ideal bitstream at −6 dBFS, the implemented
row-10 chain reads **84.61 dB** — 1.65 dB below settled `sinc^3` (86.26 dB) and
0.41 dB below brick-wall (85.02 dB). Row 10 is untouched here.

## Decision

1. §5.1's quantizer term is **corrected** to `10·log10(1.5·(2^N − 1)²)`. For
   `L` = 2, `N` = 1 the derivation becomes `1.76 − 12.90 + 5·10·log10(OSR)`,
   and the table becomes 79.2 / 94.2 / 109.3 dB at full scale for
   `OSR` = 64 / 128 / 256. At `OSR` = 128 and the exact row-11 limit the
   linear estimate is **88.2045 dB**.
2. Rationale row 2 uses the exact half-scale run for headroom. §5.1 reports
   both the simulated reference-filter and RTL-model results and labels the
   original −6 dBFS decomposition separately.
3. Every line listed below is corrected to match. A bare "94.2 dB" predating
   this record means the superseded −6 dBFS figure; after it, 94.2 dB is the
   *full-scale* ceiling at `OSR` = 128. The coincidence is called out in
   §5.1 so the two cannot be confused.
4. **No ratified row value changes.** The 80 dB target, 70 dB fallback, 90 dB
   stretch, `OSR`, the coefficients, the modulator order, row 10's CIC order
   and row 11's input ceiling all stand exactly as ratified. The §5.3 thermal
   allocation and its `Cs` = 0.38 pF / 1 pF results stand.

### Stated consequences

- **Headroom at row 11.** At the 0.5 · `VREF` input limit the linear model
  gives 8.20 dB above the 80 dB target. At the tested tone the simulated
  headroom is 6.35 dB through the reference `sinc^3` filter and **4.67 dB**
  through the specified row-10 chain.
- **The 90 dB stretch remains open.** At 20 kHz bandwidth the row-10
  simulation falls 5.33 dB short at this input and tone. At 50 kHz bandwidth
  the half-scale linear estimate is 73.2 dB (`OSR` = 64). The white-error,
  fixed-NTF model supplies a planning estimate at each bandwidth. Establishing
  the nonlinear peak over permitted inputs would require further evidence.
  Use 80 dB as the catalog design target until an in-range sweep and corner
  cross-check establish peak performance. Row 3 names the higher-order or
  multi-bit loop as a stretch design choice.
- **§5.3 budget.** With 0.18 V² signal power at half scale, the linear
  quantization estimate is 2.72 × 10⁻¹⁰ V², or 30.2 % of the 9.0 × 10⁻¹⁰ V²
  non-thermal allocation. Dividing the common input signal power by each
  simulated SNDR ratio gives input-referred noise plus distortion. It
  is 4.17 × 10⁻¹⁰ V² (46.32 %) through `sinc^3` and 6.14 × 10⁻¹⁰ V² (68.21 %)
  through the RTL model. The ratio of those powers is +1.680531 dB (RTL
  relative to sinc³). Each path’s SNDR normalizes by its own output tone
  power. The RTL figure includes output rounding, so adding a separate
  rounding term would count it twice.
- **Aliasing is not the cause of the #108 gap, but `sinc^3`'s +1.15 dB gain
  is not delivered by row 10.** Both droop and aliasing on `run.py`'s
  uncompensated `sinc^3` path are quantified and net favourable (+1.15 dB),
  refuting #108's aliasing hypothesis. Because that gain comes from a
  −2.74 dB passband droop forbidden by row 8, the flat-passband row-10 RTL
  chain (`rtl/decimator.v`) removes it and reads 84.61 dB (1.65 dB below
  settled `sinc^3`, `verification/decimator/xcheck-row11-20261203T180224Z.json`). Row 10 stands.
- `sim/bmodel/test_bmodel.py`'s `IdealVsFormula` no longer pins an
  unexplained deficit against the uncorrected bound. It asserts the corrected
  bound, the 6.02 dB convention error, that the two conventions agree at
  `N` = 16, and the three decomposition terms against the committed record.
- Existing records under `sim/bmodel/records/` are left as recorded
  (append-only). None of them quoted a §5.1 figure.

## Alternatives considered

- **(a) Leave §5.1 as written and add a note saying the B figure is
  legitimately below it.** Rejected. The formula is wrong for the ratified
  architecture by 6.02 dB, and rationale row 2, §4 and §5.3 quote numbers
  derived from it. A note would leave wrong figures in the rows that cite
  them, and would leave the planning estimate 6 dB too high.
- **(b) Correct §5.1 and also re-cut the §5.3 allocation to the new
  quantization share.** Rejected as scope. §5.3 fixes its split as a planning
  allocation to be replaced through its own decision record; the allocation
  still closes with the corrected share, so there is no forcing reason to
  re-cut it inside an arithmetic correction. The consequence is stated above
  instead.
- **(c) Respond to the smaller margin by changing the design** (raising row
  11's input ceiling toward full scale, raising `OSR`, rescaling the
  coefficients, or going higher-order / multi-bit). Rejected as scope and as
  premature: `CLAUDE.md` holds the second-order single-bit design as the one
  that must close first, and all four are ratified-row changes. This record
  states the consequence; acting on it is a separate ratified decision.
- **(d) Replace `run.py`'s `sinc^3` reference decimator with a flat-passband
  chain inside this record.** Rejected as scope: #108's aliasing hypothesis
  against `run.py` is refuted, row 10's implemented RTL chain
  (`rtl/decimator.v`) already carries droop-compensating FIR equalization to
  meet row 8, and its −1.65 dB difference from settled `sinc^3` (84.61 dB vs
  86.26 dB) is already quantified in
  `verification/decimator/xcheck-row11-20261203T180224Z.json` and disclosed here.
- **(e) Design a long-FIR brick-wall decimator for the comparison.**
  Rejected: an FFT of the bitstream at `fs`, summed over the same band with
  the same window and exclusions, is the same measurement with no filter
  design to defend. It reuses `sndr.sndr_db` unchanged, called with
  `fout_hz = fs`.

## Spec lines affected

In `modulator-adc.md`, as of `a85df18`:

| Line(s) | Was | Becomes |
|---|---|---|
| 82–84 (rationale row 2) | ceiling 100.2 dB at full scale, "80 dB leaves about 20 dB for all non-idealities" | ceiling 94.2 dB full scale / 88.2 dB at the row-11 input; 80 dB leaves about 8 dB (6.35 dB through `sinc^3`, 4.67 dB through the row-10 RTL model) |
| 173–181 (§4, first bullet) | `OSR` = 64 ceiling 85.2 dB; the 90 dB stretch "can still be pursued at the target bandwidth, where the ceiling is 100.2 dB" | `OSR` = 64 ceiling 79.2 dB full scale / 73.2 dB at the row-11 input; both bandwidths need evidence of the nonlinear peak |
| 195–207 (§5.1) | `6.02·N + 1.76`; `7.78 − 12.90 + 5·10·log10(OSR)`; 85.2 / 100.2 / 115.3 dB; "subtract 6 dB: 94.2 dB" | `10·log10(1.5·(2^N − 1)²)`; `1.76 − 12.90 + 5·10·log10(OSR)`; 79.2 / 94.2 / 109.3 dB with a half-scale column, plus the simulated model B (`sinc^3` and row-10 RTL model) figures at both inputs and the 94.2 dB coincidence warning |
| 228 (§5.3) | quantization 6.9 × 10⁻¹¹ V² at −6 dBFS | 2.72 × 10⁻¹⁰ V² estimated quantization noise at half scale; aggregate simulated noise plus distortion of 4.17 × 10⁻¹⁰ V² through `sinc^3` and 6.14 × 10⁻¹⁰ V² through the RTL model |
| 250–251 (§5.3) | 4× larger `Cs` per 6 dB described as the cost of the stretch | this scaling applies to kT/C alone. The ideal loop with zero thermal noise falls short at the tested input. |

No row of §1.1 changes. §5.2, §5.4 and §5.5 are unaffected; §5.5 is checked
above and its `N` = 16 arithmetic is within 0.00013 dB either way.

Outside `spec/`, `measurements/characterization.md` cited the superseded
94.2 dB ceiling and called the gap unexplained; its row-2 note is corrected to
cite this record, and `attestation/item8-envelope.json` is regenerated for the
new report bytes.

## Consequences if not ratified

The uncorrected §5.1 stands, and with it a linear headroom estimate 6 dB too high,
a §4 statement that the 90 dB stretch is reachable at the target bandwidth, and a §5.3 quantization share four times too small.
`sim/bmodel/ceiling_gap.py` and its record stand either way — they document
the simulation — and `IdealVsFormula` would have to go back
to pinning an unexplained deficit.
