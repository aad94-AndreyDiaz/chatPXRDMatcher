"""Desktop entry point. Import the GUI only after multiprocessing setup."""
from __future__ import annotations

import multiprocessing


def main():
    multiprocessing.freeze_support()
    import tkinter as tk
    from tkinter import ttk
    from pxrd_frontend.app.window import PXRDMatcherApp

    root = tk.Tk()
    try:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception:
        pass
    PXRDMatcherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
