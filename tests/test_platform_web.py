"""Portable resources and real local HTTP integration, without external data."""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from pxrd_backend.config.paths import project_root
from pxrd_backend.config.platform import _quota_limit, available_cpu_count, worker_start_method
from pxrd_frontend.web.server import LocalHTTPServer
from test_monorepo import create_fixture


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
                    if body is not None:
                        h["Content-Type"] = "application/json"
                    try:
                        connection.request("GET" if body is None else "POST", path,
                                           None if body is None else json.dumps(body), h)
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
                    found = request("/api/discover", {"cache_file": "missing/smallCukaCache.npz",
                                    "composition_file": "missing/cif_composition_list.csv"})
                    self.assertEqual(Path(found["cache_file"]["path"]), root / "data/smallCukaCache.npz")
                    self.assertEqual(Path(found["composition_file"]["path"]), root / "data/cif_composition_list.csv")
                    request("/api/start", {"match": {"nproc": 1, "ranges_per_process": 2, "top_n": 3,
                            "excluded_elements": "C", "target_composition_known": True,
                            "target_composition": "C", "compositional_guess_enabled": True,
                            "compositional_guess_composition": "Cu2O2"},
                            "desktop": {"experimental_file": "data/experiment.xy",
                            "output_figure": "results/comparison.png", "output_matchlist": "results/matches.csv"}})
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
                    self.assertTrue((root / "results/comparison.png").is_file())
                    saved = request("/api/save", {"run": 0, "kind": "figure", "index": 0,
                                    "path": "results/other.png", "x_mode": "d", "y_mode": "intensity"})
                    self.assertTrue(Path(saved["path"]).is_file())
                finally:
                    server.shutdown()
                    thread.join()
                    server.session.results.clear()


if __name__ == "__main__":
    unittest.main()
