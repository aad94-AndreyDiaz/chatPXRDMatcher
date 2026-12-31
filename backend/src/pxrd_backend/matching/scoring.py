"""
pxrd_backend/matching/scoring.py
============================================================
NUMBA PRIMITIVES (subclass matching) + WORKER GLOBALS / POOL
FUNCTIONS (populated once per worker process by initialize_worker;
all scoring settings are passed in explicitly rather than read from
module constants, so this is safe to reconfigure between GUI runs)

SUBCLASS GUARDS
The d-spacing strata, position/intensity quality curves, per-peak
missing penalty and weighted mean of subclass scores are retained.

  1. Strict subclass influence cap: distribute experimental-count weights
     across occupied strata up to the configured cap. If too few strata
     are occupied, leave the unused score budget unallocated.
  2. Peak ownership: by default, a simulated peak can explain only one
     experimental peak. Explicit nonzero shared_peak_credit still permits
     discounted reuse. Zero-quality window-boundary hits are not matches.
  3. Density protection: use the worse of intensity-weighted unexplained
     fraction and unmatched peak-count fraction, with the existing penalty
     coefficient. The counting threshold is lowered when the experimental
     data resolves weak peaks. Unmatched peaks in empty strata are charged
     to the nearest occupied stratum; matched peaks use their owner's stratum.

Experimental arrays passed to score_subclass should be sorted by
DESCENDING intensity so strong experimental peaks claim simulated peaks
first (the pipeline does this for the scoring copies).
Experiment-only subclass information is prepared once per worker range.

NOTE on `indices`: the worker kernel scores structures named by an
explicit `indices` array rather than always assuming
"structure_index == position". This is what lets the element-
exclusion filter drop structures before any scoring happens --
`indices` is just the full 0..N-1 range when no filter is active.
============================================================
"""

from __future__ import annotations

import heapq
import os
import sys
import time
from pathlib import Path

import numpy as np
from numba import njit, set_num_threads

from pxrd_backend.data.cache import mmap_paths
from pxrd_backend.config.settings import MatchConfig


@njit(inline="always", cache=not getattr(sys, "frozen", False))
def lower_bound_peak(values: np.ndarray, start: int, end: int, target: float) -> int:
    left, right = start, end
    while left < right:
        middle = (left + right) // 2
        if values[middle] < target:
            left = middle + 1
        else:
            right = middle
    return left


@njit(inline="always", cache=not getattr(sys, "frozen", False))
def intensity_match_quality(exp_intensity, sim_intensity, thr, near, floor, decay) -> float:
    if exp_intensity <= 0.0:
        return 0.0
    relative_difference = abs(sim_intensity - exp_intensity) / exp_intensity
    if relative_difference <= thr:
        return 1.0 - (relative_difference / thr) * (1.0 - near)
    excess = relative_difference - thr
    quality = near * np.exp(-decay * excess)
    if quality < floor:
        quality = floor
    return quality


@njit(cache=not getattr(sys, "frozen", False))
def capped_subclass_weights(counts, max_share):
    """Water-fill count-proportional weights up to a strict maximum.

    The sum is min(1, occupied_strata * max_share). Never renormalize
    an underfilled budget: that would silently violate the limit.
    """
    n = counts.size
    weights = np.zeros(n, dtype=np.float64)
    capped = np.zeros(n, dtype=np.bool_)
    n_active = 0
    for k in range(n):
        if counts[k] > 0:
            n_active += 1
    if n_active == 0:
        return weights
    if n_active * max_share <= 1.0:
        for k in range(n):
            if counts[k] > 0:
                weights[k] = max_share
        return weights

    remaining = 1.0
    for _ in range(n):
        free_total = 0.0
        for k in range(n):
            if counts[k] > 0 and not capped[k]:
                free_total += counts[k]
        if free_total <= 0.0:
            break
        # Test all free strata against the SAME remaining budget.
        newly_capped = 0
        for k in range(n):
            if counts[k] > 0 and not capped[k]:
                if remaining * counts[k] / free_total > max_share:
                    weights[k] = max_share
                    capped[k] = True
                    newly_capped += 1
        if newly_capped == 0:
            for k in range(n):
                if counts[k] > 0 and not capped[k]:
                    weights[k] = min(max_share, remaining * counts[k] / free_total)
            break
        remaining = max(0.0, remaining - newly_capped * max_share)
    return weights


