"""Desktop preset and search flow tests without creating a display window."""
from __future__ import annotations

import json
import os
import queue
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pxrd_backend.data.discovery import ReferenceResult
from pxrd_frontend.config.runtime_defaults import load_runtime_defaults
from pxrd_frontend.services.reference_search import ReferenceSearchMixin


class RuntimeDefaultsTests(unittest.TestCase):
    def test_overrides_do_not_modify_source_defaults(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
            path = Path(tmp).resolve() / "runtime_defaults.json"
            path.write_text(json.dumps({
                "nproc": 3,
                "wavelength": 0.1665,
                "cache_file": "data/renamed.npz",
                "composition_file": None,
                "mmap_dir": "cache",
                "output_figure": "result.png",
                "y_axis_mode": "intensity",
            }))
            result = load_runtime_defaults()
            self.assertEqual(result.match.nproc, 3)
            self.assertEqual(result.match.wavelength, 0.1665)
            self.assertEqual(result.match.cache_file, Path(tmp).resolve() / "data/renamed.npz")
            self.assertIsNone(result.match.composition_file)
            self.assertEqual(result.match.mmap_dir, Path(tmp).resolve() / "cache")
            self.assertEqual(result.desktop["output_figure"], "result.png")
            self.assertEqual(result.desktop["y_axis_mode"], "intensity")
            self.assertEqual(result.warnings, ())
            path.unlink()
            self.assertEqual(load_runtime_defaults().match.wavelength, 1.5418)

    def test_invalid_override_uses_defaults_and_reports_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "runtime_defaults.json"
            path.write_text('{"nproc": -5}')
            result = load_runtime_defaults(path)
            self.assertGreater(result.match.nproc, 0)
            self.assertTrue(result.warnings)
            self.assertIn("Using built-in runtime defaults", result.warnings[0])


class Variable:
    def __init__(self, value=""):
        self.value = value
    def get(self):
        return self.value
    def set(self, value):
        self.value = value


class Button:
    def __init__(self):
        self.disabled = False
    def state(self, flags):
        self.disabled = "disabled" in flags


class FakeApp(ReferenceSearchMixin):
    def __init__(self):
        self.cfg = SimpleNamespace(cache_file=Path("cache.npz"), composition_file=Path("list.csv"))
        self.runtime_defaults = SimpleNamespace(desktop={"downloads_search_days": 30})
        self.msg_queue = queue.Queue()
        self.log = []
        self.vars = {"cache_file": Variable("missing/cache.npz"), "composition_file": Variable("missing/list.csv")}
        self._prepare_reference_search()
        for key in self.vars:
            self._reference_statuses[key] = Variable()
            self._reference_buttons[key] = Button()
    def _append_log(self, text):
        self.log.append(text)


class SearchFlowTests(unittest.TestCase):
    def test_startup_updates_both_fields_on_queue_completion(self):
        app = FakeApp()
        found = Path("fake-cache.npz").resolve()
        with patch("pxrd_frontend.services.reference_search.find_reference_files",
                   return_value={"cache_file": ReferenceResult(found, "Downloads"),
                                 "composition_file": ReferenceResult(None, "not found")}):
            app._start_initial_reference_searches()
            msg = app.msg_queue.get(timeout=3)
        self.assertEqual(msg[0], "reference_search_done")
        # Background worker must not have changed any widgets.
        self.assertEqual(app.vars["cache_file"].get(), "missing/cache.npz")
        self.assertTrue(app._reference_buttons["cache_file"].disabled)
        app._finish_reference_search(*msg[1:])
        self.assertEqual(app.vars["cache_file"].get(), str(found))
        self.assertEqual(app._reference_statuses["cache_file"].get(), "Found: Downloads")
        self.assertEqual(app._reference_statuses["composition_file"].get(), "Could not find data folder")
        self.assertFalse(app._reference_buttons["cache_file"].disabled)

    def test_manual_edit_while_searching_is_not_overwritten(self):
        app = FakeApp()
        with patch("pxrd_frontend.services.reference_search.find_reference_files",
                   return_value={"cache_file": ReferenceResult(Path("found.npz"), "Downloads")}):
            app._start_reference_search(("cache_file",))
            msg = app.msg_queue.get(timeout=3)
        app.vars["cache_file"].set("manually-selected.npz")
        app._finish_reference_search(*msg[1:])
        self.assertEqual(app.vars["cache_file"].get(), "manually-selected.npz")
        self.assertFalse(app._reference_buttons["cache_file"].disabled)


if __name__ == "__main__":
    unittest.main()
