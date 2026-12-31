# Architecture and migration notes

## Module map

| Previous file (GUI1/) | New module |
| --- | --- |
| pxrd_gui.py | frontend/src/pxrd_frontend/app/launcher.py |
| pxrd_app.py | frontend/src/pxrd_frontend/app/window.py |
| pxrd_gui_settings.py | frontend/src/pxrd_frontend/views/settings.py |
| pxrd_gui_results.py | frontend/src/pxrd_frontend/views/results.py |
| pxrd_gui_help.py | frontend/src/pxrd_frontend/views/help.py |
| pxrd_gui_export.py | frontend/src/pxrd_frontend/services/export.py + backend/src/pxrd_backend/reporting/matchlist.py |
| pxrd_config.py | backend/src/pxrd_backend/config/settings.py + config/paths.py |
| pxrd_elements.py | backend/src/pxrd_backend/chemistry/elements.py |
| pxrd_composition.py | backend/src/pxrd_backend/chemistry/composition.py |
| pxrd_parsing.py | backend/src/pxrd_backend/data/experimental.py |
| pxrd_cache.py | backend/src/pxrd_backend/data/cache.py |
| pxrd_scoring.py | backend/src/pxrd_backend/matching/scoring.py |
| pxrd_pipeline.py | backend/src/pxrd_backend/matching/pipeline.py |
| pxrd_gui.sh / run_pxrd_gui.sh | scripts/run_pxrd_gui.sh |
| build_exe.py | build_exe.py (root) |
| NewDiffractGPT01.yml | layer-specific requirements and package manifests |

The former `GUI1/` wrapper, duplicated `combined_pxrd.py` and
`chained_files.txt` source snapshots, and full cluster environment export
are no longer part of the active source tree. They remain in Git history
at commit `fffa9a07b2c0cfddb934497e3b114204efca5969`. The original long
architecture README is also available at that commit.

## Runtime boundary

```text
run_pxrd.py
   -> frontend.app.launcher -> frontend.app.window
      -> views.settings -> backend.config.settings
      -> background thread -> backend.matching.pipeline
         -> data.experimental / chemistry.composition / data.cache
         -> matching.scoring (multiprocessing workers + Numba JIT)
      <- PipelineResult / queued progress messages
      -> views.results -> matplotlib Tk canvas
      -> services.export -> reporting.matchlist (pure CSV writer)
```

The reusable backend API is `run_matching_pipeline(cfg, exp_path, log,
progress_cb, two_theta_shift=0.0)` in `pxrd_backend.matching.pipeline`.
The frontend is the only layer that mutates Tk widgets and does so via the
existing main-thread queue poller. For programmatic use, pass a
`MatchConfig` and ordinary Python callbacks. On Windows/macOS invoke
multiprocessing from a guarded `if __name__ == "__main__":` entry point.
The launcher calls `freeze_support()` before importing the GUI.

## Scientific invariants preserved

- Internal matching uses d-spacing, with Bragg conversion from experimental
  2theta. The scoring scale is sqrt(I/Imax), while display traces use 0–100.
- The Numba position/intensity quality curves, missing-peak penalty,
  subclass method and original diffraction arrays are retained.
  The cache embeds full Hill formulas using schema-v1 packed composition
  IDs, UTF-8 bytes, offsets and a version array.
- The cache NPZ contains `flat_d.npy`, `flat_i.npy`, `offsets.npy`,
  `names.npy`, and `wavelength.npy`, plus the four composition arrays; extraction
  is memory-mapped and tied to the source file identity.
- The element exclusion filter affects the bulk search only. Known target
  compositions are scored directly, and reduced-composition guesses are
  browsed against the full cache without changing scoring.
- Worker ranges index into the selected structure-index array, not
  directly into the cache when filtering is active.
- All platforms use spawn. This avoids forking active GUI/HTTP threads and
  works in containers where the forkserver transport is restricted. Included
  structure indices are stored in a temporary read-only memory map shared by
  the workers instead of pickling a full copy per worker. The worker count
  defaults to CPU affinity, cgroup quota and SLURM limits; CPU-bound Numba
  matching remains native. Numba caches compiled kernels in source runs.
- Perturbation supports the existing symmetric range or one signed 2θ shift in degrees. Positive shifts move peaks right; negative shifts move them left. Each perturbation gets its own result tab and distinct export filename.
  Output formats and plotting controls remain the same.

## Moving an existing checkout or build

