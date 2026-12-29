"""Coordinate nonblocking local reference lookup with Tk's main-thread queue."""
from __future__ import annotations

from pathlib import Path
from threading import Thread

from pxrd_backend.data.discovery import (
    NOT_FOUND_MESSAGE,
    ReferenceRequest,
    find_reference_files,
)
from pxrd_frontend.config.runtime_defaults import INITIAL_MATCH_SETTINGS


REFERENCE_FIELDS = {
    "cache_file": "PXRD cache",
    "composition_file": "Composition CSV",
}


class ReferenceSearchMixin:
    def _prepare_reference_search(self):
        self._reference_buttons = {}
        self._reference_statuses = {}
        self._reference_active = {}
        self._reference_search_id = 0
        self._reference_names = {}
        for key in REFERENCE_FIELDS:
            value = getattr(self.cfg, key) or INITIAL_MATCH_SETTINGS[key]
            self._reference_names[key] = Path(value).name if value else ""

    def _reference_field_edited(self, key):
        # Clear obsolete success/error text when the user types or browses.
        self._reference_statuses[key].set(
            "Path edited; search result will not replace it."
            if key in self._reference_active else ""
        )

    def _start_initial_reference_searches(self):
        # A deliberately blank optional composition setting stays blank.
        keys = tuple(
            key for key in REFERENCE_FIELDS if self.vars[key].get().strip()
        )
        self._start_reference_search(keys)

    def _start_reference_search(self, keys):
        """Invoked on the GUI thread by startup or either arrow button."""
        keys = tuple(key for key in keys if key not in self._reference_active)
        if not keys:
            return
        self._reference_search_id += 1
        request_id = self._reference_search_id
        snapshots = {key: self.vars[key].get() for key in keys}
        requests = {
            key: ReferenceRequest(text, self._reference_names[key])
            for key, text in snapshots.items()
        }
        max_age = self.runtime_defaults.desktop["downloads_search_days"]
        for key in keys:
            self._reference_active[key] = request_id
            self._reference_statuses[key].set("Finding path…")
            self._reference_buttons[key].state(["disabled"])

        def worker():
            # Never read Tk variables or touch widgets from this thread.
            try:
                results = find_reference_files(requests, max_age_days=max_age)
                error = None
            except Exception as exc:
                results = {}
                error = str(exc)
            self.msg_queue.put(
                ("reference_search_done", request_id, snapshots, results, error)
            )

        Thread(target=worker, name="reference-file-search", daemon=True).start()

    def _finish_reference_search(self, request_id, snapshots, results, error):
        """Called only by the existing main-thread queue poller."""
        for key, original_text in snapshots.items():
            if self._reference_active.get(key) != request_id:
                continue
            del self._reference_active[key]
            self._reference_buttons[key].state(["!disabled"])
            if self.vars[key].get() != original_text:
                self._reference_statuses[key].set("Path edited manually.")
                continue

            result = results.get(key)
            if result is not None and result.path is not None:
                self.vars[key].set(str(result.path))
                self._reference_statuses[key].set(result.message)
                self._append_log(f"{REFERENCE_FIELDS[key]}: {result.path} ({result.source})")
            else:
                self._reference_statuses[key].set(NOT_FOUND_MESSAGE)
                detail = f" ({error})" if error else ""
                self._append_log(
                    f"{REFERENCE_FIELDS[key]}: {NOT_FOUND_MESSAGE}{detail}. "
                    "Enter a path, browse, or place the file in data/ and retry."
                )
