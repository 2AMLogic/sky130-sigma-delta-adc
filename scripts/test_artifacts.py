"""Stored-output fixtures. Only the loopback broker serves bytes to the real klt."""
import hashlib
import json
import os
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

BASE = "176cc22ff8852ff028b9ddde0b9f17769ca12149"
REPO = "2AMLogic/sky130-sigma-delta-adc"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def commit(root):
    git(root, "add", "-A")
    git(root, "-c", "user.name=Fixture", "-c", "user.email=test@example.org",
        "commit", "-qm", "Fixture revision")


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
    def test_record_and_drc_over_verified_inputs(self):
        # Pin the replay independently of later changes to the real ADC.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            git(store.ROOT, "clone", "-q", "--shared", "--no-checkout", ".", str(root))
            git(root, "checkout", "-q", "--detach", BASE)
            objects = {name: (root / name).read_bytes() for name in store.OUTPUTS}
            for name in objects:
                if name in (store.DIGITAL, store.DEF):
                    (root / name).unlink()
                else:
                    (root / name).write_bytes(b"older tracked revision")
            revision(root, objects)
            with broker(objects) as blobs:
                with store.inputs(root, store.OUTPUTS) as tree:
                    for name, data in objects.items():
                        self.assertEqual((tree / name).read_bytes(), data)
                    klt = store.pinned_klt(tree)
                    record = "manifests/sky130-sigma-delta-adc.signoff.json"
                    subprocess.run([*klt, "signoff", "--manifest", record.replace(".signoff", ""),
                                    "--check", record], cwd=tree, check=True)
                    item8 = [sys.executable, "-I", "attestation/item8_envelope.py", "--check"]
                    pins = [sys.executable, "-I", "manifests/check_content_hashes.py"]
                    subprocess.run(item8, cwd=tree, check=True)
                    subprocess.run(pins, cwd=tree, check=True)
                    # The report digest selects it, but the citation still pins
                    # the netlist and the grader must preserve check_failed.
                    report = json.loads((tree / store.TRAN).read_text())
                    report["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
                    write(tree / store.TRAN, report)
                    for cmd in (item8, pins):
                        self.assertEqual(subprocess.run(cmd, cwd=tree, capture_output=True).returncode, 1)
                    drc = [*klt, "drc", "--check", "layout/top/drc.report.json"]
                    subprocess.run(drc, cwd=tree, check=True)
                    (tree / store.TOP).write_bytes(b"stale")
                    self.assertEqual(subprocess.run(drc, cwd=tree, capture_output=True).returncode, 3)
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
