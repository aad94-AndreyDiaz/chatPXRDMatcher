"""Start the local browser interface without requiring Tk or a display."""
from pathlib import Path
import multiprocessing
import sys


def main():
    multiprocessing.freeze_support()
    if not getattr(sys, "frozen", False):
        root = Path(__file__).resolve().parent
        sys.path[:0] = [str(root / layer / "src") for layer in ("frontend", "backend")]
    from pxrd_frontend.web.server import main as serve
    serve()


if __name__ == "__main__":
    main()
