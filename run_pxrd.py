"""Run the desktop application from any working directory."""
from pathlib import Path
import multiprocessing
import sys


def main():
    multiprocessing.freeze_support()
    if not getattr(sys, "frozen", False):
        root = Path(__file__).resolve().parent
        sys.path[:0] = [str(root / layer / "src") for layer in ("frontend", "backend")]
    from pxrd_frontend.app.launcher import main as launch
    launch()


if __name__ == "__main__":
    main()
