"""Local browser session; uses the exact same scientific backend as Tk."""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, replace
from pathlib import Path
import math
import threading
import time
from typing import Any

from pxrd_backend.chemistry.composition import reduced_hill_key
from pxrd_backend.chemistry.elements import (
    format_excluded_elements, normalize_formula_to_hill, parse_excluded_elements,
)
from pxrd_backend.config.paths import resolve_project_path
from pxrd_backend.config.settings import MatchConfig, perturbation_shifts, validate_config
from pxrd_backend.data.cache import get_pattern_for_structure, to_intensity_scale
from pxrd_backend.data.discovery import ReferenceRequest, find_reference_files
from pxrd_backend.matching.pipeline import MatchingCancelled, run_matching_pipeline
from pxrd_backend.reporting.matchlist import write_matchlist_csv
from pxrd_frontend.config.runtime_defaults import (
    INITIAL_MATCH_SETTINGS, INITIAL_DESKTOP_SETTINGS, load_runtime_defaults, _validate_override,
)

def json_config(cfg):
    return {key: str(value) if isinstance(value, Path) else value
            for key, value in asdict(cfg).items()}


def _shifted_path(path, result):
    if not result.cfg.perturbation_enabled:
        return path
    shift = result.two_theta_shift
    text = f"{abs(shift):.6f}".rstrip("0").rstrip(".") or "0"
    tag = f"p{text}" if shift > 0 else f"m{text}" if shift < 0 else "0"
    return path.with_name(f"{path.stem}_shift_{tag}{path.suffix}")


def output_path(result, text, kind):
    suffix = "_comparison.png" if kind == "figure" else "_matches.csv"
    path = resolve_project_path(text) if text.strip() else result.experimental_file.with_name(
        result.experimental_file.stem + suffix)
    expected = ".png" if kind == "figure" else ".csv"
    if path.suffix.lower() != expected:
        raise ValueError(f"Output path must end in {expected}")
    return _shifted_path(path, result)


def traces(result, index, x_mode="2theta", y_mode="sqrt"):
    if x_mode not in {"2theta", "d"} or y_mode not in {"sqrt", "intensity"}:
        raise ValueError("Invalid plot axis")
    if not 0 <= index < len(result.offsets) - 1:
        raise ValueError("Invalid structure index")
    theta, d, intensity = get_pattern_for_structure(
        index, result.offsets, result.flat_d, result.flat_i, result.wavelength)
    exp_x = result.exp_d if x_mode == "d" else result.exp_theta
    sim_x = d if x_mode == "d" else theta
    exp_y = result.exp_display
    if y_mode == "intensity":
        exp_y, intensity = to_intensity_scale(exp_y), to_intensity_scale(intensity)
    return {"experimental": {"x": exp_x.tolist(), "y": exp_y.tolist()},
            "simulated": {"x": sim_x.tolist(), "y": intensity.tolist()},
            "x_label": "d-spacing (Å)" if x_mode == "d" else "2θ (degrees)",
            "y_label": "Intensity" if y_mode == "intensity" else "√Intensity"}


def write_figure(result, path, index, x_mode, y_mode):
    # Independent of Tk, pyplot, display servers, or browser rendering.
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    values = traces(result, index, x_mode, y_mode)
    fig = Figure(figsize=(10, 6))
    FigureCanvasAgg(fig)
    axes = fig.subplots(2, 1, sharex=True)
    for ax, key, color in zip(axes, ("simulated", "experimental"), ("#2563eb", "#028476")):
        series = values[key]
        ax.vlines(series["x"], 0, series["y"], colors=color)
        ax.set_ylim(0, 105)
        ax.set_ylabel(values["y_label"])
        ax.set_title(f"{key.title()} | shift {result.two_theta_shift:+.4f}°")
    axes[-1].set_xlabel(values["x_label"])
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)


