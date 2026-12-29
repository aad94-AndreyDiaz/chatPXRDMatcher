"""Portable resource detection and safe multiprocessing policy."""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path


def _quota_limit(root: Path = Path("/sys/fs/cgroup")) -> int | None:
    """Support common cgroup v2 and v1 CPU limits, including nested cgroups."""
    paths = [root]
    try:
        for line in Path("/proc/self/cgroup").read_text().splitlines():
            _, controllers, location = line.split(":", 2)
            if not controllers:
                paths.append(root / location.lstrip("/"))
            elif "cpu" in controllers.split(","):
                paths.extend(root / controller / location.lstrip("/")
                             for controller in ("cpu", "cpu,cpuacct"))
    except (OSError, ValueError):
        pass
    paths.extend([root / "cpu", root / "cpu,cpuacct"])
    limits = []
    for path in paths:
        try:
            quota, period = (path / "cpu.max").read_text().split()[:2]
            if quota != "max" and int(quota) > 0 and int(period) > 0:
                limits.append(math.ceil(int(quota) / int(period)))
        except (OSError, ValueError):
            pass
        try:
            quota = int((path / "cpu.cfs_quota_us").read_text())
            period = int((path / "cpu.cfs_period_us").read_text())
            if quota > 0 and period > 0:
                limits.append(math.ceil(quota / period))
        except (OSError, ValueError):
            pass
    return min(limits) if limits else None


def available_cpu_count() -> int:
    """Respect OS CPU affinity, CPU quotas and SLURM allocations."""
    count = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    try:
        count = min(count, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        pass
    try:
        slurm = int(os.environ.get("SLURM_CPUS_PER_TASK", "0"))
        if slurm > 0:
            count = min(count, slurm)
    except ValueError:
        pass
    if sys.platform.startswith("linux"):
        quota = _quota_limit()
        if quota:
            count = min(count, quota)
    return max(1, count)


def worker_start_method() -> str:
    """Use spawn on all platforms, including restricted Linux containers.

    Spawn avoids forking a live GUI/server thread with native libraries loaded.
    The read-only memory maps keep the cache shared across spawned processes.
    """
    return "spawn"
