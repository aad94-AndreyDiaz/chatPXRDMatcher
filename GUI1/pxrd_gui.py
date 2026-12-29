#!/usr/bin/env python3
"""
pxrd_gui.py
============================================================
Unified GUI for PXRD identification on the Wulver cluster --
entry point. All logic now lives in the pxrd_* modules alongside
this file (pxrd_config, pxrd_parsing, pxrd_composition, pxrd_cache,
pxrd_scoring, pxrd_pipeline, pxrd_app); this file just wires up and
launches the Tk app so the run command is unchanged.

Pipeline (all three of your existing scripts, one window):

  1. NORMALIZE   -- point it at a raw experimental file (.dat/.xy/.csv,
                    almost any 2theta/intensity layout). Parsed and
                    intensity-normalized (sqrt(I / Imax) scaling) in
                    pxrd_parsing.py.
  2. MATCH        -- the normalized pattern is scored against every
                    structure in the cache using the exact "subclass"
                    scoring method (numba kernels + multiprocessing
                    pool in pxrd_scoring.py, orchestrated by
                    pxrd_pipeline.py), with tolerance/quality-curve
                    settings editable from the Settings tab.
  3. VISUALIZE    -- the experimental pattern is plotted stacked
                    against its best cache match (or any match picked
                    from the results table), embedded live in the
                    window and savable to PNG. Toggle intensity /
                    sqrt(intensity) on Y, and 2theta / d-spacing on X.

  Also exports: the full ranked match list (Rank/ID/Full name/Score/
  Composition, plus the target-composition report if that switch is
  on) can be saved to a CSV alongside the figure -- either manually
  via the "Save Match List" button, or automatically right after each
  run finishes.

Run with:  python pxrd_gui.py
(Needs a display -- e.g. X11 forwarding / VNC / OnDemand desktop
session on Wulver. numpy, numba, and matplotlib must be available in
the environment you launch it from.)
============================================================
"""

import tkinter as tk
from tkinter import ttk

from pxrd_app import PXRDMatcherApp


def main():
    root = tk.Tk()

    try:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception:
        pass

    app = PXRDMatcherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()