class LocalSession:
    def __init__(self):
        self.defaults = load_runtime_defaults()
        self.lock = threading.RLock()
        self.export_lock = threading.Lock()
        self.logs = deque(self.defaults.warnings, maxlen=1500)
        self.results = []
        self.state = "idle"
        self.error = ""
        self.progress = [0, 0, 0, 0]
        self.stage = None
        self.stage_started = None
        self.generation = 0
        self.cancel_event = threading.Event()
        self.desktop = dict(self.defaults.desktop)

    def initial(self):
        return {"match": json_config(self.defaults.match),
                "desktop": dict(self.defaults.desktop),
                "warnings": list(self.defaults.warnings)}

    def discover(self, paths):
        if not isinstance(paths, dict) or not paths or set(paths) - {"cache_file", "composition_file"}:
            raise ValueError("Select a reference field")
        requests = {}
        for key, text in paths.items():
            if not isinstance(text, str):
                raise ValueError("Path must be text")
            default = getattr(self.defaults.match, key) or INITIAL_MATCH_SETTINGS[key]
            requests[key] = ReferenceRequest(text, Path(default).name if default else "")
        found = find_reference_files(requests, max_age_days=self.defaults.desktop["downloads_search_days"])
        return {key: {"path": str(value.path) if value.path else None, "message": value.message}
                for key, value in found.items()}

    def start(self, payload):
        supplied = payload.get("match", {})
        ui = payload.get("desktop", {})
        if not isinstance(supplied, dict) or not isinstance(ui, dict):
            raise ValueError("Expected settings objects")
        values = json_config(self.defaults.match)
        desktop = dict(self.defaults.desktop)
        for key, value in supplied.items():
            if key not in INITIAL_MATCH_SETTINGS:
                raise ValueError(f"Unknown matching setting: {key}")
            _validate_override(key, value, INITIAL_MATCH_SETTINGS[key])
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"{key} must be finite")
            values[key] = value
        for key, value in ui.items():
            if key not in INITIAL_DESKTOP_SETTINGS:
                raise ValueError(f"Unknown display setting: {key}")
            _validate_override(key, value, INITIAL_DESKTOP_SETTINGS[key])
            desktop[key] = value
        if values["nproc"] is None:
            values.pop("nproc")
        for key in ("cache_file", "composition_file", "mmap_dir"):
            values[key] = Path(values[key]) if values[key] else None
        values["excluded_elements"] = format_excluded_elements(parse_excluded_elements(values["excluded_elements"]))
        values["target_composition"] = normalize_formula_to_hill(values["target_composition"]) or values["target_composition"]
        values["compositional_guess_composition"] = reduced_hill_key(values["compositional_guess_composition"]) or values["compositional_guess_composition"]
        cfg = MatchConfig(**values)
        validate_config(cfg)
        if not desktop["experimental_file"].strip():
            raise ValueError("Select an experimental pattern file")
        exp = resolve_project_path(desktop["experimental_file"])
        if not exp.is_file():
            raise ValueError("Experimental pattern file not found")
        if not cfg.cache_file.is_file() or (cfg.composition_file and not cfg.composition_file.is_file()):
            raise ValueError("Could not find data folder. Find or enter the reference path.")
        shifts = perturbation_shifts(cfg)
        with self.lock:
            if self.state in {"running", "stopping"}:
                raise ValueError("A matching run is already in progress")
            self.results.clear()
            self.logs.clear()
            self.error = ""
            self.state = "running"
            self.progress = [1, len(shifts), 0, 1]
            self.stage = {"name": "Starting matching", "completed": 0, "total": None, "unit": "", "detail": ""}
            self.stage_started = time.monotonic()
            self.desktop = desktop
            self.generation += 1
            self.cancel_event = threading.Event()
            cancel_event = self.cancel_event
        threading.Thread(target=self._run, args=(cfg, exp, shifts, desktop, cancel_event), daemon=False).start()
        return self.status()

    def stop(self, payload):
        with self.lock:
            if payload.get("generation") != self.generation:
                raise ValueError("The matching run has changed; refresh its status.")
            if self.state == "running":
                self.state = "stopping"
                self.cancel_event.set()
                self.logs.append("Stop requested; releasing matching resources…")
            return self.status()

    def _log(self, text):
        with self.lock:
            self.logs.append(str(text))

    def _run(self, cfg, exp, shifts, desktop, cancel_event):
        def check():
            if cancel_event.is_set():
                raise MatchingCancelled()

        try:
            for i, shift in enumerate(shifts):
                check()
                # Extract/rebuild once per batch; Windows cannot delete a file
                # still mapped by an earlier perturbation result.
                active_cfg = cfg if i == 0 else replace(cfg, rebuild_mmap_cache=False)
                with self.lock:
                    self.progress = [i + 1, len(shifts), 0, 1]
                def progress(done, total):
                    with self.lock:
                        self.progress = [i + 1, len(shifts), int(done), int(total)]
                def report_stage(stage):
                    with self.lock:
                        if not self.stage or self.stage["name"] != stage["name"]:
                            self.stage_started = time.monotonic()
                        self.stage = dict(stage)
                result = run_matching_pipeline(active_cfg, exp, self._log, progress, float(shift),
                                               cancel_check=check, stage_cb=report_stage)
                report_stage({"name": "Saving results", "completed": 0, "total": None,
                              "unit": "", "detail": "Writing CSV and PNG reports"})
                with self.export_lock:
                    check()
                    # Once export has started, let the complete result finish writing.
                    # Stop never publishes half-scored results or interrupts file writes.
                    try:
                        path = output_path(result, desktop["output_matchlist"], "csv")
                        write_matchlist_csv(exp, result, path)
                        self._log(f"Saved match list: {path}")
                        if result.top_rows:
                            path = output_path(result, desktop["output_figure"], "figure")
                            write_figure(result, path, result.top_rows[0][5], desktop["x_axis_mode"], desktop["y_axis_mode"])
                            self._log(f"Saved figure: {path}")
                    except Exception as exc:
                        self._log(f"Automatic export failed: {exc}")
                with self.lock:
                    self.results.append(result)
            with self.lock:
                check()
                self.state = "done"
        except MatchingCancelled:
            with self.lock:
                self.state = "stopped"
                self.logs.append(f"Matching stopped. {len(self.results)} completed run(s) retained.")
        except Exception as exc:
            with self.lock:
                self.error = str(exc)
                self.state = "error"
                self.logs.append(f"Error: {exc}")

    def status(self):
        with self.lock:
            stage = dict(self.stage) if self.stage else None
            if stage is not None:
                stage["elapsed_seconds"] = max(0, int(time.monotonic() - self.stage_started)) if self.stage_started is not None else 0
            return {"state": self.state, "error": self.error, "progress": list(self.progress),
                    "stage": stage,
                    "generation": self.generation, "logs": list(self.logs),
                    "runs": [{"id": i, "shift": r.two_theta_shift,
                              "structures": r.number_of_structures_scored,
                              "total_structures": r.number_of_structures,
                              "seconds": r.total_elapsed, "top": len(r.top_rows),
                              "guess": len(r.compositional_guess_bucket),
                              "target": len(r.target_report or [])}
                             for i, r in enumerate(self.results)]}

    def result(self, run):
        with self.lock:
            if run < 0 or run >= len(self.results):
                raise ValueError("Unknown result")
            return self.results[run]

    def rows(self, run, kind, offset=0, limit=100):
        result = self.result(run)
        if kind == "top":
            rows = result.top_rows
            convert = lambda row: dict(zip(("rank", "display_id", "full_name", "score", "composition", "structure_index"), row))
        elif kind == "guess":
            rows = result.compositional_guess_bucket
            convert = lambda row: dict(zip(("display_id", "full_name", "composition", "structure_index"), row))
        elif kind == "target":
            rows = result.target_report or []
            convert = lambda row: {**row, "composition": result.cfg.target_composition}
        else:
            raise ValueError("Unknown result type")
        offset = max(0, offset)
        limit = min(250, max(1, limit))
        return {"total": len(rows), "rows": [convert(r) for r in rows[offset:offset + limit]]}

    def search(self, formula):
        normalized = normalize_formula_to_hill(formula)
        if not normalized:
            raise ValueError("Enter a composition")
        with self.lock:
            results = list(self.results)
        hits = []
        total = 0
        unique = set()
        found_runs = set()
        for run, result in enumerate(results):
            seen = set()
            groups = (
                ((r[1], r[4], r[5], r[0], r[3]) for r in result.top_rows),
                ((r[0], r[2], r[3], None, None) for r in result.compositional_guess_bucket),
            )
            for group in groups:
                for display_id, composition, index, rank, score in group:
                    if index in seen:
                        continue
                    seen.add(index)
                    if normalize_formula_to_hill(composition) != normalized:
                        continue
                    total += 1
                    unique.add(index)
                    found_runs.add(run)
                    if len(hits) < 250:
                        hits.append({"run": run, "display_id": display_id, "structure_index": index,
                                     "rank": rank, "score": score})
        return {"formula": normalized, "total": total, "unique": len(unique),
                "runs": len(found_runs), "hits": hits}

    def save(self, payload):
        result = self.result(int(payload["run"]))
        kind = payload["kind"]
        if kind not in {"figure", "csv"}:
            raise ValueError("Unknown export type")
        path = output_path(result, str(payload.get("path", "")), kind)
        with self.export_lock:
            if kind == "csv":
                write_matchlist_csv(result.experimental_file, result, path)
            else:
                index = int(payload["index"]) if "index" in payload else result.top_rows[0][5]
                write_figure(result, path, index, payload.get("x_mode", "2theta"),
                             payload.get("y_mode", "sqrt"))
        return {"path": str(path)}
