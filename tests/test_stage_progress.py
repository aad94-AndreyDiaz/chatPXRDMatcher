"""Ensure large input stages report work and counters do not change scoring."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from pxrd_backend.chemistry.composition import PackedCompositions
from pxrd_backend.config.settings import MatchConfig
from pxrd_backend.matching.scoring import score_range_keep_top_n_subclass


class StageTests(unittest.TestCase):
    def test_packed_filter_reports_structure_progress(self):
        n = 600_000
        ids = np.arange(n, dtype=np.uint32) % 3
        composition = PackedCompositions(ids, np.array([0, 0, 2, 5], dtype=np.uint32),
                                         np.frombuffer(b"COCuO", dtype=np.uint8))
        updates = []
        included = composition.filter_excluded({"C"}, progress=lambda *args: updates.append(args))
        self.assertTrue(any(0 < done < total for done, total, unit, _ in updates if unit == "structures"))
        self.assertEqual(updates[-1][:3], (n, n, "structures"))
        self.assertEqual(len(included), 400_000)
        self.assertFalse(np.any(ids[included] == 1))

    def test_kernel_progress_does_not_change_rank_or_scores(self):
        cfg = MatchConfig()
        n = 3073
        indices = np.arange(n, dtype=np.int64)
        offsets = np.arange(n + 1, dtype=np.int64)
        exp = np.array([1.0], dtype=np.float32)
        tol = np.array([0.01], dtype=np.float32)
        flat = np.ones(n, dtype=np.float32)
        targets = np.array([[0.0]], dtype=np.float64)
        edges = np.linspace(0.5, 1.5, cfg.subclass_count + 1)
        args = (exp, exp, tol, tol, flat, flat, offsets, indices, 0, n,
                cfg.intensity_match_threshold, cfg.intensity_quality_near,
                cfg.intensity_quality_floor, cfg.intensity_quality_decay,
                cfg.missing_peak_penalty, 3, targets, edges, cfg.guard_params())
        reference = score_range_keep_top_n_subclass(*args)
        counts = np.zeros(2, dtype=np.int64)
        measured = score_range_keep_top_n_subclass(*args, counts, 1)
        np.testing.assert_array_equal(counts, [0, n])
        for a, b in zip(reference, measured):
            np.testing.assert_array_equal(a, b)


if __name__ == "__main__":
    unittest.main()
