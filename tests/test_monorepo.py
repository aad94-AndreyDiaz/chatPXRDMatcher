"""Smoke/regression coverage for the reorganized desktop application."""
from __future__ import annotations

import csv
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from multiprocessing import active_children, get_context
from pathlib import Path
from unittest.mock import patch

import numpy as np

from pxrd_backend.chemistry.composition import get_id
from pxrd_backend.config.paths import project_root, resolve_project_path
from pxrd_backend.config.settings import MatchConfig, perturbation_shifts, validate_config
from pxrd_backend.data.cache import extract_cache_members_streaming, get_pattern_for_structure, mmap_cache_is_valid
from pxrd_backend.data.experimental import theta_to_d
from pxrd_backend.matching.pipeline import MatchingCancelled, run_matching_pipeline
from pxrd_backend.reporting.matchlist import write_matchlist_csv

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def changed_directory(path):
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def create_fixture(root):
    """Three synthetic structures; first and third match the experiment."""
    data = root / "data"
    data.mkdir()
    wl = 1.5418
    theta = np.array([20.0, 35.0, 50.0])
    ds = theta_to_d(theta, wl)[::-1]
    intensities = np.array([1.0, 0.8, 0.6], np.float32)[::-1]
    np.savez_compressed(
        data / "CompositionCukaCache.npz",
        flat_d=np.concatenate([ds, ds * 1.025, ds]),
        flat_i=np.tile(intensities, 3),
        offsets=np.array([0, 3, 6, 9], dtype=np.int64),
        names=np.array(["OQMD_structure_1", "OQMD_structure_2", "OQMD_structure_3"]),
        wavelength=np.array([wl], dtype=np.float64),
        composition_ids=np.array([1, 2, 3], dtype=np.uint8),
        composition_offsets=np.array([0, 0, 3, 8, 9], dtype=np.uint32),
        composition_utf8=np.frombuffer(b"CuOCu2O2C", dtype=np.uint8),
        composition_schema_version=np.array([1], dtype=np.uint8),
    )
    (data / "experiment.xy").write_text("20 100\n35 64\n50 36\n", encoding="utf-8")


