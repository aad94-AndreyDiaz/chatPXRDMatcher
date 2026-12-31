"""Portable resources and real local HTTP integration, without external data."""
from __future__ import annotations

import http.client
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from pxrd_backend.config.paths import project_root
from pxrd_backend.config.platform import _quota_limit, available_cpu_count, worker_start_method
from pxrd_frontend.web.server import LocalHTTPServer, MAX_EXPERIMENTAL_BYTES, import_experimental
from pxrd_frontend.web.native_picker import choose_file
from test_monorepo import create_fixture


def _simulated_picker_worker(sender, kind, directory, filename):
    # Stand in for the OS dialog while exercising real spawn + pipe handling.
    sender.send({"path": None if filename.startswith("cancel") else str(Path(directory) / filename)})
    sender.close()


class NativePickerTests(unittest.TestCase):
    def test_direct_paths_and_cancellation_in_spawned_dialog(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            create_fixture(root)
            files = {"cache": root / "data/CompositionCukaCache.npz",
                     "experimental": root / "data/experiment.xy"}
            cancel_file = root / "data/cancel.xy"
            cancel_file.write_text("10 20")
            with patch("pxrd_frontend.web.native_picker.native_picker_available", return_value=True), \
                 patch("pxrd_frontend.web.native_picker._picker_worker", new=_simulated_picker_worker):
                for kind, path in files.items():
                    with self.subTest(kind=kind):
                        self.assertEqual(choose_file(kind, str(path)), {"path": str(path)})
                self.assertEqual(choose_file("experimental", str(cancel_file)), {"path": None})
                with self.assertRaisesRegex(ValueError, "supported"):
                    choose_file("cache", str(files["experimental"]))
            with patch("pxrd_frontend.web.native_picker.native_picker_available", return_value=False):
                with self.assertRaisesRegex(RuntimeError, "No graphical desktop"):
                    choose_file("cache", str(files["cache"]))
            with self.assertRaisesRegex(ValueError, "Unknown file type"):
                choose_file("not-a-file-type", "")
            self.assertFalse((root / "data/experimental_uploads").exists())


class PlatformTests(unittest.TestCase):
    def test_container_cpu_quota_and_slurm(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cpu.max").write_text("250000 100000")
            self.assertEqual(_quota_limit(root), 3)
            (root / "cpu.max").write_text("max 100000")
            (root / "cpu").mkdir()
            (root / "cpu/cpu.cfs_quota_us").write_text("100000")
            (root / "cpu/cpu.cfs_period_us").write_text("100000")
            self.assertEqual(_quota_limit(root), 1)
        with patch.dict(os.environ, {"SLURM_CPUS_PER_TASK": "1"}):
            self.assertEqual(available_cpu_count(), 1)

    def test_frozen_app_path_and_worker_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            app = root / "PXRD.app/Contents/MacOS/PXRD"
            with patch.dict(os.environ, {"PXRD_PROJECT_ROOT": ""}), \
                 patch.object(sys, "frozen", True, create=True), \
                 patch.object(sys, "executable", str(app)):
                self.assertEqual(project_root(), root)
                self.assertEqual(worker_start_method(), "spawn")
        self.assertIn(worker_start_method(), {"spawn", "forkserver"})


class WebTests(unittest.TestCase):
    def test_native_picker_import_preserves_files_and_security(self):
        payload = b"10 100\n20 50\n"
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
            root = Path(tmp).resolve()
            with LocalHTTPServer(("127.0.0.1", 0)) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()

                def upload(name, *, data=payload, headers=None, expected=200):
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                    h = {"X-PXRD-Token": server.token, "Content-Type": "application/octet-stream"}
                    h.update(headers or {})
                    try:
                        connection.request("POST", "/api/experimental?" + urlencode({"filename": name}), data, h)
                        response = connection.getresponse()
                        content = json.loads(response.read())
                        self.assertEqual(response.status, expected, content)
                        return content
                    finally:
                        connection.close()

                try:
                    first = Path(upload("measurement 1.XY")["path"])
                    second = Path(upload("measurement 1.XY", data=b"30 100\n40 50\n")["path"])
                    self.assertEqual(first.name, "measurement 1.XY")
                    self.assertEqual(first.parent.parent, root / "data/experimental_uploads")
                    self.assertNotEqual(first, second)
                    self.assertEqual(first.read_bytes(), payload)
                    self.assertEqual(second.read_bytes(), b"30 100\n40 50\n")
                    upload("../escape.xy", expected=400)
                    upload("..\\escape.xy", expected=400)
                    upload("CON.xy", expected=400)
                    upload("cache.npz", expected=400)
                    upload("empty.xy", data=b"", expected=400)
                    upload("test.xy", headers={"Content-Length": str(MAX_EXPERIMENTAL_BYTES + 1)}, expected=400)
                    upload("test.xy", headers={"Content-Type": "text/plain"}, expected=400)
                    upload("test.xy", headers={"X-PXRD-Token": ""}, expected=403)
                    upload("test.xy", headers={"Origin": "https://malicious.example"}, expected=403)
                    with self.assertRaisesRegex(ValueError, "Incomplete"):
                        import_experimental("truncated.xy", io.BytesIO(payload), len(payload) + 1)
                    self.assertEqual(len(list((root / "data/experimental_uploads").iterdir())), 2)
                finally:
                    server.shutdown()
                    thread.join()

    def test_local_match_discovery_plot_exports_and_security(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
            root = Path(tmp).resolve()
            create_fixture(root)
            with LocalHTTPServer(("127.0.0.1", 0)) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()

                def request(path, body=None, *, authenticated=True, headers=None, expected=200):
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                    h = {"X-PXRD-Token": server.token} if authenticated else {}
                    h.update(headers or {})
                    if isinstance(body, bytes):
                        h["Content-Type"] = "application/octet-stream"
                        data = body
                    elif body is not None:
                        h["Content-Type"] = "application/json"
                        data = json.dumps(body)
                    else:
                        data = None
                    try:
                        connection.request("GET" if body is None else "POST", path, data, h)
                        response = connection.getresponse()
                        content = response.read()
                        self.assertEqual(response.status, expected, content)
                        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
                        return json.loads(content) if response.getheader("Content-Type") == "application/json" else content
                    finally:
                        connection.close()

                try:
                    self.assertIn(server.token.encode(), request("/", authenticated=False))
                    self.assertIn(b"fetch", request("/app.js", authenticated=False))
                    request("/api/config", authenticated=False, expected=403)
                    request("/api/config", headers={"Host": "malicious.example"}, expected=403)
                    request("/api/config", headers={"Origin": "https://malicious.example"}, expected=403)
                    config = request("/api/config")
                    self.assertIn("nproc", config["match"])
                    self.assertIsInstance(config["native_file_picker"], bool)
                    request("/api/files", expected=404)
                    request("/api/pick-file", {"kind": "cache", "path": ""}, authenticated=False, expected=403)
                    reference_path = str(root / "data/CompositionCukaCache.npz")
                    with patch("pxrd_frontend.web.server.choose_file", return_value={"path": reference_path}) as picker:
                        self.assertEqual(request("/api/pick-file", {"kind": "cache", "path": ""}), {"path": reference_path})
                        picker.assert_called_once_with("cache", "")
                    with patch("pxrd_frontend.web.server.choose_file", return_value={"path": None}):
                        self.assertEqual(request("/api/pick-file", {"kind": "cache", "path": ""}), {"path": None})
                    with patch("pxrd_frontend.web.server.native_picker_available", return_value=False):
                        self.assertFalse(request("/api/config")["native_file_picker"])
                    found = request("/api/discover", {"cache_file": "missing/CompositionCukaCache.npz"})
                    self.assertEqual(Path(found["cache_file"]["path"]), root / "data/CompositionCukaCache.npz")
                    imported = request("/api/experimental?filename=experiment.xy",
                                       (root / "data/experiment.xy").read_bytes())
                    payload = {"match": {"nproc": 1, "ranges_per_process": 2, "top_n": 3,
                               "included_elements": "cu O", "excluded_elements": "", "target_composition_known": True,
                               "target_composition": "C", "compositional_guess_enabled": True,
                               "compositional_guess_composition": "Cu2O2"},
                               "desktop": {"experimental_file": imported["path"],
                               "output_figure": "results/comparison.png", "output_matchlist": "results/matches.csv"}}
                    conflict = {**payload, "match": {**payload["match"], "included_elements": "C", "excluded_elements": "C"}}
                    request("/api/start", conflict, expected=400)
                    entered = threading.Event()
                    allow_cleanup = threading.Event()

                    def waiting_pipeline(*args, cancel_check, stage_cb, **kwargs):
                        stage_cb({"name": "Preparing PXRD cache", "completed": 1048576,
                                  "total": 4194304, "unit": "bytes", "detail": "composition_utf8.npy"})
                        entered.set()
                        if not allow_cleanup.wait(timeout=10):
                            raise RuntimeError("Cancellation test timed out")
                        cancel_check()
                        raise AssertionError("The cancellation callback did not raise")

                    with patch("pxrd_frontend.web.session.run_matching_pipeline", side_effect=waiting_pipeline):
                        started = request("/api/start", payload)
                        self.assertTrue(entered.wait(timeout=5))
                        run_generation = started["generation"]
                        try:
                            stage = request("/api/status")["stage"]
                            self.assertEqual(stage["name"], "Preparing PXRD cache")
                            self.assertEqual(stage["completed"], 1048576)
                            self.assertEqual(stage["total"], 4194304)
                            self.assertGreaterEqual(stage["elapsed_seconds"], 0)
                            request("/api/stop", {"generation": run_generation}, authenticated=False, expected=403)
                            request("/api/stop", {"generation": run_generation - 1}, expected=400)
                            self.assertEqual(request("/api/stop", {"generation": run_generation})["state"], "stopping")
                            request("/api/start", payload, expected=400)
                            self.assertEqual(request("/api/stop", {"generation": run_generation})["state"], "stopping")
                        finally:
                            allow_cleanup.set()
                        deadline = time.monotonic() + 10
                        while time.monotonic() < deadline:
                            stopped = request("/api/status")
                            if stopped["state"] == "stopped":
                                break
                            time.sleep(0.05)
                        self.assertEqual(stopped["state"], "stopped", stopped)
                        self.assertEqual(stopped["runs"], [])
                        self.assertEqual(stopped["error"], "")
                        self.assertFalse((root / "results/matches.csv").exists())
                    # A stopped batch must not poison subsequent matching runs.
                    restarted = request("/api/start", payload)
                    self.assertGreater(restarted["generation"], run_generation)
                    request("/api/stop", {"generation": run_generation}, expected=400)
                    deadline = time.monotonic() + 90
                    while time.monotonic() < deadline:
                        status = request("/api/status")
                        if status["state"] != "running":
                            break
                        time.sleep(0.1)
                    self.assertEqual(status["state"], "done", status)
                    self.assertEqual(status["runs"][0]["structures"], 2)
                    top = request("/api/rows?run=0&kind=top")["rows"]
                    self.assertEqual(top[0]["full_name"], "OQMD_structure_1")
                    target = request("/api/rows?run=0&kind=target")["rows"]
                    self.assertEqual(target[0]["composition"], "C")
                    self.assertEqual(request("/api/rows?run=0&kind=guess")["total"], 2)
                    plot = request("/api/plot?run=0&index=0&x=2theta&y=sqrt")
                    self.assertEqual(len(plot["simulated"]["x"]), 3)
                    self.assertGreater(request("/api/search?formula=CuO")["total"], 0)
                    self.assertTrue((root / "results/matches.csv").is_file())
                    self.assertIn('# Required elements,"Cu, O"', (root / "results/matches.csv").read_text())
                    self.assertTrue((root / "results/comparison.png").is_file())
                    saved = request("/api/save", {"run": 0, "kind": "figure", "index": 0,
                                    "path": "results/other.png", "x_mode": "d", "y_mode": "intensity"})
                    self.assertTrue(Path(saved["path"]).is_file())
                    saved_default = request("/api/save", {"run": 0, "kind": "csv", "path": ""})
                    self.assertEqual(Path(saved_default["path"]), Path(imported["path"]).with_name("experiment_matches.csv"))
                    self.assertTrue(Path(saved_default["path"]).is_file())
                    # Real HTTP single-shift runs, including the shifted plot coordinates.
                    for shift in (-0.03, 0.03):
                        payload["match"].update(perturbation_enabled=True, perturbation_mode="single",
                                                perturbation_shift=shift, perturbation_range=0.3,
                                                perturbation_count=7)
                        started = request("/api/start", payload)
                        self.assertEqual(started["progress"][1], 1)
                        deadline = time.monotonic() + 90
                        while time.monotonic() < deadline:
                            status = request("/api/status")
                            if status["state"] != "running":
                                break
                            time.sleep(0.1)
                        self.assertEqual(status["state"], "done", status)
                        self.assertEqual(len(status["runs"]), 1)
                        self.assertAlmostEqual(status["runs"][0]["shift"], shift)
                        plot = request("/api/plot?run=0&index=0&x=2theta&y=sqrt")
                        for angle, actual in zip((20.0, 35.0, 50.0), plot["experimental"]["x"]):
                            self.assertAlmostEqual(actual, angle + shift, places=4)
                        saved = request("/api/save", {"run": 0, "kind": "csv", "path": ""})
                        report = Path(saved["path"]).read_text()
                        self.assertIn("# Perturbation mode,single", report)
                        self.assertIn("# Perturbation run count,1", report)
                finally:
                    server.shutdown()
                    thread.join()
                    server.session.results.clear()


if __name__ == "__main__":
    unittest.main()
