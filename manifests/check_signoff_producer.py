#!/usr/bin/env python3
"""Check the verdict of record names the pinned klt as its producer (issue #483).

`manifests/sky130-sigma-delta-adc.signoff.json` is the verdict of record.
Its `build.version` names the klt that rendered it, and `.github/klt-version`
is the one place the repo pins the producer CI installs.

The gate asks the pinned klt whether that record still reproduces
(`klt signoff --manifest ... --check ...`), and `--check` excludes the whole
`build` block on purpose: it describes how an install was provisioned, not
only which release it is, so two legitimate installs of the same pin can
report different ones. The workflow used to byte-compare a fresh render
against the record instead, which pinned the producer as a side effect and
over-pinned it. With the byte-compare gone, the producer pin is asserted
here explicitly:

    record.build.version == the contents of .github/klt-version

Only a clean build at a release tag carries the bare `X.Y.Z` a `==X.Y.Z`
specifier accepts, so a record rendered by a dev build
(`X.Y.(Z+1).devN+g<sha>`) or an unknown one (`X.Y.Z.dev0+unknown`) fails
here even while `--check` says `match`.

    python3 -I manifests/check_signoff_producer.py                 # the committed tree
    python3 -I manifests/check_signoff_producer.py --record P --pin-file F

Exits 0 when the record names the pin; exits 1 with one `::error` line
naming the record, the version it names and the pin. A pin file or record
that cannot be read is one `::error` line too, never a traceback.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RECORD = REPO_ROOT / "manifests" / "sky130-sigma-delta-adc.signoff.json"
DEFAULT_PIN = REPO_ROOT / ".github" / "klt-version"


def read_pin(pin_path: Path) -> str:
    """The pinned klt version: `.github/klt-version` whitespace-stripped.

    The committed file is one line with a trailing newline; `uvx --from
    "klayout-tools==$(cat .github/klt-version)"` strips it through the shell
    word split, and this does the same explicitly.

    Raises ValueError (or an OSError/UnicodeDecodeError) on a pin file that
    is empty or whitespace only.
    """
    pin = pin_path.read_text(encoding="utf-8").strip()
    if not pin:
        raise ValueError("the pin file is empty")
    return pin


def record_version(record_path: Path) -> str:
    """The `build.version` of a tier-verdict report.

    Raises ValueError (or a JSON/IO error) on a record that names no
    producer: a top level that is not an object, a missing or non-object
    `build` block, or a `version` that is missing, not a string, or empty.
    """
    data = json.loads(record_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("record top level is not a JSON object")
    build = data.get("build")
    if not isinstance(build, dict):
        raise ValueError("record has no `build` block naming its producer")
    version = build.get("version")
    if not isinstance(version, str) or not version:
        raise ValueError(f"record build.version is not a version string: {version!r}")
    return version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--record",
        type=Path,
        default=DEFAULT_RECORD,
        help="verdict-of-record JSON to read build.version from (default: %(default)s)",
    )
    parser.add_argument(
        "--pin-file",
        type=Path,
        default=DEFAULT_PIN,
        help="file holding the pinned klt version (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    try:
        pin = read_pin(args.pin_file)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"::error file={args.pin_file}::cannot read the klt pin: {exc}")
        return 1
    try:
        version = record_version(args.record)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"::error file={args.record}::cannot read the producer from the record: {exc}")
        return 1
    if version != pin:
        print(
            f"::error file={args.record}::build.version {version} is not the pinned klt "
            f"({args.pin_file} = {pin}); regenerate the record under the pin"
        )
        print(f"signoff-producer check: record names {version}, the pin is {pin}")
        return 1
    print(f"signoff-producer check: verdict of record names the pinned producer ({pin})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