class ArchitectureTests(unittest.TestCase):
    def test_headless_backend_imports(self):
        checked = subprocess.run(
            [sys.executable, "-c",
             "import sys; import pxrd_backend.matching.pipeline; "
             "assert 'tkinter' not in sys.modules and 'matplotlib' not in sys.modules"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_checkout_and_override_paths(self):
        with tempfile.TemporaryDirectory() as tmp, changed_directory(tmp):
            with patch.dict(os.environ, {"PXRD_PROJECT_ROOT": ""}):
                self.assertEqual(project_root(), ROOT)
                self.assertEqual(MatchConfig().cache_file, ROOT / "data/CompositionCukaCache.npz")
            with patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
                cfg = MatchConfig(mmap_dir=Path("cache/custom"))
                self.assertEqual(cfg.cache_file, Path(tmp).resolve() / "data/CompositionCukaCache.npz")
                self.assertEqual(cfg.resolved_mmap_dir(), Path(tmp).resolve() / "cache/custom")
                self.assertEqual(resolve_project_path(Path(tmp).resolve() / "absolute"), Path(tmp).resolve() / "absolute")
            with patch.dict(os.environ, {"PXRD_PROJECT_ROOT": ""}), \
                 patch.object(sys, "frozen", True, create=True), \
                 patch.object(sys, "executable", str(Path(tmp).resolve() / "PXRD_Cache_Matcher.exe")):
                self.assertEqual(project_root(), Path(tmp).resolve())

    def test_config_and_paths(self):
        cfg = MatchConfig(perturbation_enabled=True, perturbation_range=0.2, perturbation_count=3)
        np.testing.assert_allclose(perturbation_shifts(cfg), [-0.2, 0, 0.2])
        self.assertEqual(get_id("sample.vasp"), "sample")
        cfg.nproc = 0
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_single_signed_perturbation(self):
        cfg = MatchConfig(perturbation_enabled=True, perturbation_mode="single",
                          perturbation_range=0.3, perturbation_count=7)
        for shift in (-0.03, 0.0, 0.03):
            with self.subTest(shift=shift):
                cfg.perturbation_shift = shift
                validate_config(cfg)
                np.testing.assert_array_equal(perturbation_shifts(cfg), [shift])
        cfg.perturbation_enabled = False
        np.testing.assert_array_equal(perturbation_shifts(cfg), [0.0])
        cfg.perturbation_enabled = True
        cfg.perturbation_mode = "range"
        np.testing.assert_allclose(perturbation_shifts(cfg), np.linspace(-0.3, 0.3, 7))
        cfg.perturbation_count = 1
        np.testing.assert_array_equal(perturbation_shifts(cfg), [0.0])

    def test_perturbation_validation(self):
        for mode, shift, span in (("invalid", 0.0, 0.3), ("single", float("nan"), 0.3),
                                  ("single", float("inf"), 0.3), ("range", 0.0, -0.1),
                                  ("range", 0.0, float("inf"))):
            with self.subTest(mode=mode, shift=shift, span=span):
                with self.assertRaises(ValueError):
                    validate_config(MatchConfig(perturbation_mode=mode, perturbation_shift=shift,
                                                perturbation_range=span))


class PipelineTests(unittest.TestCase):
    def test_cancellation_during_extraction_preserves_previous_cache(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
            root = Path(tmp).resolve()
            create_fixture(root)
            cfg = MatchConfig(nproc=1)
            extract_cache_members_streaming(cfg, lambda _: None)
            mmap_dir = cfg.resolved_mmap_dir()
            before = {p.name: p.read_bytes() for p in mmap_dir.iterdir()}
            cfg.rebuild_mmap_cache = True
            cfg.extraction_buffer_size = 8
            checks = 0

            def check():
                nonlocal checks
                checks += 1
                if checks == 5:
                    raise MatchingCancelled()

            with self.assertRaises(MatchingCancelled):
                extract_cache_members_streaming(cfg, lambda _: None, check)
            self.assertEqual({p.name: p.read_bytes() for p in mmap_dir.iterdir()}, before)
            self.assertTrue(mmap_cache_is_valid(mmap_dir, cfg.wavelength))
            self.assertEqual(list(mmap_dir.parent.glob(mmap_dir.name + ".building_*")), [])

    def test_cancellation_releases_spawned_matching_workers(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
            create_fixture(Path(tmp).resolve())
            cfg = MatchConfig(nproc=1, ranges_per_process=2, excluded_elements="C")
            baseline = {child.pid for child in active_children()}
            observed = []

            def check():
                workers = [child.pid for child in active_children() if child.pid not in baseline]
                if workers:
                    observed.extend(workers)
                    raise MatchingCancelled()

            with patch("pxrd_backend.matching.pipeline.get_context", return_value=get_context("spawn")):
                with self.assertRaises(MatchingCancelled):
                    run_matching_pipeline(cfg, Path("data/experiment.xy"), lambda _: None,
                                          lambda *_: None, cancel_check=check)
            self.assertTrue(observed, "Expected cancellation while pool workers were active")
            self.assertEqual({child.pid for child in active_children()} - baseline, set())
            self.assertTrue(mmap_cache_is_valid(cfg.resolved_mmap_dir(), cfg.wavelength))

    def test_matching_exports_and_spawn(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
            root = Path(tmp).resolve()
            create_fixture(root)
            cfg = MatchConfig(
                nproc=1, ranges_per_process=2, top_n=3,
                excluded_elements="C", target_composition_known=True,
                target_composition="C", compositional_guess_enabled=True,
                compositional_guess_composition="Cu2O2",
            )
            progress = []
            stages = []
            # Exercise the portable spawn path on Linux as well as Windows.
            with patch("pxrd_backend.matching.pipeline.get_context", return_value=get_context("spawn")):
                result = run_matching_pipeline(cfg, Path("data/experiment.xy"), lambda _: None,
                                               lambda done, total: progress.append((done, total)),
                                               stage_cb=stages.append)
            self.assertEqual(result.number_of_structures, 3)
            self.assertEqual(result.number_of_structures_scored, 2)
            self.assertEqual(result.top_rows[0][2], "OQMD_structure_1")
            self.assertEqual(result.top_rows[0][4], "CuO")
            self.assertEqual({row[2] for row in result.compositional_guess_bucket}, {"CuO", "Cu2O2"})
            self.assertEqual(result.target_report[0]["full_name"], "OQMD_structure_3")
            self.assertEqual({row[1] for row in result.compositional_guess_bucket},
                             {"OQMD_structure_1", "OQMD_structure_2"})
            self.assertEqual(progress[-1][0], progress[-1][1])
            self.assertTrue(any(s["name"] == "Opening embedded compositions" for s in stages))
            self.assertTrue(any(s["name"] == "Preparing PXRD cache" and s["unit"] == "bytes"
                                for s in stages))
            self.assertTrue(any(s["name"] == "Filtering excluded elements" and s["completed"] == 3
                                for s in stages))
            self.assertTrue(any(s["name"] == "Scoring structures" and
                                s["completed"] == s["total"] == 2 for s in stages))
            self.assertTrue(mmap_cache_is_valid(cfg.resolved_mmap_dir(), cfg.wavelength))
            x, _, y = get_pattern_for_structure(0, result.offsets, result.flat_d,
                                                 result.flat_i, result.wavelength)
            np.testing.assert_allclose(x, [20, 35, 50], rtol=1e-6)
            np.testing.assert_allclose(y, [100, 80, 60], rtol=1e-6)
            report = root / "results" / "matches.csv"
            write_matchlist_csv(result.experimental_file, result, report)
            with report.open(newline="", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            self.assertIn(["# Structures scored (post-exclusion)", "2"], rows)
            self.assertIn(["# Target composition report"], rows)
            self.assertTrue(any("Cu2O2" in row for row in rows))
            self.assertIn(["# Experimental file", str(root / "data/experiment.xy")], rows)
            # Release read-only memmaps before deleting the fixture on Windows.
            del result


if __name__ == "__main__":
    unittest.main()
