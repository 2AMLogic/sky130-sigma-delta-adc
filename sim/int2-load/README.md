# sim/int2-load — second integrator at its assembled load (issue #586)

**Simulated, transistor-level** (ngspice, schematic netlists; wiring cap from
the layout extraction). `o2p`/`o2n` drive only the comparator inputs. The
decision this supports, and its limits, are in
[DR-005 corrigendum 03](../../spec/decisions/DR-005-corrigendum-03.md).

The settling deck is `sim/integrator-settling/integrator_settling.cir.tmpl`
with its measurements, at 5 µA per OTA, plus the comparator netlist on the
outputs.

| Request | What it is | `record-i586-int2-load.json` (45 corners) |
|---|---|---|
| `int2driven` | comparator + 0.12 pF per side (extracted wiring, rounded up) | 45/45, worst 6.38e-5 at `ss`/1.620 V/-40 C |
| `int2margin` | comparator + 0.25 pF per side | 45/45, worst 9.70e-5 at `ss`/1.620 V/-40 C |
| `cmpcin` | comparator alone in reset, input charge over the 0.45 V step | 32 to 65 fF per side; peak current / ramp rate up to 268 fF |

    python3 -I sim/int2-load/run_int2_load.py --write-inputs  # regenerate
    python3 -I sim/int2-load/run_int2_load.py --probe         # 1 corner, local
    python3 -I sim/int2-load/run_int2_load.py --record \
      --record-name <new-name>.json                           # 3 x 45 corners, batch fleet
    python3 -I -m unittest discover -s sim/integrator-settling -p 'test_run_int2_load.py'

Records are append-only. Completed grids are cached in `.partials/`, so a
re-run after a capacity refusal submits only the missing ones.