@njit(inline="always", cache=not getattr(sys, "frozen", False))
def subclass_index(d, edges):
    # Retain the original inclusive lower-stratum convention at boundaries.
    for k in range(edges.size - 1):
        if d <= edges[k + 1]:
            return k
    return edges.size - 2


@njit(cache=not getattr(sys, "frozen", False))
def prepare_subclasses(exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
                       guard, subclass_edges):
    """Candidate-independent geometry, weights and density thresholds."""
    n_subclasses = subclass_edges.size - 1
    exp_groups = np.zeros(exp_d.size, dtype=np.int64)
    counts = np.zeros(n_subclasses, dtype=np.int64)
    min_i = guard[2]
    owner = np.full(n_subclasses, -1, dtype=np.int64)
    scan_lo = subclass_edges[0]
    scan_hi = subclass_edges[-1]
    for ei in range(exp_d.size):
        if exp_intensity[ei] <= 0.0:
            continue
        k = subclass_index(exp_d[ei], subclass_edges)
        exp_groups[ei] = k
        counts[k] += 1
        min_i = min(min_i, exp_intensity[ei])
        # Matched peaks just outside the measured peak span must also
        # be included in the density denominator.
        scan_lo = min(scan_lo, exp_d[ei] - exp_tol_minus[ei])
        scan_hi = max(scan_hi, exp_d[ei] + exp_tol_plus[ei])
    for k in range(n_subclasses):
        if counts[k] > 0:
            owner[k] = k
            continue
        nearest_distance = n_subclasses + 1
        for j in range(n_subclasses):
            if counts[j] > 0 and abs(j - k) < nearest_distance:
                owner[k] = j
                nearest_distance = abs(j - k)
    weights = capped_subclass_weights(counts, guard[0])
    return exp_groups, counts, weights, min_i, owner, scan_lo, scan_hi


