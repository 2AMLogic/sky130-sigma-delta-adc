"""Stored-output fixtures. Only the loopback broker serves bytes to the real klt."""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import artifacts as store

sys.path.insert(0, str(store.ROOT / "manifests"))
import check_content_hashes as pins

BASE = "176cc22ff8852ff028b9ddde0b9f17769ca12149"
REPO = "2AMLogic/sky130-sigma-delta-adc"


def setUpModule():
    # This suite creates and commits in independent repositories. A hook's
    # Git environment would override even git -C in their subprocesses.
    unittest.enterModuleContext(store.isolated_git())


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def commit(root):
    git(root, "add", "-A")
    git(root, "-c", "user.name=Fixture", "-c", "user.email=test@example.org",
        "commit", "-qm", "Fixture revision")


class HookEnvironment(unittest.TestCase):
    def test_fixture_commits_leave_the_callers_head_index_and_files_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            git(parent, "init", "-q")
            tracked = parent / "tracked"
            tracked.write_text("committed")
            commit(parent)
            tracked.write_text("staged")
            git(parent, "add", "tracked")
            tracked.write_text("unstaged")
            index = parent / ".git/index"
            head = git(parent, "rev-parse", "HEAD")
            staged = index.read_bytes()
            for extra in ({}, {"GIT_DIR": str(parent / ".git")}):
                with self.subTest(extra=extra):
                    result = subprocess.run(
                        [sys.executable, "-I", "-m", "unittest", "discover", "-s", "scripts",
                         "-p", "test_artifacts.py", "-k", "test_selection_is_explicit_and_append_only"],
                        cwd=store.ROOT, env={**os.environ, "GIT_INDEX_FILE": str(index), **extra},
                        text=True, capture_output=True)
                    self.assertEqual(git(parent, "rev-parse", "HEAD"), head)
                    self.assertEqual(index.read_bytes(), staged)
                    self.assertEqual(git(parent, "show", ":tracked"), b"staged")
                    self.assertEqual(tracked.read_text(), "unstaged")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("Ran 1 test", result.stderr)


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj) + "\n")


def key(digest):
    return f"evidence/{REPO.replace('/', '__')}/{digest[:2]}/{digest}"


def revision(root, objects):
    selection = {}
    for name, data in objects.items():
        digest = hashlib.sha256(data).hexdigest()
        selection[name] = digest
        media = {".json": "application/json", ".gz": "application/gzip"}.get(
            Path(name).suffix, "application/octet-stream")
        entry = {"name": name, "kind": "evidence", "sha256": digest, "size": len(data),
                 "media_type": media, "uri": "artifact:" + key(digest),
                 "producer": {"tool": "klt", "version": "0.10.0", "loom.repo": REPO, "commit": BASE}}
        write(root / store.manifest(digest), {"schema_version": 1, "entries": [entry]})
        write(root / f"manifests/artifacts/{digest}.summary.json", {
            "name": name, "sha256": digest, "design_revision": BASE, "tools": {"klt": "0.10.0"},
            "pdk": "sky130A@f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7",
            "command": f"git show {BASE}:{name}", "checks": {"fixture": "replay recorded verdict"}})
    write(root / store.INDEX, selection)
    commit(root)


def checkout(root, *scripts):
    # Pin the replay independently of later changes to the real ADC.
    git(store.ROOT, "clone", "-q", "--shared", "--no-checkout", ".", str(root))
    git(root, "checkout", "-q", "--detach", BASE)
    for script in ("scripts/artifacts.py", *scripts):
        shutil.copy2(store.ROOT / script, root / script)


@contextmanager
def broker(objects):
    blobs = {hashlib.sha256(data).hexdigest(): data for data in objects.values()}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            digest = request["sha256"]
            if (self.path not in ("/v1/stat", "/v1/get") or request["repo"] != REPO
                    or request["kind"] != "evidence"):
                self.send_error(403)
                return
            answer = {"key": key(digest), "exists": digest in blobs,
                      "size": len(blobs.get(digest, b"")), "url": f"{url}/{digest}"}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(answer).encode())

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(blobs[self.path[1:]])

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            with patch.dict(os.environ, KLT_ARTIFACT_BROKER=url):
                yield blobs
        finally:
            server.shutdown()
            thread.join()


