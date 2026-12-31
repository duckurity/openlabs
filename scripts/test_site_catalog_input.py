"""Check the site catalog import before publishing generated content."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from site_catalog_input import INDEX, STATE_PATH, digest, import_catalog, restore_site_inputs

PAGE = "content/labs/example.mdx"
SHAPE = "public/shapes/example.svg"
STAMP = "2026-12-31T00:00:00+00:00"


class SiteCatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        directory = Path(workspace.name)
        self.site = directory / "site"
        self.release = directory / "release"
        self.catalog = self.release / "catalog.json"
        self.put(self.site / INDEX, b"{/* catalog-public:start */}\nBefore\n{/* catalog-public:end */}\n")
        self.put(self.site / "content/labs/old.mdx", b"Old lab\n")
        self.put(self.release / "presentation" / PAGE, b"Published lab\n")
        self.put(self.release / "presentation" / SHAPE, b"<svg />\n")
        self.data = {
            "version": 1,
            "source_revision": "a" * 40,
            "published_at": STAMP,
            "labs": [{
                "slug": "example",
                "track": "web",
                "status": "supported",
                "site_page": PAGE,
                "site_page_sha256": digest(b"Published lab\n"),
                "last_modified": STAMP,
                "site_assets": {SHAPE: digest(b"<svg />\n")},
            }],
        }

    @staticmethod
    def put(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def write_catalog(self) -> str:
        content = json.dumps(self.data).encode()
        self.catalog.write_bytes(content)
        return digest(content)

    def assert_intact(self) -> None:
        self.assertIn("Before", (self.site / INDEX).read_text())
        self.assertTrue((self.site / "content/labs/old.mdx").is_file())
        self.assertFalse((self.site / PAGE).exists())
        self.assertFalse((self.site / STATE_PATH).exists())

    def test_import_and_restore(self) -> None:
        self.assertEqual(import_catalog(self.site, self.catalog, self.write_catalog()), 1)
        self.assertIn("**1 supported**", (self.site / INDEX).read_text())
        self.assertEqual((self.site / PAGE).read_bytes(), b"Published lab\n")
        self.assertEqual((self.site / SHAPE).read_bytes(), b"<svg />\n")
        self.assertFalse((self.site / "content/labs/old.mdx").exists())
        state = json.loads((self.site / STATE_PATH).read_text())
        self.assertEqual(state["dates"][PAGE], STAMP)
        restore_site_inputs(self.site)
        self.assertFalse((self.site / SHAPE).exists())
        self.assertFalse((self.site / STATE_PATH).exists())

    def test_wrong_pin_leaves_site_intact(self) -> None:
        self.write_catalog()
        with self.assertRaisesRegex(ValueError, "maintainer pin"):
            import_catalog(self.site, self.catalog, "0" * 64)
        self.assert_intact()

    def test_tampered_asset_leaves_site_intact(self) -> None:
        self.put(self.release / "presentation" / SHAPE, b"Different asset\n")
        with self.assertRaisesRegex(ValueError, "presentation checksum mismatch"):
            import_catalog(self.site, self.catalog, self.write_catalog())
        self.assert_intact()

    def test_asset_cannot_escape_lab_directory(self) -> None:
        self.data["labs"][0]["site_assets"]["public/labs-assets/example/../../untrusted.svg"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "invalid or duplicate site asset"):
            import_catalog(self.site, self.catalog, self.write_catalog())
        self.assert_intact()

    def test_missing_shape_digest_leaves_site_intact(self) -> None:
        self.data["labs"][0]["site_assets"] = {}
        with self.assertRaisesRegex(ValueError, "must include the lab shape digest"):
            import_catalog(self.site, self.catalog, self.write_catalog())
        self.assert_intact()

    def test_unsupported_catalog_version_leaves_site_intact(self) -> None:
        self.data["version"] = 2
        with self.assertRaisesRegex(ValueError, "site catalog version 1"):
            import_catalog(self.site, self.catalog, self.write_catalog())
        self.assert_intact()


if __name__ == "__main__":
    unittest.main()