@njit(cache=not getattr(sys, "frozen", False))
def _score_prepared_subclass(
    exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
    flat_d, flat_intensity, peak_start, peak_end,
    thr, near, floor, decay, missing_penalty,
    guard, subclass_edges, prepared,
) -> float:
    exp_groups, counts, weights, min_i, owner, scan_lo, scan_hi = prepared
    n_sim = peak_end - peak_start
    n_subclasses = counts.size
    extra_penalty = guard[1]
    shared_credit = guard[3]
    if n_sim <= 0:
        # A structure with no peaks cannot outrank negative-scoring
        # but partially matched structures by returning a neutral zero.
        return -missing_penalty * np.sum(weights)
    if exp_d.size == 0:
        return 0.0

    subclass_points = np.zeros(n_subclasses, dtype=np.float64)
    credit = np.zeros(n_sim, dtype=np.float64)
    claimed_group = np.full(n_sim, -1, dtype=np.int64)

    for ei in range(exp_d.size):
        exp_i_val = exp_intensity[ei]
        if exp_i_val <= 0.0:
            continue
        target_d = exp_d[ei]
        sc = exp_groups[ei]
        tol_minus = exp_tol_minus[ei]
        tol_plus = exp_tol_plus[ei]
        window_lo = target_d - tol_minus
        window_hi = target_d + tol_plus
        window_start = lower_bound_peak(flat_d, peak_start, peak_end, window_lo)
        window_end = lower_bound_peak(flat_d, window_start, peak_end, window_hi)
        while window_end < peak_end and flat_d[window_end] <= window_hi:
            window_end += 1

        best_eff = 0.0
        best_raw = 0.0
        best_gi = -1
        for gi in range(window_start, window_end):
            sim_i_val = flat_intensity[gi]
            if sim_i_val <= 0.0:
                continue
            local = gi - peak_start
            if credit[local] > 0.0 and shared_credit == 0.0:
                continue
            difference = flat_d[gi] - target_d
            if difference < 0.0:
                local_tol, distance = tol_minus, -difference
            else:
                local_tol, distance = tol_plus, difference
            # Original position and intensity scoring functions.
            position_weight = max(0.0, 1.0 - distance / local_tol)
            quality = intensity_match_quality(exp_i_val, sim_i_val, thr, near, floor, decay)
            combined = position_weight * quality
            eff = combined * shared_credit if credit[local] > 0.0 else combined
            if eff > best_eff:
                best_eff = eff
                best_raw = combined
                best_gi = gi

        if best_gi >= 0:
            subclass_points[sc] += best_eff
            local = best_gi - peak_start
            if best_raw > credit[local]:
                credit[local] = best_raw
                claimed_group[local] = sc
        else:
            subclass_points[sc] -= missing_penalty

    # Keep the original intensity-weighted unexplained fraction, but
    # don't allow a large number of weaker unclaimed peaks to hide
    # behind a few strong matches. All nonzero claimed peaks count.
    if extra_penalty > 0.0:
        sim_total = np.zeros(n_subclasses, dtype=np.float64)
        sim_unexplained = np.zeros(n_subclasses, dtype=np.float64)
        sim_count = np.zeros(n_subclasses, dtype=np.int64)
        sim_unmatched = np.zeros(n_subclasses, dtype=np.int64)
        # Scan only the observed peak span plus the matching windows.
        # Unclaimed peaks outside the observed span are NOT penalized:
        # the actual instrument scan limits are not supplied.
        sgi = lower_bound_peak(flat_d, peak_start, peak_end, scan_lo)
        geometric_group = 0
        while sgi < peak_end and flat_d[sgi] <= scan_hi:
            si = flat_intensity[sgi]
            if si > 0.0:
                local = sgi - peak_start
                c = min(1.0, credit[local])
                d_val = flat_d[sgi]
                if c > 0.0:
                    sc = claimed_group[local]
                elif si >= min_i and subclass_edges[0] <= d_val <= subclass_edges[-1]:
                    # The simulated d array is sorted, so walk the
                    # subclass boundaries once rather than re-searching
                    # every boundary for every simulated peak.
                    while (geometric_group < n_subclasses - 1 and
                           d_val > subclass_edges[geometric_group + 1]):
                        geometric_group += 1
                    sc = owner[geometric_group]
                else:
                    sc = -1
                if sc >= 0:
                    sim_total[sc] += si
                    sim_unexplained[sc] += si * (1.0 - c)
                    sim_count[sc] += 1
                    if c == 0.0:
                        sim_unmatched[sc] += 1
            sgi += 1

        for k in range(n_subclasses):
            if counts[k] > 0 and sim_total[k] > 0.0:
                intensity_fraction = sim_unexplained[k] / sim_total[k]
                count_fraction = sim_unmatched[k] / sim_count[k]
                subclass_points[k] -= counts[k] * extra_penalty * max(intensity_fraction, count_fraction)

    total = 0.0
    for k in range(n_subclasses):
        if counts[k] > 0:
            total += weights[k] * subclass_points[k] / counts[k]
    return total


@njit(cache=not getattr(sys, "frozen", False))
def score_subclass(
    exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
    flat_d, flat_intensity, peak_start, peak_end,
    thr, near, floor, decay, missing_penalty,
    guard, subclass_edges,
) -> float:
    # The target-composition path and direct callers use the exact same
    # prepared kernel as the bulk worker path.
    prepared = prepare_subclasses(exp_d, exp_intensity, exp_tol_minus,
                                   exp_tol_plus, guard, subclass_edges)
    return _score_prepared_subclass(
        exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
        flat_d, flat_intensity, peak_start, peak_end,
        thr, near, floor, decay, missing_penalty, guard, subclass_edges, prepared,
    )


