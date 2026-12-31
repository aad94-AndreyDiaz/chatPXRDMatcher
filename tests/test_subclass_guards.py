"""Synthetic diffraction regressions for skew, density and peak ownership."""
import unittest

import numpy as np

from pxrd_backend.config.settings import MatchConfig
from pxrd_backend.matching.scoring import (
    capped_subclass_weights, intensity_match_quality,
    score_subclass, score_range_keep_top_n_subclass,
)


def arrays(peaks):
    pairs = np.asarray(peaks, dtype=np.float64).reshape(-1, 2)
    return tuple(np.ascontiguousarray(pairs[:, i]) for i in range(2))


def score(exp, sim, edges, *, tol=0.04, cfg=None):
    cfg = cfg or MatchConfig()
    ed, ei = arrays(sorted(exp, key=lambda p: -p[1]))
    sd, si = arrays(sorted(sim))
    windows = np.full(ed.size, tol)
    return score_subclass(
        ed, ei, windows, windows, sd, si, 0, sd.size,
        cfg.intensity_match_threshold, cfg.intensity_quality_near,
        cfg.intensity_quality_floor, cfg.intensity_quality_decay,
        cfg.missing_peak_penalty, cfg.guard_params(), np.asarray(edges, dtype=np.float64),
    )


def skew_case(mirror=False):
    # An occupied dominant stratum, plus four sparsely occupied strata
    # containing real, much weaker peaks. The impostor contains all
    # measured peaks but many extra peaks visible at the same sensitivity.
    exp = [(d, 0.8 + 0.2 * (i % 2)) for i, d in enumerate(np.linspace(4.1, 4.9, 15))]
    exp += [(0.5, 0.04), (1.5, 0.05), (2.5, 0.08), (3.5, 0.09)]
    correct = [(d + 0.004, i) for d, i in exp]
    clutter = exp + [(d, 0.06) for d in np.linspace(0.5, 4.9, 200)]
    if mirror:
        exp, correct, clutter = (
            [(5.0 - d, i) for d, i in p] for p in (exp, correct, clutter)
        )
    return exp, correct, clutter