1. Fetch the changed repository and start it from the root rather than GUI1.
2. Keep or move your existing data files into data/ (symlinks are fine), or
   select the existing file paths manually.
3. Rebuild the Windows program using the root build script; do not reuse
   old GUI1 build or dist directories.
4. For cluster launch scripts outside this repository, update the command
   to point to scripts/run_pxrd_gui.sh or run_pxrd.py. The old launchers
   were redundant and one invoked a non-entry-point module.

## Runtime presets and automatic reference discovery

- `frontend/config/runtime_defaults.py` is the shared desktop/browser startup preset.
  It creates the initial MatchConfig and display settings. The optional
  root-level `runtime_defaults.json` is a data-only override (no dynamic
  Python execution or rebuilding).
- `backend/data/discovery.py` resolves the explicitly configured path, searches
  the local data folder, and finally finds the newest eligible matching
  filename under Downloads (30-day modification-time cutoff by default).
- `frontend/services/reference_search.py` handles the startup lookup and
  cache arrow button. It passes immutable request snapshots to a daemon
  thread and receives results via the application's existing message queue.
  A manually edited field is not overwritten by a stale background result.
- The backend does not access Downloads automatically when running headless;
  only the desktop and local-browser interfaces request discovery.

## Local web runtime

```text
Browser (client-rendered HTML/CSS, compiled TypeScript)
   -> loopback HTTP API + local session token
      -> frontend.web.session (background matching thread)
         -> existing backend.matching.pipeline
      <- status, paginated matches, plotting traces
   -> browser canvas and match tables
   -> local server saves PNG via Matplotlib Agg and CSV via reporting.matchlist
```

There is no second scoring implementation and no remote compute service.
The loopback API restricts Host and Origin, requires a token for API calls,
and does not enable CORS. It intentionally assumes one local user.
Docker runs the same service with a container-internal listener and
a host-loopback port mapping; Apptainer and native Python use loopback
directly. Neither container needs a display server; both require writable
mounted data/output paths. Cross-platform builds use native dependencies and
are packaged per OS and architecture. Scientific speed depends on the
available CPU allocation, RAM and disk; benchmark the full research cache
before drawing conclusions about platform-specific throughput.

The TypeScript source is organized in `frontend/web_src/`: typed local API
contracts (`api.ts`), the settings inventory (`settings.ts`), client-side
diffraction plotting (`plot.ts`), and UI controller (`app.ts`). Strict
TypeScript compilation emits the checked-in offline `web/assets/app.js`.
Node.js is a development dependency only; the Python runtime does not use it.
The browser and original Tkinter application continue to share the same
Python engine and runtime defaults.

## Subclass guard behavior

The scorer keeps the original d-spacing strata and peak quality
(position weight multiplied by intensity quality), and the configured
missing-peak penalty. The following guards operate around that metric:

- The configured maximum subclass share is a hard weight ceiling. Count
  weights are water-filled across experimental strata without exceeding it.
  If fewer strata are occupied than needed to fill the unit budget, the
  unused budget is not redistributed beyond the cap. For example, with
  two occupied strata and a 0.35 cap, even a perfect pattern scores 0.70.
  Compare scores within a run; the maximum depends on the occupied strata.
- Each simulated peak can be owned by one experimental peak by default
  (shared peak credit = 0). Explicit nonzero overrides retain discounted
  reuse for legacy experiments. A zero-quality match incurs the existing
  missing-peak penalty. A structure containing no peaks incurs it too.
- For each subclass, the existing unexplained-peak penalty coefficient
  multiplies the larger of the intensity-weighted unexplained fraction and
  the fraction of eligible simulated peaks that are unclaimed. The intensity
  cutoff is the lower of the configured cutoff and the weakest positive
  experimental peak (sqrt-normalized scale); matched peaks always count.
  This prevents weak-peak clutter from disguising itself as quality.
- Unclaimed simulated peaks inside the experimental peak span in an empty
  subclass are charged to its nearest occupied subclass. Matched peaks
  are counted in their experimental owner's subclass, even across a
  subclass boundary or slightly beyond the observed peak extrema. Unclaimed
  peaks outside the observed span are not penalized without scan-limit data.
- Experimental subclass weights and assignments are prepared once per
  worker range. Known-target and bulk searches use the same Numba kernel.
  The new guards change rankings and scores; historical scores are not
  directly comparable. No cache rebuild or schema change is necessary.