@njit(cache=not getattr(sys, "frozen", False))
def score_range_keep_top_n_subclass(
    exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
    flat_d, flat_intensity, offsets, indices, position_start, position_end,
    thr, near, floor, decay, missing_penalty,
    top_n, target_scores, subclass_edges, guard,
    progress=None, progress_slot=0,
):
    """
    Score every structure named by indices[position_start:position_end]
    (NOT the raw structure-index range [position_start, position_end)
    itself) and keep a local top-N. `indices` is the structure-index
    array a worker was initialized with -- it's the full 0..N-1 range
    when no element-exclusion filter is active, or a filtered subset
    of structure indices when one is.
    """
    local_scores = np.full(top_n, -np.inf, dtype=np.float32)
    local_indices = np.full(top_n, -1, dtype=np.int64)
    local_count = 0

    n_targets = target_scores.shape[1]
    target_beat_counts = np.zeros(n_targets, dtype=np.int64)

    prepared = prepare_subclasses(exp_d, exp_intensity, exp_tol_minus,
                                   exp_tol_plus, guard, subclass_edges)

    for position in range(position_start, position_end):
        # Report only every 1024 structures, without changing local top-N,
        # comparison order, or target ranking. Each range owns a separate slot.
        if progress is not None and (position - position_start) % 1024 == 0:
            progress[progress_slot] = position - position_start
        structure_index = indices[position]
        peak_start = int(offsets[structure_index])
        peak_end = int(offsets[structure_index + 1])

        score = _score_prepared_subclass(
            exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
            flat_d, flat_intensity, peak_start, peak_end,
            thr, near, floor, decay, missing_penalty, guard, subclass_edges, prepared,
        )

        for target_index in range(n_targets):
            if score > target_scores[0, target_index]:
                target_beat_counts[target_index] += 1

        if local_count < top_n:
            insert_at = local_count
            local_count += 1
        elif score > local_scores[top_n - 1]:
            insert_at = top_n - 1
        else:
            continue
        while insert_at > 0 and score > local_scores[insert_at - 1]:
            local_scores[insert_at] = local_scores[insert_at - 1]
            local_indices[insert_at] = local_indices[insert_at - 1]
            insert_at -= 1
        local_scores[insert_at] = score
        local_indices[insert_at] = structure_index

    if progress is not None:
        progress[progress_slot] = position_end - position_start
    return local_scores, local_indices, local_count, target_beat_counts


# ============================================================
# WORKER GLOBALS + POOL FUNCTIONS
# ============================================================

WORKER_FLAT_D = None
WORKER_FLAT_I = None
WORKER_OFFSETS = None
WORKER_INDICES = None
WORKER_EXP_D = None
WORKER_EXP_I = None
WORKER_EXP_TOL_MINUS = None
WORKER_EXP_TOL_PLUS = None
WORKER_TARGET_SCORES = None
WORKER_SUBCLASS_EDGES = None
WORKER_GUARD = None
WORKER_THR = None
WORKER_NEAR = None
WORKER_FLOOR = None
WORKER_DECAY = None
WORKER_MISSING_PENALTY = None
WORKER_TOP_N = None
WORKER_PROGRESS = None


def initialize_worker(mmap_dir_str, exp_d, exp_i, exp_tol_minus, exp_tol_plus,
                       target_scores, subclass_edges, indices,
                       thr, near, floor, decay, missing_penalty, top_n, guard, progress=None):
    global WORKER_FLAT_D, WORKER_FLAT_I, WORKER_OFFSETS, WORKER_INDICES
    global WORKER_EXP_D, WORKER_EXP_I, WORKER_EXP_TOL_MINUS, WORKER_EXP_TOL_PLUS
    global WORKER_TARGET_SCORES, WORKER_SUBCLASS_EDGES, WORKER_GUARD, WORKER_PROGRESS
    global WORKER_THR, WORKER_NEAR, WORKER_FLOOR, WORKER_DECAY, WORKER_MISSING_PENALTY, WORKER_TOP_N

    set_num_threads(1)
    paths = mmap_paths(Path(mmap_dir_str))
    WORKER_FLAT_D = np.load(paths["flat_d"], mmap_mode="r", allow_pickle=False)
    WORKER_FLAT_I = np.load(paths["flat_i"], mmap_mode="r", allow_pickle=False)
    WORKER_OFFSETS = np.load(paths["offsets"], mmap_mode="r", allow_pickle=False)

    WORKER_INDICES = (np.load(indices, mmap_mode="r", allow_pickle=False)
                      if isinstance(indices, str) else np.ascontiguousarray(indices, dtype=np.int64))

    WORKER_EXP_D = np.ascontiguousarray(exp_d, dtype=np.float32)
    WORKER_EXP_I = np.ascontiguousarray(exp_i, dtype=np.float32)
    WORKER_EXP_TOL_MINUS = np.ascontiguousarray(exp_tol_minus, dtype=np.float32)
    WORKER_EXP_TOL_PLUS = np.ascontiguousarray(exp_tol_plus, dtype=np.float32)
    WORKER_TARGET_SCORES = np.ascontiguousarray(target_scores, dtype=np.float64)
    WORKER_SUBCLASS_EDGES = np.ascontiguousarray(subclass_edges, dtype=np.float64)
    WORKER_GUARD = np.ascontiguousarray(guard, dtype=np.float64)
    WORKER_PROGRESS = np.frombuffer(progress, dtype=np.int64) if progress is not None else None

    WORKER_THR = thr
    WORKER_NEAR = near
    WORKER_FLOOR = floor
    WORKER_DECAY = decay
    WORKER_MISSING_PENALTY = missing_penalty
    WORKER_TOP_N = top_n


