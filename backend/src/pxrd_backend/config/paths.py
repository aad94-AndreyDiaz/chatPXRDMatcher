"""Resolve user data paths independently of the launch working directory."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def project_root() -> Path:
    """Find the checkout, installed runtime directory, or explicit data root.

    Frozen builds keep user data beside the executable, not in PyInstaller's
    temporary extraction directory. An installed wheel outside a checkout
    uses the directory from which the user launches it.
    """
    override = os.environ.get("PXRD_PROJECT_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).resolve()
        # A macOS .app bundles the binary inside Contents/MacOS. Keep
        # the reference data and user settings outside the app bundle.
        for parent in executable.parents:
            if parent.suffix.lower() == ".app":
                return parent.parent
        return executable.parent
    for parent in Path(__file__).resolve().parents:
        if (parent / ".pxrd-root").is_file():
            return parent
    return Path.cwd().resolve()


def resolve_project_path(path: str | Path) -> Path:
    """Anchor relative paths at the runtime root; accept absolute paths too."""
    candidate = Path(path).expanduser()
    return (candidate if candidate.is_absolute() else project_root() / candidate).resolve()
