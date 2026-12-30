"""Rate-limited progress telemetry; never changes matching or ranking."""
from __future__ import annotations

import time


class StageProgress:
    def __init__(self, log, callback=None):
        self.log = log
        self.callback = callback
        self.name = ""
        self.last_update = self.last_log = 0.0
        self.last_total = None
        self.last_unit = ""

    def begin(self, name, total=None, unit="", detail=""):
        self.name = name
        self.last_update = self.last_log = time.monotonic()
        self.last_total, self.last_unit = total, unit
        self.log(f"{name}..." + (f" {detail}" if detail else ""))
        self._emit(0, total, unit, detail)

    def _emit(self, done, total, unit, detail):
        if self.callback is not None:
            self.callback({"name": self.name, "completed": int(done),
                           "total": int(total) if total is not None else None,
                           "unit": unit, "detail": detail})

    def update(self, done, total=None, unit="", detail=""):
        now = time.monotonic()
        # Always deliver the final count, otherwise coalesce rapid updates.
        if (now - self.last_update >= 0.5 or (total is not None and done >= total)
                or (total, unit) != (self.last_total, self.last_unit)):
            self.last_update = now
            self.last_total, self.last_unit = total, unit
            self._emit(done, total, unit, detail)
        if now - self.last_log >= 5.0:
            self.last_log = now
            count = f"{done:,}/{total:,} {unit}" if total is not None else f"{done:,} {unit}"
            self.log(f"  {self.name}: {count.strip()}" + (f" — {detail}" if detail else ""))