def process_structure_range(position_range):
    """
    `position_range` is (position_start, position_end) into the
    worker's `indices` array (see initialize_worker), not necessarily
    raw structure indices -- see score_range_keep_top_n_subclass.
    """
    if len(position_range) == 3:
        progress_slot, position_start, position_end = position_range
    else:
        progress_slot = 0
        position_start, position_end = position_range
    start_time = time.time()

    scores, indices, count, target_beat_counts = score_range_keep_top_n_subclass(
        WORKER_EXP_D, WORKER_EXP_I, WORKER_EXP_TOL_MINUS, WORKER_EXP_TOL_PLUS,
        WORKER_FLAT_D, WORKER_FLAT_I, WORKER_OFFSETS, WORKER_INDICES,
        position_start, position_end,
        WORKER_THR, WORKER_NEAR, WORKER_FLOOR, WORKER_DECAY,
        WORKER_MISSING_PENALTY, WORKER_TOP_N, WORKER_TARGET_SCORES,
        WORKER_SUBCLASS_EDGES, WORKER_GUARD, WORKER_PROGRESS, progress_slot,
    )

    elapsed = time.time() - start_time
    return {
        "start": position_start, "end": position_end,
        "scores": scores, "indices": indices, "count": count,
        "target_beat_counts": target_beat_counts, "elapsed": elapsed, "pid": os.getpid(),
    }


def merge_worker_top_results(worker_results, top_n: int):
    heap = []
    for result in worker_results:
        scores = result["scores"]
        indices = result["indices"]
        count = result["count"]
        for k in range(int(count)):
            score = float(scores[k])
            structure_index = int(indices[k])
            candidate = (score, structure_index)
            if len(heap) < top_n:
                heapq.heappush(heap, candidate)
            elif score > heap[0][0]:
                heapq.heapreplace(heap, candidate)
    return sorted(heap, key=lambda item: item[0], reverse=True)


def merge_target_beat_counts(worker_results, number_of_targets: int) -> np.ndarray:
    totals = np.zeros(number_of_targets, dtype=np.int64)
    for result in worker_results:
        totals += result["target_beat_counts"]
    return totals


def precompile_numba_functions(cfg: MatchConfig):
    dummy_exp_d = np.asarray([1.0], dtype=np.float32)
    dummy_exp_i = np.asarray([1.0], dtype=np.float32)
    dummy_tol = np.asarray([0.01], dtype=np.float32)
    dummy_flat_d = np.asarray([1.0], dtype=np.float32)
    dummy_flat_i = np.asarray([1.0], dtype=np.float32)
    dummy_offsets = np.asarray([0, 1], dtype=np.int64)
    dummy_indices = np.asarray([0], dtype=np.int64)
    for array in (dummy_flat_d, dummy_flat_i, dummy_offsets, dummy_indices):
        array.flags.writeable = False
    dummy_targets = np.full((1, 1), -1e9, dtype=np.float64)
    dummy_edges = np.linspace(0.5, 1.5, cfg.subclass_count + 1)

    score_range_keep_top_n_subclass(
        dummy_exp_d, dummy_exp_i, dummy_tol, dummy_tol,
        dummy_flat_d, dummy_flat_i, dummy_offsets, dummy_indices, 0, 1,
        cfg.intensity_match_threshold, cfg.intensity_quality_near,
        cfg.intensity_quality_floor, cfg.intensity_quality_decay,
        cfg.missing_peak_penalty, 1, dummy_targets, dummy_edges,
        cfg.guard_params(), np.zeros(1, dtype=np.int64), 0,
    )
