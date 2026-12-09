#!/usr/bin/env bash
# layout/analog/run_erc.sh -- the entry point of the analog partition's
# `klt erc` supply-spec driver (issue #39, T1 item 11 analog). The driver is
# run_erc.py beside it, as this partition's other drivers are Python.
# Usage: layout/analog/run_erc.sh [--check | --rerun | --negative-controls]
# (run from anywhere). No argument regenerates
# layout/analog/erc-modulator.report.json.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$HERE/run_erc.py" "$@"
