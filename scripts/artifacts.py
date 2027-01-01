"""Select stored ADC outputs by digest and prepare a private tree for byte checks.

See manifests/artifacts.md. Reproduction uses only the committed metadata.
A check that needs stored bytes always goes through broker verify AND get.
"""
import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = "manifests/artifacts.json"
DIGITAL = "layout/digital/decimator.gds"
TOP = "layout/top/adc_top.gds"
DEF = "layout/digital/decimator.def"
EXTRACT = "layout/digital/spef-decimator.report.json.gz"
TRAN = "sim/modulator-tran/report.json"
# Never let a manifest install executable code, a request, or a path outside the tree.
OUTPUTS = {DIGITAL, TOP, DEF, EXTRACT, TRAN}
BLOCK = "manifests/sky130-sigma-delta-adc"


@contextmanager
def isolated_git():
    """Let Git discover each checkout from cwd, even when invoked by a hook."""
    local = subprocess.check_output(["git", "rev-parse", "--local-env-vars"], text=True).splitlines()
    saved = {key: os.environ.pop(key) for key in local if key in os.environ}
    try:
        yield
    finally:
        os.environ.update(saved)


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key in artifact metadata")
    return obj


def metadata(root, name):
    path = root / name
    if path.resolve() != path:
        raise ValueError(f"symlink in artifact metadata path {name}")
    data = path.read_bytes()
    committed = subprocess.check_output(["git", "show", f"HEAD:{name}"], cwd=root)
    if data != committed:
        raise ValueError(f"{name} differs from HEAD; commit the artifact selection first")
    return json.loads(data, object_pairs_hook=unique)


def manifest(digest):
    return f"manifests/artifacts/{digest}.json"


def selected(root=ROOT):
    """Logical path -> single selected klt entry. No glob or 'latest' fallback."""
    index = metadata(root, INDEX)
    if not isinstance(index, dict) or not index.keys() <= OUTPUTS:
        raise ValueError(f"invalid output selection in {INDEX}")
    result = {}
    for name, digest in index.items():
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"{name}: expected the output sha256")
        doc = metadata(root, manifest(digest))
        summary = metadata(root, f"manifests/artifacts/{digest}.summary.json")
        entry, = doc["entries"]
        producer = entry["producer"]
        if (doc["schema_version"] != 1 or entry["kind"] != "evidence"
                or entry["name"] != name or entry["sha256"] != digest
                or type(entry["size"]) is not int or entry["size"] <= 0
                or not re.fullmatch(r"[^/\s]+/[^/\s]+", entry["media_type"])
                or not re.fullmatch(r"artifact:[^/\s]\S*/" + digest, entry["uri"])
                or producer["loom.repo"].lower() != "2amlogic/sky130-sigma-delta-adc"):
            raise ValueError(f"{name}: invalid or mismatched artifact manifest")
        if (summary["name"] != name or summary["sha256"] != digest
                or not re.fullmatch("[0-9a-f]{40}", summary["design_revision"])
                or summary["design_revision"] != producer["commit"]
                or not summary["command"].strip() or not summary["pdk"].strip()
                or not summary["checks"] or not isinstance(summary["checks"], dict)
                or not all(k.strip() and v.strip() for k, v in summary["checks"].items())
                or not producer["tool"].strip() or not producer["version"].strip()
                or summary["tools"][producer["tool"]] != producer["version"]):
            raise ValueError(f"{name}: incomplete or mismatched artifact summary")
        result[name] = entry
    return result


def expected(root, name, entries):
    """The reproduction target. No store access and no custody claim."""
    if name in entries:
        return entries[name]["sha256"]
    path = root / name
    return sha256(path) if path.is_file() else None


def pinned_klt(root):
    pin = (root / ".github/klt-version").read_text().strip()
    if executable := shutil.which("klt"):
        version = subprocess.run([executable, "--version"], capture_output=True, text=True)
        if version.returncode == 0 and version.stdout.strip() == f"klt {pin}":
            return [os.path.abspath(executable)]
    return ["uvx", "--from", f"klayout-tools=={pin}", "klt"]


def fetch(root, entry, destination, klt):
    """klt 0.10 verifies the key internally. get also echoes it for us to compare."""
    name = entry["name"]
    ref = manifest(entry["sha256"])
    identity = {key: entry[key] for key in ("name", "sha256", "size")}

    def artifact(*args):
        cmd = [*klt, "artifact", *args, "--format", "json"]
        result = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, text=True)
        if result.returncode:
            raise ValueError(f"{name}: klt artifact {args[0]} failed: {result.stdout.strip()}")
        return json.loads(result.stdout, object_pairs_hook=unique)

    report = artifact("verify", ref)
    # Match the pin's complete single-entry response. --local adds mode,
    # root and path even when both its status and exit code indicate success.
    if report != {"schema_version": 1, "manifest": ref, "status": "ok",
                  "entry_count": 1, "failed_count": 0, "entries": [{**identity, "status": "ok"}]}:
        raise ValueError(f"{name}: missing or mismatched broker verification for {ref}")
    receipt = artifact("get", f"{ref}#{name}", "-o", str(destination))
    expected_receipt = {**identity, "schema_version": 1, "status": "verified",
                        "key": entry["uri"].removeprefix("artifact:"), "output": str(destination)}
    if (receipt != expected_receipt or destination.stat().st_size != entry["size"]
            or sha256(destination) != entry["sha256"]):
        raise ValueError(f"{name}: fetched output differs from {ref}")


