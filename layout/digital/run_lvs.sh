#!/usr/bin/env bash
# Reproduce layout/digital/lvs-decimator.report.json (issue #161).
# Usage: layout/digital/run_lvs.sh [--check | --rerun]   (run from anywhere)
# Default: regenerate the report (about half a minute at the 0.10.0 pin; the
# layout extraction of the 19688 abstracted cell instances dominates).
# --check: klt lvs's native re-hash check of the committed report's
# layout, reference, cell-library and deck hashes (exit 0 consistent, 3
# drifted, 4 a recorded input unavailable; no compare re-run). --rerun:
# --check plus a full compare re-run whose verdict-bearing fields are diffed
# against the committed report. klt is pinned by .github/klt-version.
# klt runs from layout/digital/ because the committed report records the
# reference netlist's request-relative path, which `klt lvs --check` resolves
# against the current directory.
# Since klt 0.10.0 the report pins the standard-cell library its pin orders
# came from (provenance.pin_order_sources) as a $PDK_ROOT/<relative> token
# and --check re-hashes it through $PDK_ROOT. On a store whose layout is not
# <root>/<variant> (ciel's is <root>/ciel/<family>/versions/<rev>/<variant>)
# klt's own token resolution misses that library, so the root klt pdk find
# resolves for the run is exported for the check too (issue #32).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"
KLT_VERSION="$(cat "$REPO_ROOT/.github/klt-version")"
klt() { uvx --from "klayout-tools==${KLT_VERSION}" klt "$@"; }
PDK_ROOT="$(klt pdk find --pdk sky130A | sed -n 's/^root: //p')"
[ -n "$PDK_ROOT" ] || { echo "run_lvs.sh: klt pdk find named no PDK root" >&2; exit 1; }
export PDK_ROOT
REQUEST=lvs_request.json
REPORT=lvs-decimator.report.json
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
python3 -I "$REPO_ROOT/scripts/artifacts.py" --prepare "$scratch/tree" layout/digital/decimator.gds
if [[ -d "$scratch/tree" ]]; then
  # A hook's repository and index must not follow us into the private clone.
  git_vars="$(git rev-parse --local-env-vars)" || exit 1
  while read -r var; do unset "$var"; done <<< "$git_vars"
  cd "$scratch/tree/layout/digital"
else
  cd "$HERE"
fi
case "${1:-}" in
  "")      klt lvs "$REQUEST" --format json > "$HERE/$REPORT" ;;
  --check) klt lvs --check "$REPORT" ;;
  --rerun) klt lvs --check "$REPORT" --rerun ;;
  *) echo "usage: $0 [--check | --rerun]" >&2; exit 2 ;;
esac
