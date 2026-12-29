"""Local reference-file discovery. No GUI, network, or whole-disk scanning."""
from __future__ import annotations

import os
import re
import stat
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from pxrd_backend.config.paths import project_root


NOT_FOUND_MESSAGE = "Could not find data folder"


@dataclass(frozen=True)
class ReferenceRequest:
    configured_path: str
    expected_filename: str


@dataclass(frozen=True)
class ReferenceResult:
    path: Path | None
    source: str

    @property
    def message(self) -> str:
        return f"Found: {self.source}" if self.path else NOT_FOUND_MESSAGE


def downloads_directory() -> Path:
    """Find Downloads on this computer, including redirected user folders."""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as key:
                value, _ = winreg.QueryValueEx(
                    key, "{374DE290-123F-4565-9164-39C4925E467B}"
                )
            if isinstance(value, str) and value.strip():
                return Path(os.path.expandvars(value)).expanduser()
        except (ImportError, OSError):
            pass
    elif sys.platform.startswith("linux"):
        # XDG allows the Downloads folder to be renamed or relocated.
        try:
            config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            content = (config / "user-dirs.dirs").read_text(encoding="utf-8")
            for line in content.splitlines():
                match = re.fullmatch(r'\s*XDG_DOWNLOAD_DIR\s*=\s*"([^"]+)"\s*', line)
                if match:
                    candidate = Path(os.path.expandvars(match.group(1))).expanduser()
                    if candidate.is_absolute() and candidate != Path.home():
                        return candidate
        except (OSError, UnicodeError):
            pass
    return Path.home() / "Downloads"


def _existing_file(path: Path) -> Path | None:
    try:
        if path.is_file():
            return path.resolve()
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def _configured_candidate(text: str, root: Path) -> Path | None:
    if not text.strip():
        return None
    try:
        path = Path(text.strip()).expanduser()
        return _existing_file(path if path.is_absolute() else root / path)
    except (OSError, RuntimeError, ValueError):
        return None


def _expected_names(request: ReferenceRequest) -> set[str]:
    # Prefer the filename in the user's configured path; accept the original
    # startup filename as a fallback if a path was mistyped.
    names = {request.expected_filename} if request.expected_filename else set()
    if request.configured_path.strip():
        names.add(Path(request.configured_path.strip()).name)
    return {name.casefold() for name in names if name}


def _matches_filename(name: str, names: set[str]) -> bool:
    lowered = name.casefold()
    if lowered in names:
        return True
    # Browsers may append " (1)" to a repeated download.
    normalized = re.sub(r" \(\d+\)(?=\.[^.]+$)", "", lowered)
    return normalized in names


def _is_link_directory(path: Path) -> bool:
    """Do not follow symlinks or Windows junctions out of the search tree."""
    try:
        info = path.lstat()
        return path.is_symlink() or bool(
            getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        )
    except OSError:
        return True


def _newest_matches(
    directory: Path, names_by_key: Mapping[str, set[str]], cutoff: float | None,
) -> dict[str, Path]:
    """Walk once for every requested filename; choose the newest eligible file."""
    best: dict[str, tuple[float, str, Path]] = {}
    if not directory.is_dir() or not names_by_key:
        return {}
    for parent, dirs, files in os.walk(directory, followlinks=False):
        base = Path(parent)
        dirs[:] = [name for name in dirs if not _is_link_directory(base / name)]
        for filename in files:
            keys = [key for key, names in names_by_key.items()
                    if _matches_filename(filename, names)]
            if not keys:
                continue
            path = base / filename
            try:
                # Downloads discovery stays inside Downloads. Symlinked local
                # data files are allowed, as users often link large caches.
                if cutoff is not None and path.is_symlink():
                    continue
                if not path.is_file():
                    continue
                modified = path.stat().st_mtime
                if cutoff is not None and modified < cutoff:
                    continue
                candidate = (modified, str(path), path)
            except OSError:
                continue
            for key in keys:
                if key not in best or candidate[:2] > best[key][:2]:
                    best[key] = candidate
    return {key: entry[2].resolve() for key, entry in best.items()}


def find_reference_files(
    requests: Mapping[str, ReferenceRequest],
    *,
    root: Path | None = None,
    downloads: Path | None = None,
    max_age_days: int = 30,
    now: float | None = None,
) -> dict[str, ReferenceResult]:
    """Resolve configured paths, root/data, then recent Downloads in that order.

    The 30-day cutoff applies only to Downloads, using file modification time.
    Local data and explicit paths have no age limit. Unrelated filenames are
    ignored even if their extension matches. This also searches extracted
    subdirectories; it does not open archives or inspect scientific file data.
    """
    if max_age_days < 1:
        raise ValueError("max_age_days must be positive")
    root = project_root() if root is None else Path(root).resolve()
    found: dict[str, ReferenceResult] = {}
    pending = {}
    for key, request in requests.items():
        path = _configured_candidate(request.configured_path, root)
        if path is not None:
            found[key] = ReferenceResult(path, "configured path")
        else:
            pending[key] = _expected_names(request)

    # A direct data/ file is preferable to copies in subdirectories.
    data = root / "data"
    for key, names in list(pending.items()):
        # On case-sensitive filesystems the recursive scan handles a case
        # mismatch; the exact expected name wins here when present.
        request = requests[key]
        preferred = [Path(request.configured_path.strip()).name, request.expected_filename]
        for name in dict.fromkeys(preferred):
            if name and name.casefold() in names:
                path = _existing_file(data / Path(name).name)
                if path is not None:
                    found[key] = ReferenceResult(path, "data folder")
                    del pending[key]
                    break
    for key, path in _newest_matches(data, pending, cutoff=None).items():
        found[key] = ReferenceResult(path, "data folder")
        del pending[key]

    if pending:
        cutoff = (time.time() if now is None else now) - max_age_days * 86400
        directory = downloads_directory() if downloads is None else Path(downloads)
        for key, path in _newest_matches(directory, pending, cutoff).items():
            found[key] = ReferenceResult(path, "Downloads")
            del pending[key]

    for key in pending:
        found[key] = ReferenceResult(None, "not found")
    return found