class Selection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        git(self.root, "init", "-q")
        self.data = {name: name.encode() + b" new" for name in store.OUTPUTS}
        revision(self.root, self.data)

    def test_selection_is_explicit_and_append_only(self):
        old = store.selected(self.root)
        old_files = {p: p.read_bytes() for p in (self.root / "manifests/artifacts").iterdir()}
        new = {name: value + b"!" for name, value in self.data.items()}
        revision(self.root, new)
        selected = store.selected(self.root)
        for path, data in old_files.items():
            self.assertEqual(path.read_bytes(), data)
        for name, value in new.items():
            digest = hashlib.sha256(value).hexdigest()
            self.assertNotEqual(old[name]["sha256"], digest)
            self.assertEqual(store.expected(self.root, name, selected), digest)
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(self.data[name])
        commit(self.root)
        for name, value in new.items():
            self.assertEqual(store.expected(self.root, name, selected), hashlib.sha256(value).hexdigest())

    def test_wrong_or_ambiguous_manifest_is_refused_offline(self):
        entry = store.selected(self.root)[store.DIGITAL]
        path = self.root / store.manifest(entry["sha256"])
        for entries in ([], [entry, entry], [dict(entry, name=store.TOP)],
                        [dict(entry, sha256="0" * 64)], [dict(entry, media_type="")],
                        [dict(entry, uri="artifact:" + key("a" * 64))]):
            with self.subTest(entries=entries):
                write(path, {"schema_version": 1, "entries": entries})
                commit(self.root)
                with self.assertRaises(ValueError):
                    store.selected(self.root)

    def test_uncommitted_selection_and_wrong_summary_are_refused(self):
        entry = store.selected(self.root)[store.DIGITAL]
        path = self.root / f"manifests/artifacts/{entry['sha256']}.summary.json"
        write(path, {**json.loads(path.read_text()), "sha256": "a" * 64})
        with self.assertRaisesRegex(ValueError, "HEAD"):
            store.selected(self.root)
        commit(self.root)
        with self.assertRaisesRegex(ValueError, "summary"):
            store.selected(self.root)
        write(self.root / store.INDEX, {})
        with self.assertRaisesRegex(ValueError, "HEAD"):
            store.selected(self.root)

    def test_custody_is_exact_and_never_local(self):
        entry = store.selected(self.root)[store.TOP]
        path = self.root / store.TOP
        path.parent.mkdir(parents=True)
        path.write_bytes(self.data[store.TOP])
        identity = {k: entry[k] for k in ("name", "sha256", "size")}
        ok = dict(identity, status="ok")
        report = dict(schema_version=1, manifest=store.manifest(entry["sha256"]), status="ok", entry_count=1,
                      failed_count=0, entries=[ok])
        for change in ({"mode": "local"}, {"status": "failed"}, {"entries": []},
                       {"manifest": "other.json"}, {"entries": [ok, ok]},
                       *({"entries": [dict(ok, **delta)]} for delta in (
                           {"name": store.DIGITAL}, {"sha256": "0" * 64}, {"key": "other"},
                           {"size": 7}, {"status": "missing"}, {"status": "hash_mismatch"}))):
            with self.subTest(change=change), patch.object(subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, json.dumps({**report, **change}))
                with self.assertRaisesRegex(ValueError, "broker verification"):
                    store.fetch(self.root, entry, path, ["klt"])
                self.assertEqual(run.call_count, 1)
        receipt = dict(identity, status="verified", key=entry["uri"].removeprefix("artifact:"),
                       schema_version=1, output=str(path))
        for change in ({"key": "other"}, {"name": store.TRAN}, {"sha256": "0" * 64}, {}):
            with self.subTest(change=change), patch.object(subprocess, "run") as run:
                path.write_bytes(self.data[store.TOP][:-1] + b"?")
                run.side_effect = [subprocess.CompletedProcess([], 0, json.dumps(obj))
                                   for obj in (report, {**receipt, **change})]
                with self.assertRaisesRegex(ValueError, "fetched output"):
                    store.fetch(self.root, entry, path, ["klt"])