class SubclassGuardTests(unittest.TestCase):
    def test_strict_cap_with_uneven_and_sparse_subclasses(self):
        for counts, cap, expected_sum in (
            ([90, 3, 2, 1, 1], 0.35, 1.0),
            ([40, 0, 2, 0, 0], 0.35, 0.70),
            ([40, 0, 0, 0, 0], 0.35, 0.35),
            ([1, 1, 1, 1, 1], 0.1, 0.5),
            ([0, 0, 0, 0, 0], 0.35, 0),
            ([40, 0, 1, 0, 0], 1.0, 1.0),
        ):
            w = capped_subclass_weights(np.asarray(counts), cap)
            self.assertTrue(np.all(w <= cap))
            self.assertTrue(np.all(w >= 0))
            self.assertTrue(np.all(w[np.asarray(counts) == 0] == 0))
            self.assertAlmostEqual(w.sum(), expected_sum)
        np.testing.assert_allclose(
            capped_subclass_weights(np.array([90, 3, 2, 1, 1]), 0.35),
            [0.35, 0.65 * 3/7, 0.65 * 2/7, 0.65/7, 0.65/7],
        )

    def test_perfect_pattern_preserves_original_peak_quality(self):
        exp = [(0.5, 1.0), (1.5, 0.07), (2.5, 0.05), (3.5, 0.4), (4.5, 0.2)]
        self.assertAlmostEqual(score(exp, exp, np.arange(6)), 1.0)
        self.assertAlmostEqual(score(exp[:2], exp[:2], np.arange(6)), 0.7)
        self.assertAlmostEqual(score(exp[:1], exp[:1], np.arange(6)), 0.35)

    def test_quality_curve_and_missing_penalty_unchanged(self):
        cfg = MatchConfig(extra_peak_penalty=0.0, subclass_max_share=1.0)
        exp = [(1.0, 1.0)]
        quality = intensity_match_quality(1.0, 0.9, 0.25, 0.6, 0.05, 3.0)
        self.assertAlmostEqual(score(exp, [(1.01, 0.9)], [0, 2], cfg=cfg), 0.75 * quality)
        self.assertAlmostEqual(score(exp, [(1.1, 1.0)], [0, 2], cfg=cfg), -1.0)
        self.assertAlmostEqual(score(exp, [], [0, 2], cfg=cfg), -1.0)
        # Use binary-exact distances so the edge has precisely zero quality.
        self.assertAlmostEqual(score(exp, [(1.125, 1.0)], [0, 2], tol=0.125, cfg=cfg), -1.0)

    def test_skewed_clutter_loses_to_slightly_shifted_correct_pattern(self):
        for mirror in (False, True):
            with self.subTest(mirror=mirror):
                exp, correct, clutter = skew_case(mirror)
                edges = np.linspace(min(d for d, _ in exp) - 1e-6,
                                    max(d for d, _ in exp) + 1e-6, 6)
                s_correct = score(exp, correct, edges)
                s_clutter = score(exp, clutter, edges)
                self.assertGreater(s_correct, s_clutter)
                # A dense dominant cluster alone cannot replace real weak peaks.
                dominant = [(d, i) for d, i in exp if i > 0.5]
                self.assertGreater(s_correct, score(exp, dominant, edges))
                self.assertGreater(s_correct, 0.75)

    def test_gap_and_count_penalties_and_outside_span(self):
        exp = [(0.5, 1.0), (4.5, 0.02)]
        edges = [0.5, 1.3, 2.1, 2.9, 3.7, 4.5]
        perfect = score(exp, exp, edges)
        # An empty stratum inside the observed span isn't a loophole.
        self.assertLess(score(exp, exp + [(2.5, 0.03)], edges), perfect)
        # Clutter below the old 0.1 threshold is eligible because the
        # experiment resolves a 0.02 peak, even in another subclass.
        few = exp + [(0.8, 0.03)]
        dense = exp + [(d, 0.03) for d in np.linspace(0.6, 1.1, 20)]
        self.assertLess(score(exp, dense, edges), score(exp, few, edges))
        self.assertAlmostEqual(score(exp, few, edges), perfect - 0.35 * 0.5 * 0.5)
        self.assertAlmostEqual(score(exp, exp + [(0.1, 0.9), (5.0, 1.0)], edges), perfect)

    def test_cross_stratum_match_and_window_edge_no_extra_penalty(self):
        cfg = MatchConfig(subclass_max_share=1.0)
        exp = [(1.0, 1.0)]
        # Both candidates are 0.01 from the peak, but in different
        # strata. Both must count toward the same experimental owner.
        self.assertAlmostEqual(
            score(exp, [(0.99, 1.0)], [0.9, 1.0, 1.1], cfg=cfg),
            score(exp, [(1.01, 1.0)], [0.9, 1.0, 1.1], cfg=cfg),
        )
        self.assertAlmostEqual(
            score(exp, [(1.01, 1.0)], [0.9, 1.0], cfg=cfg),
            score(exp, [(0.99, 1.0)], [0.9, 1.0], cfg=cfg),
        )

    def test_single_sim_peak_cannot_claim_two_by_default(self):
        exp = [(1.0, 1.0), (1.01, 0.9)]
        sim = [(1.0, 1.0)]
        unique = MatchConfig(subclass_max_share=1, extra_peak_penalty=0)
        legacy = MatchConfig(subclass_max_share=1, extra_peak_penalty=0, shared_peak_credit=0.5)
        self.assertEqual(unique.shared_peak_credit, 0.0)
        self.assertAlmostEqual(score(exp, sim, [0, 2], cfg=unique), 0.0)
        self.assertGreater(score(exp, sim, [0, 2], cfg=legacy), 0.5)
        self.assertAlmostEqual(score(exp, exp, [0, 2], cfg=unique), 1.0)

    def test_target_and_bulk_paths_rank_identically(self):
        exp, correct, clutter = skew_case()
        edges = np.linspace(min(d for d, _ in exp) - 1e-6, max(d for d, _ in exp) + 1e-6, 6)
        ed, ei = arrays(sorted(exp, key=lambda p: -p[1]))
        tol = np.full(ed.size, 0.04)
        candidates = [clutter, correct, []]
        d = np.concatenate([arrays(sorted(c))[0] for c in candidates])
        i = np.concatenate([arrays(sorted(c))[1] for c in candidates])
        offsets = np.cumsum([0] + [len(c) for c in candidates], dtype=np.int64)
        target = score(exp, correct, edges)
        cfg = MatchConfig()
        scores, indices, count, beats = score_range_keep_top_n_subclass(
            ed, ei, tol, tol, d, i, offsets, np.arange(3, dtype=np.int64), 0, 3,
            cfg.intensity_match_threshold, cfg.intensity_quality_near,
            cfg.intensity_quality_floor, cfg.intensity_quality_decay, cfg.missing_peak_penalty,
            3, np.array([[target]]), edges, cfg.guard_params(),
        )
        self.assertEqual(count, 3)
        self.assertEqual(indices[0], 1)
        self.assertAlmostEqual(scores[0], target, places=6)
        self.assertEqual(beats[0], 0)


if __name__ == "__main__":
    unittest.main()
