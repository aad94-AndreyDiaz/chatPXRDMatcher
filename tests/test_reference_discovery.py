"""Reference discovery regressions: isolated temporary folders, no real Downloads scan."""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

from pxrd_backend.data.discovery import (
    NOT_FOUND_MESSAGE,
    ReferenceRequest,
    find_reference_files,
)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "app"
        self.downloads = Path(self.temp.name) / "Downloads"
        self.root.mkdir()
        self.downloads.mkdir()
        self.now = time.time()

    def create(self, base, name, days=0):
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test fixture")
        modified = self.now - days * 86400
        os.utime(path, (modified, modified))
        return path.resolve()

    def find(self, requests):
        return find_reference_files(
            requests, root=self.root, downloads=self.downloads, now=self.now,
        )

    def test_explicit_absolute_and_relative_paths_take_precedence(self):
        absolute = self.create(Path(self.temp.name), "custom.npz", days=90)
        relative = self.create(self.root, "elsewhere/custom.csv", days=90)
        self.create(self.downloads, "custom.npz")
        self.create(self.downloads, "custom.csv")
        result = self.find({
            "cache": ReferenceRequest(str(absolute), "custom.npz"),
            "csv": ReferenceRequest("elsewhere/custom.csv", "custom.csv"),
        })
        self.assertEqual(result["cache"].path, absolute)
        self.assertEqual(result["csv"].path, relative)
        self.assertEqual(result["cache"].source, "configured path")

    def test_data_folder_has_no_age_limit_and_wins_over_downloads(self):
        data = self.create(self.root, "data/cache.npz", days=180)
        self.create(self.downloads, "cache.npz")
        result = self.find({"cache": ReferenceRequest("invalid/cache.npz", "cache.npz")})
        self.assertEqual(result["cache"].path, data)
        self.assertEqual(result["cache"].source, "data folder")

    def test_downloads_newest_recursive_and_copy_suffix(self):
        self.create(self.downloads, "cache.npz", days=5)
        newest = self.create(self.downloads, "extracted/data/CACHE (2).NPZ", days=1)
        self.create(self.downloads, "another/cache.npz", days=25)
        self.create(self.downloads, "unrelated.npz")
        csv = self.create(self.downloads, "list.csv", days=2)
        result = self.find({
            "cache": ReferenceRequest("missing/cache.npz", "cache.npz"),
            "csv": ReferenceRequest("missing/list.csv", "list.csv"),
        })
        self.assertEqual(result["cache"].path, newest)
        self.assertEqual(result["csv"].path, csv)
        self.assertEqual(result["cache"].source, "Downloads")

    def test_cutoff_missing_file_and_unrelated_file(self):
        self.create(self.downloads, "cache.npz", days=31)
        self.create(self.downloads, "unrelated.csv")
        result = self.find({
            "cache": ReferenceRequest("data/cache.npz", "cache.npz"),
            "csv": ReferenceRequest("data/list.csv", "list.csv"),
        })
        for key in result:
            self.assertIsNone(result[key].path)
            self.assertEqual(result[key].message, NOT_FOUND_MESSAGE)

    def test_renamed_configured_filename_is_discoverable(self):
        custom = self.create(self.downloads, "new-reference.npz", days=2)
        result = self.find({
            "cache": ReferenceRequest("invalid/new-reference.npz", "old-reference.npz")
        })
        self.assertEqual(result["cache"].path, custom)

    def test_does_not_follow_linked_download_subdirectory(self):
        outside = self.create(Path(self.temp.name), "outside/cache.npz")
        try:
            (self.downloads / "linked").symlink_to(outside.parent, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        result = self.find({"cache": ReferenceRequest("", "cache.npz")})
        self.assertIsNone(result["cache"].path)


if __name__ == "__main__":
    unittest.main()
