# modulator — top-level second-order single-bit modulator (issue #41)

Schematic `modulator.sch`, symbol `modulator.sym`, netlist `modulator.spice`
(`klt netlist --block`; `--check` gates drift).

Ports: `vdda vssa vinp vinn vrefp vrefn vcm ibias clk bs`. The reference,
`vcm` and `ibias` are boundary inputs (DR-005); `vinp`/`vinn` are the
differential input, `bs` the bitstream, `clk` the 5.12 MHz modulator clock.
`bs` swings `vssa`..`vdda`; level shifting to `VDDD` for the decimator is not
in this block.

## Structure against model B (`sim/bmodel/model.py:41-42`, `C1 = C2 = 0.5`)

Model B: `x1[n+1] = x1[n] + 0.5*(u[n] - y[n])`, `x2[n+1] = x2[n] + 0.5*(x1[n] - y[n])`,
`y[n] = sign(x2[n])`.

| Model B | Here |
|---|---|
| integrator 1, coefficient 0.5, input `u` and feedback `y` | `xi1`, the `design/integrator` cell (`Cs/Ci` = 0.5), inputs `vinp`/`vinn`, DAC `dp`/`dn` |
| integrator 2, coefficient 0.5, input `x1` and feedback `y` | `xi2`, the same cell, inputs `o1p`/`o1n`, same `dp`/`dn` |
| delaying integrators | one sample-then-integrate step per clock in each cell |
| feedback of `y` to **both** integrators | `dp`/`dn` wired to both `xi1` and `xi2` |
| `y = sign(x2)` | `xcmp` on `o2p`/`o2n`, then an SR latch |
| 2nd-order NTF, `fs` = 5.12 MHz | `xclk` (`design/clkgen`) |

`dp` = 1 means `y` = +1 and selects feedback of `-VREF` in the integrator cell
(see `design/integrator/SIZING.md`).

## Decision path and timing (assumptions, not results)

`xcmp` is clocked by `phi1`: it precharges while `phi2` integrates and
evaluates as `phi1` rises, when both integrator outputs have been held since
the end of `phi2`. The comparator outputs both sit high in reset, which is the
hold state of a cross-coupled NAND SR latch (`Nq`/`Nqb`, `Sb` = `outn`,
`Rb` = `outp`), so `dp`/`dn` stay stable from the decision until the next
`phi1`. The reference mux in the integrator cell sees the new `dp`/`dn` early
in `phi1`, while `Sr` is already closed: the reference node must settle within
`phi1` (the DR-005 settling assumption). Comparator decision time and
kickback (DR-003) are not checked here.

## Consuming the netlists

`modulator.spice` is hierarchical: it carries `.subckt modulator`, `clkgen`
and `integrator` (the symbols for those are `type=subcircuit`) and leaves
`ota_fd` and `comparator` as separate includes (`type=primitive` symbols).
A deck includes exactly:

    design/ota/ota_fd.spice
    design/modulator/comparator/comparator.spice
    design/modulator/modulator.spice

Do **not** also `.include` `design/integrator/integrator.spice` or
`design/clkgen/clkgen.spice`: both define a subcircuit that `modulator.spice`
already defines. They are the standalone block netlists.

Since #92 the two agree. Both list the `integrator` ports in the same
type-grouped order (`... dp dn voutp voutn`), and `modulator.spice` carries the
same low-Vth vcm-switch fix as the standalone cell: it was regenerated with
`klt netlist` in that change, so an assembled-modulator deck simulates the
fixed integrator and not the pre-#92 NMOS-only one. The same applies to every
later cell revision: **#129** regenerated both netlists again when the `Sin`
input gate went low-Vth (the embedded `integrator` subckt here names
`nfet_01v8_lvt`/`pfet_01v8_lvt` for `XSin_*`, matching
`design/integrator/integrator.spice` byte for byte on those devices).
**Regenerate `modulator.spice` whenever `integrator.sch` or `clkgen.sch`
changes** -- it embeds their bodies, so a cell fix that stops at the
standalone netlist never reaches any deck that includes this file.

## Load and phase check

`python3 -I sim/modulator-load-check/run_load.py` — see that README. It checks
that the hierarchy loads with no unresolved subcircuit, that the phases do not
overlap at `tt`, and that `bs` toggles. It is not an SNDR, settling or noise
result.

### Candidate with first-stage chopping

Select `modulator_chop` for the #533 experiment. Include
`modulator_chop.spice`, `../ota/ota_fd.spice` and `comparator/comparator.spice`.
The candidate exposes the production modulator pin order. Its compiled
hierarchy contains `integrator_chop`, `ota_chop` and `chop_clock` at stage
one, plus the original `integrator` used at stage two. The clocked and
held-noise fixtures bind these files by SHA-256.
[Design decision](../../spec/decisions/DR-022-first-integrator-chopper.md)
