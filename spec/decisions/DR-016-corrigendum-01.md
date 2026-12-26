# DR-016 corrigendum 01: figures on the re-routed decimator

- **Status**: proposed; ratified when the PR carrying it (issue #559) is
  Judge-approved and merged
- **Date**: 2026-12-25
- **Corrects**: the quoted figures in the Context of
  [DR-016](DR-016-decimator-power-corner-set.md). Its Decision is unchanged.

DR-016 quotes figures read at `f907a83`. Issue #559 re-routed the decimator and
the power bench was re-run. On the new layout, at `tt_025C_1v80`, the report
gives 0.3567 mW under OpenSTA's built-in default activity and 0.5368 mW under
the measured one. The seven measured pairs span activity 0.3165–0.3177 and duty
0.4865–0.4896, and `P_dig` at a liberty corner still moves by under 0.2 % across
them.
