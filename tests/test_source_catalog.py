"""Validate reference-cache counts, full citation coverage and static rendering."""
from pathlib import Path
import unittest

from pxrd_frontend import source_catalog as catalog


class SourceCatalogTests(unittest.TestCase):
    def test_dataset_totals_and_citations(self):
        self.assertEqual(catalog.TOTAL, 5_215_598)
        self.assertEqual(len(catalog.SOURCES), 12)
        self.assertEqual(len({tag for tag, _, _ in catalog.SOURCES}), 12)
        self.assertEqual(len(catalog.DATABASES), 9)
        self.assertEqual({group for _, group, _ in catalog.SOURCES}, set(catalog.DATABASES))
        self.assertEqual(sum(len(db["refs"]) for db in catalog.DATABASES.values()), 16)
        self.assertEqual(sum(count for _, group, count in catalog.SOURCES if group == "alexandria"), 2_165_734)
        for _, _, count in catalog.SOURCES:
            self.assertGreater(count, 0)

    def test_generated_web_catalog_matches_shared_data(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "frontend/src/pxrd_frontend/web/assets/index.html").read_text(encoding="utf-8")
        start = html.index(catalog.START)
        end = html.index(catalog.END, start) + len(catalog.END)
        self.assertEqual(html[start:end], catalog.render_html())
        self.assertIn('id="source-total">5,215,598', html)
        for tag, group, count in catalog.SOURCES:
            self.assertIn(f"<code>{tag}</code>", html)
            self.assertIn(f'value="{count}"', html)
            self.assertIn(f'href="#cite-{group}"', html)
        for db in catalog.DATABASES.values():
            for _, _, _, doi in db["refs"]:
                if doi:
                    self.assertIn("https://doi.org/" + doi, html)


if __name__ == "__main__":
    unittest.main()
