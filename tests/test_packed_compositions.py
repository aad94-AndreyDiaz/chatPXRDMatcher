"""Exercise the exact schema emitted by the standalone composition cache builder."""
from pathlib import Path
import tempfile
import unittest
import os
from unittest.mock import patch

import numpy as np

from pxrd_backend.chemistry.composition import PackedCompositions
from pxrd_backend.chemistry.elements import normalize_formula_to_hill
from pxrd_backend.config.settings import MatchConfig
from pxrd_backend.data.cache import extract_cache_members_streaming, mmap_cache_is_valid
from test_monorepo import create_fixture


def cache_arrays():
    # Unknown, full Fe4O6, Fe2O3, carbon monoxide, cobalt oxide, glucose.
    formulas = [b"", b"Fe4O6", b"Fe2O3", b"CO", b"CoO", b"C6H12O6"]
    return dict(
        composition_ids=np.array([0, 1, 2, 3, 4, 5, 1], dtype=np.uint32),
        composition_offsets=np.array([0, *np.cumsum([len(x) for x in formulas])], dtype=np.uint32),
        composition_utf8=np.frombuffer(b"".join(formulas), dtype=np.uint8),
        composition_schema_version=np.array([1], dtype=np.uint8),
    )


class CompositionTests(unittest.TestCase):
    def test_full_formula_exact_vs_reduced_search_and_element_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for key, value in cache_arrays().items():
                np.save(path / (key + ".npy"), value, allow_pickle=False)
            c = PackedCompositions.open(path, 7)
            self.assertEqual(c.for_structure(0), "N/A")
            self.assertEqual(c.for_structure(1), "Fe4O6")
            self.assertEqual(c.for_structure(6), "Fe4O6")
            self.assertEqual(c.coverage(), 6)
            np.testing.assert_array_equal(c.find_exact("O6Fe4"), [1, 6])
            np.testing.assert_array_equal(c.find_exact("Fe2O3"), [2])
            np.testing.assert_array_equal(c.find_reduced("Fe2O3"), [1, 2, 6])
            np.testing.assert_array_equal(c.filter_excluded({"C"}), [0, 1, 2, 4, 6])
            np.testing.assert_array_equal(c.filter_excluded({"Co"}), [0, 1, 2, 3, 5, 6])
            np.testing.assert_array_equal(c.filter_elements({"Fe", "O"}, {"C"}), [1, 2, 6])
            np.testing.assert_array_equal(c.filter_elements({"O"}, {"Fe", "C"}), [4])
            np.testing.assert_array_equal(c.filter_elements({"H"}, set()), [5])
            np.testing.assert_array_equal(c.filter_elements(set(), {"C"}), c.filter_excluded({"C"}))
            np.testing.assert_array_equal(c.filter_elements({"Na"}, set()), [])
            with self.assertRaises(ValueError):
                c.filter_elements({"Fe"}, {"Fe"})
            np.testing.assert_array_equal(c.find_exact("CO"), [3])
            self.assertEqual(normalize_formula_to_hill("CO"), "CO")
            self.assertEqual(normalize_formula_to_hill("N/A"), "")
            del c

    def test_reject_invalid_metadata(self):
        for key, value in [
            ("composition_ids", np.array([99] * 7, dtype=np.uint32)),
            ("composition_ids", np.array([1], dtype=np.uint8)),
            ("composition_offsets", np.array([0, 0, 12, 10, 25], dtype=np.uint32)),
            ("composition_schema_version", np.array([2], dtype=np.uint8)),
        ]:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as tmp:
                arrays = cache_arrays()
                arrays[key] = value
                for name, array in arrays.items():
                    np.save(Path(tmp) / (name + ".npy"), array, allow_pickle=False)
                with self.assertRaises(ValueError):
                    PackedCompositions.open(Path(tmp), 7)

    def test_reject_legacy_cache_even_when_old_mmap_exists(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
            root = Path(tmp)
            create_fixture(root)
            cfg = MatchConfig()
            extract_cache_members_streaming(cfg, lambda _: None)
            self.assertTrue(mmap_cache_is_valid(cfg.resolved_mmap_dir(), cfg.wavelength, cfg.cache_file))
            with np.load(cfg.cache_file, allow_pickle=False) as archive:
                original = {k: archive[k] for k in archive.files if not k.startswith("composition_")}
            np.savez(cfg.cache_file, **original)
            with self.assertRaisesRegex(ValueError, "lacks embedded composition"):
                extract_cache_members_streaming(cfg, lambda _: None)
            self.assertTrue(mmap_cache_is_valid(cfg.resolved_mmap_dir(), cfg.wavelength))

    def test_modified_cache_replaces_stale_mmap(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PXRD_PROJECT_ROOT": tmp}):
            create_fixture(Path(tmp))
            cfg = MatchConfig()
            extract_cache_members_streaming(cfg, lambda _: None)
            logs = []
            extract_cache_members_streaming(cfg, logs.append)
            self.assertTrue(any("Using existing memory-mapped cache" in text for text in logs))
            with np.load(cfg.cache_file, allow_pickle=False) as archive:
                arrays = {k: archive[k] for k in archive.files}
            arrays["composition_ids"] = np.array([2, 1, 3], dtype=np.uint8)
            np.savez(cfg.cache_file, **arrays)
            extract_cache_members_streaming(cfg, lambda _: None)
            c = PackedCompositions.open(cfg.resolved_mmap_dir(), 3)
            self.assertEqual(c.for_structure(0), "Cu2O2")
            del c


if __name__ == "__main__":
    unittest.main()