class BrokerReplay(unittest.TestCase):
    def run_cli(self, root, script, *args, status=0):
        result = subprocess.run([sys.executable, "-I", script, *args], cwd=root,
                                text=True, capture_output=True, timeout=90)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result.stderr

    def test_gh_launch_failures_with_stored_gds(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp).resolve()
            root = scratch / "source"
            suite = "attestation/test_item8_envelope.py"
            checkout(root, "attestation/item8_envelope.py", suite)
            gds = root / store.DIGITAL
            objects = {store.DIGITAL: gds.read_bytes()}
            gds.unlink()
            revision(root, objects)
            # Exercise uv's relocatable launcher even when CI pip-installs klt.
            if klt := shutil.which("klt"):
                (scratch / "real-klt").symlink_to(klt)
                launcher = scratch / "klt"
                launcher.write_text('''#!/bin/sh
exec "$(dirname -- "$(realpath -- "$0")")"/real-klt "$@"
''')
                launcher.chmod(0o755)
            with broker(objects), patch.dict(os.environ, PATH=str(scratch) + os.pathsep + os.environ["PATH"]):
                self.run_cli(root, suite, "GhLaunchFailure")

    def test_item8_binds_the_selected_def_in_both_workflow_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp).resolve()
            root = scratch / "source"
            script = "attestation/item8_envelope.py"
            checkout(root, script)
            report = root / "measurements/characterization.md"
            citation = f"`{store.DIGITAL}`"
            report.write_text(report.read_text().replace(citation, f"{citation}, `{store.DEF}`"))
            route = root / store.DEF
            selected = route.read_bytes()
            old = git(root, "show", f"aa28d97e19ec121c6691dffc7d3f97377962e7ec:{store.DEF}")
            route.write_bytes(old)
            # An uncited selection need not be available to check this report.
            revision(root, {store.DEF: selected, store.TOP: b"uncited"})
            gh = scratch / "gh"
            gh.write_text("#!/bin/sh\necho OPEN\n")
            gh.chmod(0o755)
            envelope = root / "attestation/item8-envelope.json"
            checks = [("--check",), ("--check", "--verify-issues")]
            with broker({store.DEF: selected}) as blobs, patch.dict(
                    os.environ, PATH=str(scratch) + os.pathsep + os.environ["PATH"]):
                self.run_cli(root, script)
                correct = envelope.read_text()
                digest = hashlib.sha256(selected).hexdigest()
                self.assertEqual(json.loads(correct)["metrics"]["evidence_sha256"][store.DEF],
                                 "sha256:" + digest)
                self.assertEqual(route.read_bytes(), old)
                for args in checks:
                    self.run_cli(root, script, *args)
                envelope.write_text(correct.replace(digest, hashlib.sha256(old).hexdigest()))
                for args in checks:
                    self.assertIn("is stale", self.run_cli(root, script, *args, status=1))
                envelope.write_text(correct)
                route.unlink()
                self.run_cli(root, script, "--check")
                # Even a matching local copy cannot replace missing custody.
                route.write_bytes(selected)
                del blobs[digest]
                for args in [(), *checks]:
                    self.assertIn("missing", self.run_cli(root, script, *args, status=1))
                self.assertEqual(envelope.read_text(), correct)

    def test_regenerate_and_check_a_second_stored_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp).resolve()
            root = scratch / "source"
            script = "layout/digital/run_spef.py"
            checkout(root, script)
            objects = {name: (root / name).read_bytes()
                       for name in (store.DIGITAL, store.DEF, store.EXTRACT)}
            for name in objects:
                (root / name).unlink()
            report = root / store.EXTRACT
            spef = report.with_name("decimator.spef")
            sta = report.with_name("sta-spef-decimator.report.json")
            for path in (spef, sta):
                path.rename(scratch / path.name)
            revision(root, objects)
            # Replay the recorded engine outputs with a new elapsed time.
            # Artifact verification and retrieval still use the pinned klt.
            extract = json.loads(gzip.decompress(objects[store.EXTRACT]))
            extract["timing"]["total_seconds"] += 1
            write(scratch / "extract.json", extract)
            shim = scratch / "klt"
            shim.write_text(f"""#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path

here = Path(__file__).parent
if sys.argv[1] == "pdk":
    stamp = json.loads(Path("sim/pdk.json").read_text())["sources_stamp"]
    print(json.dumps({{"root": "fixture", "version": stamp}}))
elif sys.argv[1] in ("extract", "sta"):
    if "--check" in sys.argv:
        sys.exit(0)
    if sys.argv[1] == "extract":
        shutil.copyfile(here / "decimator.spef", "decimator.spef")
        report = json.loads((here / "extract.json").read_text())
        report["spef_path"] = str(Path("decimator.spef").resolve())
        print(json.dumps(report))
    else:
        sys.stdout.buffer.write((here / "sta-spef-decimator.report.json").read_bytes())
else:
    klt = {store.pinned_klt(root)!r}
    os.execvp(klt[0], klt + sys.argv[1:])
""")
            shim.chmod(0o755)
            with broker(objects) as blobs, patch.dict(
                    os.environ, PATH=str(scratch) + os.pathsep + os.environ["PATH"]):
                # Regeneration needs custody of the route only. Even an
                # unreachable previous report cannot block its successor.
                old = hashlib.sha256(objects[store.EXTRACT]).hexdigest()
                del blobs[old]
                self.run_cli(root, script)
                objects[store.EXTRACT] = report.read_bytes()
                self.assertEqual(json.loads(gzip.decompress(objects[store.EXTRACT])), extract)
                self.assertIn("append-only", self.run_cli(root, script, status=1))
                self.assertEqual(report.read_bytes(), objects[store.EXTRACT])
                for path in (spef, sta):
                    self.assertEqual(path.read_bytes(), (scratch / path.name).read_bytes())
                for name in (store.DIGITAL, store.DEF):
                    self.assertFalse((root / name).exists())

                report.unlink()
                revision(root, objects)
                self.assertTrue((root / store.manifest(old)).is_file())
                self.assertIn("missing", self.run_cli(root, script, "--check", status=1))
                blobs[hashlib.sha256(objects[store.EXTRACT]).hexdigest()] = objects[store.EXTRACT]
                self.run_cli(root, script, "--check")
                self.assertFalse(report.exists())

    def test_content_hashes_use_the_manifest_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "source"
            script = "manifests/check_content_hashes.py"
            checkout(root, script)
            manifest = root / (store.BLOCK + ".json")
            # BASE predates storage. A checkout that never had a selection
            # can still be checked using just its tracked evidence.
            self.assertEqual(pins.check_manifest(manifest), [])
            data = json.loads(manifest.read_text())
            citation = data["evidence"]["5.analog"][1]
            old_pin = citation["content_hash"]
            new_pin = "sha256:" + "9" * 64
            # Leave the old, matching report tracked. Only the broker has
            # the report for the new input. The uncited top stays offline.
            report = {"provenance": {"input": {"content_hash": new_pin}}}
            objects = {store.TRAN: json.dumps(report).encode()}
            revision(root, {**objects, store.TOP: b"uncited"})
            candidate = manifest.with_name("candidate.json")
            citation["content_hash"] = new_pin
            write(candidate, data)

            def assert_rejected(*details):
                violations = pins.check_manifest(manifest)
                self.assertEqual(len(violations), 1, violations)
                result = subprocess.run(
                    [sys.executable, "-I", script, "--manifest", str(manifest)],
                    cwd=store.ROOT, text=True, capture_output=True, timeout=90)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                for detail in details:
                    self.assertIn(detail, violations[0])
                    self.assertIn(detail, result.stdout)

            with broker(objects) as blobs:
                assert_rejected("5.analog[1]", old_pin, new_pin)
                # Only the evidence comes from the private clone. The caller's
                # untracked candidate pins the new input and must pass.
                self.run_cli(root, script, "--manifest", str(candidate))
                self.assertEqual(pins.check_manifest(candidate), [])
                blobs.clear()
                assert_rejected(store.TRAN, "missing")
            (root / store.INDEX).unlink()
            assert_rejected(store.INDEX)

    def test_record_and_drc_over_verified_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "source"
            checkout(root)
            objects = {name: (root / name).read_bytes() for name in store.OUTPUTS}
            for name in objects:
                if name in (store.DIGITAL, store.DEF):
                    (root / name).unlink()
                else:
                    (root / name).write_bytes(b"older tracked revision")
            revision(root, objects)
            # A hook's absolute index lacks the selected GDS. Both rendering and
            # regrading must see the verified replacement in the private index.
            index = root / ".git/index"
            before = index.read_bytes()
            with broker(objects) as blobs, patch.dict(os.environ, GIT_INDEX_FILE=str(index)):
                record = store.BLOCK + ".signoff.json"
                original = (root / record).read_bytes()
                subprocess.run([sys.executable, "-I", "scripts/artifacts.py", "--render"],
                               cwd=root, check=True)

                def verdicts(data):
                    return [(row["partition"], row["id"], row["status"], row["reason"])
                            for row in json.loads(data)["items"]]

                self.assertEqual(verdicts((root / record).read_bytes()), verdicts(original))
                (root / record).write_bytes(original)
                with store.inputs(root, store.OUTPUTS) as tree:
                    for name, data in objects.items():
                        self.assertEqual((tree / name).read_bytes(), data)
                    klt = store.pinned_klt(tree)
                    subprocess.run([*klt, "signoff", "--manifest", record.replace(".signoff", ""),
                                    "--check", record], cwd=tree, check=True)
                    item8 = [sys.executable, "-I", "attestation/item8_envelope.py", "--check"]
                    subprocess.run(item8, cwd=tree, check=True)
                    # Item 8 binds the bytes of the whole report.
                    report = json.loads((tree / store.TRAN).read_text())
                    report["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
                    write(tree / store.TRAN, report)
                    self.assertEqual(subprocess.run(item8, cwd=tree, capture_output=True).returncode, 1)
                    drc = [*klt, "drc", "--check", "layout/top/drc.report.json"]
                    subprocess.run(drc, cwd=tree, check=True)
                    (tree / store.TOP).write_bytes(b"stale")
                    self.assertEqual(subprocess.run(drc, cwd=tree, capture_output=True).returncode, 3)
                self.assertEqual(os.environ["GIT_INDEX_FILE"], str(index))
                self.assertEqual(index.read_bytes(), before)
                self.assertFalse((root / store.DIGITAL).exists())
                self.assertEqual((root / store.TOP).read_bytes(), b"older tracked revision")
                entry = store.selected(root)[store.TRAN]
                digest = entry["sha256"]
                data = blobs[digest]
                blobs[digest] = data[:-1] + bytes([data[-1] ^ 1])
                with self.assertRaisesRegex(ValueError, "hash_mismatch"):
                    store.fetch(root, entry, root / "bad", klt)
                del blobs[digest]
                with self.assertRaisesRegex(ValueError, "missing"):
                    store.fetch(root, entry, root / "bad", klt)
                self.assertFalse((root / "bad").exists())

    def test_stored_def_competing_writer_preserves_the_first_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp).resolve()
            root = scratch / "source"
            checkout(root, "layout/digital/run_sta_din.py")
            digital = root / "layout/digital"
            runner = digital / "run_sta_din.py"
            objects = {store.DEF: (root / store.DEF).read_bytes()}
            (root / store.DEF).unlink()
            evidence = [*digital.glob("sta_io_din_*_request.json"), *digital.glob("sta-io-din-*.json")]
            self.assertEqual(len(evidence), 5)
            for path in evidence:
                path.rename(scratch / path.name)
            revision(root, objects)

            # Replay only PDK discovery and STA. During the first STA call,
            # run the competing CLI synchronously so there's no timing race.
            shim = scratch / "klt"
            shim.write_text(f"""#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path

here = Path(__file__).parent
if sys.argv[1] == "pdk":
    stamp = json.loads(Path("sim/pdk.json").read_text())["sources_stamp"]
    print(json.dumps({{"root": "fixture", "version": stamp}}))
elif sys.argv[1] == "sta":
    request = Path(sys.argv[2])
    calls = here / "calls"
    first = not calls.exists()
    with calls.open("a") as log:
        log.write(request.name + "\\n")
    if first:
        other = subprocess.run([sys.executable, "-I", {str(runner)!r}], capture_output=True, text=True)
        (here / "other").write_text(json.dumps([other.returncode, other.stdout, other.stderr]))
    group = request.stem.split("_")[3]
    sys.stdout.buffer.write((here / f"sta-io-din-decimator.{{group}}.report.json").read_bytes())
else:
    klt = {store.pinned_klt(root)!r}
    os.execvp(klt[0], klt + sys.argv[1:])
""")
            shim.chmod(0o755)
            with broker(objects), patch.dict(os.environ, PATH=str(scratch) + os.pathsep + os.environ["PATH"]):
                first = subprocess.run([sys.executable, "-I", str(runner)], cwd=root, text=True,
                                       capture_output=True, timeout=90)
            self.assertEqual(first.returncode, 0, first.stderr)
            code, out, err = json.loads((scratch / "other").read_text())
            self.assertEqual(code, 1)
            self.assertIn("another writer", err)
            self.assertNotIn("written", out)
            self.assertEqual((scratch / "calls").read_text().splitlines(),
                             ["sta_io_din_ss1v60_request.json", "sta_io_din_rest_request.json"])
            for path in evidence:
                self.assertEqual(path.read_bytes(), (scratch / path.name).read_bytes())
            self.assertFalse((root / store.DEF).exists())