def _prepare(root, tree, entries):
    """Copy tracked working files (including local edits) and only verified replacements.

    A private clone supplies history for regression fixtures and a disposable
    index for klt signoff, which ignores untracked inputs. No commit is made.
    """
    if tree.exists():
        raise ValueError(f"refusing to prepare an existing directory: {tree}")
    subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(root), str(tree)], check=True)
    subprocess.run(["git", "read-tree", "HEAD"], cwd=tree, check=True)
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    for name in paths:
        if not name or name in entries:
            continue
        src = root / name
        if src.resolve() != src:
            raise ValueError(f"symlink in tracked path {name}")
        if src.is_file():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, tree / name)
    klt = pinned_klt(root)
    for name, entry in entries.items():
        fetch(tree, entry, tree / name, klt)
    subprocess.run(["git", "add", "-f", "--", *entries], cwd=tree, check=True)


@contextmanager
def inputs(root, names):
    """Use the real checkout unchanged unless a requested input is stored."""
    # Keep the caller's Git paths out of the entire operation. In particular
    # klt signoff asks Git which evidence files are tracked after staging.
    with isolated_git():
        entries = {k: v for k, v in selected(root).items() if k in names}
        if not entries:
            yield root
            return
        with tempfile.TemporaryDirectory(prefix="adc-evidence-") as tmp:
            tree = Path(tmp) / "tree"
            _prepare(root, tree, entries)
            yield tree


def driver(script, names, *, replace=(), append=(), **main_kwargs):
    """Run a layout CLI with request-relative inputs in the verified tree.

    Called before importing sibling runners (they bind paths at import time).
    Only a successful regeneration publishes files, never the staged inputs.
    A runner with its own publication protocol can take the real destination
    as a keyword argument to main instead of using replace or append.
    """
    if {"-h", "--help"}.intersection(sys.argv):
        return
    rel = Path(script).resolve().relative_to(ROOT)
    with inputs(ROOT, names) as tree:
        if tree == ROOT:
            return
        staged = tree / rel
        writing = not {"--check", "--rerun", "--negative-controls"}.intersection(sys.argv)
        if writing:
            for pattern in append:
                if any(Path(script).parent.glob(pattern)):
                    sys.exit(f"{rel}: append-only evidence already exists for {pattern}")
        sys.path.insert(0, str(staged.parent))
        # Import without invoking the __main__ dispatch a second time.
        status = runpy.run_path(str(staged))["main"](**main_kwargs)
        if not status and writing:
            for name in replace:
                shutil.copyfile(staged.with_name(name), Path(script).with_name(name))
            # Publish append-only sets in driver order (binding last), with
            # exclusive creation and rollback on a racing writer or I/O error.
            with ExitStack() as rollback:
                for pattern in append:
                    for src in staged.parent.glob(pattern):
                        dst = ROOT / src.relative_to(tree)
                        with dst.open("xb") as out:
                            rollback.callback(dst.unlink)
                            out.write(src.read_bytes())
                rollback.pop_all()
        raise SystemExit(status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", type=Path, help="create a private checkout here if inputs are stored")
    mode.add_argument("--render", action="store_true", help="regenerate the verdict of record")
    parser.add_argument("names", nargs="*", help="only prepare these logical inputs (default all)")
    args = parser.parse_args()
    if args.render:
        if args.names:
            parser.error("the verdict requires all stored inputs")
        with inputs(ROOT, OUTPUTS) as tree:
            result = subprocess.run([*pinned_klt(ROOT), "signoff", "--manifest", BLOCK + ".json",
                                     "--format", "json"], cwd=tree, stdout=subprocess.PIPE)
            # klt exits 3 for a real grading with unmet items.
            if result.returncode not in (0, 3) or not json.loads(result.stdout).get("items"):
                sys.exit("klt signoff did not produce a verdict")
            (ROOT / (BLOCK + ".signoff.json")).write_bytes(result.stdout)
        return
    with isolated_git():
        entries = selected()
        if args.names:
            if not set(args.names) <= OUTPUTS:
                parser.error("unknown ADC output")
            entries = {k: v for k, v in entries.items() if k in args.names}
        if entries and args.prepare:
            _prepare(ROOT, args.prepare.resolve(), entries)
    print(f"artifacts: {len(entries)} stored output(s) selected", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, AttributeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"artifact check failed: {exc}")
