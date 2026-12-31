# DR-016 corrigendum 02: figures on the #588 route

- **Status**: proposed; ratified when the PR carrying it (issue #588) is
  Judge-approved and merged
- **Date**: 2026-12-30
- **Corrects**: the figures of
  [corrigendum 01](DR-016-corrigendum-01.md), read on the #559 route.
  The decision of [DR-016](DR-016-decimator-power-corner-set.md) is unchanged.

Issue #588 re-routed the decimator. At `tt_025C_1v80` the STA with SPEF now
gives 0.3570 mW under OpenSTA's built-in default activity and
0.5358 mW under the measured one (`tt/27C/1.80V`, its own vector).
The seven vectors read activity 0.3093–0.3103 and
duty 0.4875–0.4905. All figures are simulated.
