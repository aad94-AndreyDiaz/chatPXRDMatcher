"""
pxrd_backend/matching/scoring.py
============================================================
NUMBA PRIMITIVES (subclass matching) + WORKER GLOBALS / POOL
FUNCTIONS (populated once per worker process by initialize_worker;
all scoring settings are passed in explicitly rather than read from
module constants, so this is safe to reconfigure between GUI runs)

SUBCLASS GUARDS
The subclass method is unchanged in structure: d-spacing strata,
per-experimental-peak matching with the same position/intensity
quality curves and missing-peak penalty, and a score built from
per-subclass results. Three guards were added so that skewed samples
are not matched by structures that merely carry a huge number of
peaks inside the same subclass(es):

  1. Capped subclass influence. Subclass weights are proportional to
     the number of experimental peaks in each stratum, but no stratum
     may carry more than max(subclass_max_share, 1/active) of the
     score (excess is water-filled onto the other strata).
  2. Shared-peak discount. A simulated peak already claimed by a
     stronger experimental peak can still be matched again, but the
     credit is multiplied by shared_peak_credit.
  3. Unexplained-peak penalty (quality over quantity). Within each
     stratum, the intensity-weighted fraction of simulated peaks that
     no experimental peak explained is multiplied by
     extra_peak_penalty and subtracted from that stratum's score.

Experimental arrays passed to score_subclass should be sorted by
DESCENDING intensity so strong experimental peaks claim simulated
peaks first (pxrd_pipeline does this for the scoring copies).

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
    """Weights proportional to experimental-peak count per stratum, but no
    stratum may exceed max(max_share, 1/active). Excess is water-filled onto
    the uncapped strata. Weights sum to 1 (or all 0 if nothing is active)."""
    n = counts.size
    weights = np.zeros(n, dtype=np.float64)
    capped = np.zeros(n, dtype=np.bool_)

    n_active = 0
    for k in range(n):
        if counts[k] > 0:
            n_active += 1
    if n_active == 0:
        return weights

    cap = max(max_share, 1.0 / n_active)

    for _ in range(n):
        remaining = 1.0
        free_total = 0.0
        for k in range(n):
            if capped[k]:
                remaining -= cap
            elif counts[k] > 0:
                free_total += counts[k]
        if free_total <= 0.0:
            break
        changed = False
        for k in range(n):
            if counts[k] > 0 and not capped[k]:
                if remaining * counts[k] / free_total > cap:
                    capped[k] = True
                    changed = True
        if not changed:
            for k in range(n):
                if counts[k] > 0 and not capped[k]:
                    weights[k] = remaining * counts[k] / free_total
            break

    for k in range(n):
        if capped[k]:
            weights[k] = cap

    s = 0.0
    for k in range(n):
        s += weights[k]
    if s > 0.0:
        for k in range(n):
            weights[k] /= s
    return weights


@njit(cache=not getattr(sys, "frozen", False))
def score_subclass(
    exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
    flat_d, flat_intensity, peak_start, peak_end,
    thr, near, floor, decay, missing_penalty,
    guard, subclass_edges,
) -> float:
    # guard = [max_share, extra_peak_penalty, extra_peak_min_intensity, shared_peak_credit]
    # exp arrays should be sorted by DESCENDING intensity (pipeline does this) so
    # strong experimental peaks claim simulated peaks first.
    n_sim = peak_end - peak_start
    n_exp = exp_d.size
    if n_sim <= 0 or n_exp == 0:
        return 0.0

    max_share = guard[0]
    extra_penalty = guard[1]
    extra_min_i = guard[2]
    shared_credit = guard[3]

    n_subclasses = subclass_edges.size - 1
    subclass_points = np.zeros(n_subclasses, dtype=np.float64)
    subclass_counts = np.zeros(n_subclasses, dtype=np.int64)

    # credit[j] = best match quality any experimental peak achieved on sim peak j
    credit = np.zeros(n_sim, dtype=np.float64)

    for ei in range(n_exp):
        exp_i_val = exp_intensity[ei]
        if exp_i_val <= 0.0:
            continue
        target_d = exp_d[ei]

        sc = 0
        for k in range(n_subclasses):
            if subclass_edges[k] <= target_d <= subclass_edges[k + 1]:
                sc = k
                break

        tol_minus = exp_tol_minus[ei]
        tol_plus = exp_tol_plus[ei]
        window_lo = target_d - tol_minus
        window_hi = target_d + tol_plus
        window_start = lower_bound_peak(flat_d, peak_start, peak_end, window_lo)
        window_end = lower_bound_peak(flat_d, window_start, peak_end, window_hi)
        while window_end < peak_end and flat_d[window_end] <= window_hi:
            window_end += 1

        best_eff = -1.0
        best_raw = 0.0
        best_gi = -1
        for gi in range(window_start, window_end):
            sim_i_val = flat_intensity[gi]
            if sim_i_val <= 0.0:
                continue
            difference = flat_d[gi] - target_d
            if difference < 0.0:
                local_tol, distance = tol_minus, -difference
            else:
                local_tol, distance = tol_plus, difference
            position_weight = max(0.0, 1.0 - distance / local_tol)
            quality = intensity_match_quality(exp_i_val, sim_i_val, thr, near, floor, decay)
            combined = position_weight * quality

            # Prefer unclaimed sim peaks; re-using a claimed one is discounted.
            if credit[gi - peak_start] > 0.0:
                eff = combined * shared_credit
            else:
                eff = combined
            if eff > best_eff:
                best_eff = eff
                best_raw = combined
                best_gi = gi

        subclass_counts[sc] += 1
        if best_gi >= 0:
            subclass_points[sc] += best_eff
            local = best_gi - peak_start
            if best_raw > credit[local]:
                credit[local] = best_raw
        else:
            subclass_points[sc] -= missing_penalty

    # Quality-over-quantity: intensity-weighted fraction of simulated peaks
    # (inside the experimental d range) that the experiment did NOT explain.
    sim_total = np.zeros(n_subclasses, dtype=np.float64)
    sim_unexplained = np.zeros(n_subclasses, dtype=np.float64)

    hi_edge = subclass_edges[n_subclasses]
    sgi = lower_bound_peak(flat_d, peak_start, peak_end, subclass_edges[0])
    while sgi < peak_end and flat_d[sgi] <= hi_edge:
        si = flat_intensity[sgi]
        if si >= extra_min_i:
            d_val = flat_d[sgi]
            sck = n_subclasses - 1
            for k in range(n_subclasses):
                if subclass_edges[k] <= d_val <= subclass_edges[k + 1]:
                    sck = k
                    break
            c = credit[sgi - peak_start]
            if c > 1.0:
                c = 1.0
            sim_total[sck] += si
            sim_unexplained[sck] += si * (1.0 - c)
        sgi += 1

    weights = capped_subclass_weights(subclass_counts, max_share)

    total = 0.0
    any_active = False
    for k in range(n_subclasses):
        if subclass_counts[k] > 0:
            any_active = True
            sub = subclass_points[k] / subclass_counts[k]
            if sim_total[k] > 0.0:
                sub -= extra_penalty * (sim_unexplained[k] / sim_total[k])
            total += weights[k] * sub

    if not any_active:
        return 0.0
    return total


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

    for position in range(position_start, position_end):
        # Report only every 1024 structures, without changing local top-N,
        # comparison order, or target ranking. Each range owns a separate slot.
        if progress is not None and (position - position_start) % 1024 == 0:
            progress[progress_slot] = position - position_start
        structure_index = indices[position]
        peak_start = int(offsets[structure_index])
        peak_end = int(offsets[structure_index + 1])

        score = score_subclass(
            exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
            flat_d, flat_intensity, peak_start, peak_end,
            thr, near, floor, decay, missing_penalty, guard, subclass_edges,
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
