#!/usr/bin/env bash
# Reproduce layout/digital/drc-decimator.report.json (issue #82).
# Usage: layout/digital/run_drc.sh [--check | --rerun]   (run from anywhere)
# Default: regenerate the report (about 3.5 minutes). --check: klt drc's
# native re-hash check of the committed report's layout/deck content hashes
# (exit 0 consistent, 3 drifted, no deck run; seconds). --rerun: a full deck
# re-run whose report is diffed field by field against the committed one
# (exit 0 match, 3 drifted). klt is pinned by .github/klt-version and runs
# from the repository root, where the report's repo-relative layout path and
# this script's paths resolve.
set -euo pipefail
cd "$(dirname "$0")/../.."
KLT_VERSION="$(cat .github/klt-version)"
klt() { uvx --from "klayout-tools==${KLT_VERSION}" klt "$@"; }
GDS=layout/digital/decimator.gds
REPORT=layout/digital/drc-decimator.report.json
case "${1:-}" in
  "")      klt drc "$GDS" --deck sky130 --top decimator --format json > "$REPORT" ;;
  --check) klt drc --check "$REPORT" ;;
  --rerun) klt drc --check "$REPORT" --rerun ;;
  *) echo "usage: $0 [--check | --rerun]" >&2; exit 2 ;;
esac
