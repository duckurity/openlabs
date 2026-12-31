"""Verify the handoff from a Git revision to the site catalog importer."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from publish_site_catalog import publish
from site_catalog_input import INDEX, digest, import_catalog, load_catalog
from sync_site_content import render_mdx

PAGE = "content/labs/example.mdx"
SHAPE = "public/shapes/example.svg"
ALT_ASSET = "public/labs-assets/example/overview.svg"
SOURCE = "labs/web/example/lab.yml"
README = "labs/web/example/README.md"
SOURCE_ASSET = "labs/web/example/overview.svg"
DESCRIPTION = "A catalog publishing fixture."


class PublishSiteCatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.directory = Path(workspace.name)
        self.repo = self.directory / "source"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.put(SOURCE, (
            "contract_version: 1\n"
            "name: example\n"
            "track: web\n"
            "difficulty: easy\n"
            f"description: {DESCRIPTION}\n"
            f"flag_hash: {'0' * 64}\n"
            "status: supported\n"
            "techniques: []\n"
        ))
        brief = "# Example\n\nPublished lab page.\n\n![Overview](overview.svg)\n"
        self.put(README, brief)
        self.put(SOURCE_ASSET, "<svg />\n")
        self.put(PAGE, render_mdx(
            {
                "name": "example", "track": "web", "difficulty": "easy",
                "description": DESCRIPTION, "status": "supported",
            },
            brief.replace("](overview.svg)", "](/labs-assets/example/overview.svg)"),
            "8080",
            True,
            {"author_name": "example"},
            [],
            {"score": 100, "grade": "A"},
        ))
        self.put(SHAPE, "<svg />\n")
        self.put(ALT_ASSET, "<svg />\n")
        self.put("labs/web/example/service.txt", "Example service text.\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Publish example")
        self.revision = self.git("rev-parse", "HEAD").decode().strip()

    def git(self, *args: str) -> bytes:
        return subprocess.check_output(
            ["git", "-c", "user.name=Catalog test", "-c", "user.email=test@example.invalid",
             "-c", "commit.gpgsign=false", *args],
            cwd=self.repo,
        )

    def put(self, file: str, value: str) -> None:
        dest = self.repo / file
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(value, encoding="utf-8")

    def test_pinned_revision_is_reproducible_and_importable(self) -> None:
        output = self.directory / "release"
        pin = publish(self.repo, "main", ["web/example"], output)
        self.put(PAGE, "Dirty checkout data\n")
        repeated = self.directory / "repeat"
        self.assertEqual(publish(self.repo, self.revision, ["web/example"], repeated), pin)
        self.assertEqual((output / "catalog.json").read_bytes(), (repeated / "catalog.json").read_bytes())
        for path in (PAGE, SHAPE, ALT_ASSET):
            self.assertEqual((output / "presentation" / path).read_bytes(),
                             (repeated / "presentation" / path).read_bytes())
        manifest = json.loads((output / "catalog.json").read_text())
        self.assertEqual(manifest["source_revision"], self.revision)
        self.assertEqual(manifest["labs"][0]["description"], DESCRIPTION)
        self.assertNotIn("flag_hash", manifest["labs"][0])
        self.assertFalse((output / "presentation/labs").exists())

        site = self.directory / "site"
        index = site / INDEX
        index.parent.mkdir(parents=True)
        index.write_text("{/* catalog-public:start */}\nBefore\n{/* catalog-public:end */}\n")
        self.assertEqual(import_catalog(site, output / "catalog.json", pin), 1)
        self.assertIn("Published lab page.", (site / PAGE).read_text())
        self.assertIn("**1 supported**", index.read_text())
        self.assertEqual(digest((site / SHAPE).read_bytes()), manifest["labs"][0]["site_assets"][SHAPE])
        self.assertTrue((site / ALT_ASSET).is_file())

    def test_edited_publication_fails_the_original_pin(self) -> None:
        output = self.directory / "release"
        pin = publish(self.repo, "main", ["web/example"], output)
        page = output / "presentation" / PAGE
        page.write_text("Changed after review.\n")

        with self.assertRaisesRegex(ValueError, "presentation checksum mismatch"):
            load_catalog(output / "catalog.json", pin)

    def test_missing_source_leaves_no_release(self) -> None:
        output = self.directory / "release"
        with self.assertRaisesRegex(ValueError, "missing regular file"):
            publish(self.repo, "main", ["web/absent"], output)
        self.assertFalse(output.exists())

    def test_rejects_stale_page_after_metadata_change(self) -> None:
        self.put(SOURCE, (self.repo / SOURCE).read_text().replace("difficulty: easy", "difficulty: medium"))
        self.git("add", SOURCE)
        self.git("commit", "-qm", "Change lab difficulty")
        output = self.directory / "release"
        with self.assertRaisesRegex(ValueError, "stale generated page"):
            publish(self.repo, "HEAD", ["web/example"], output)
        self.assertFalse(output.exists())

    def test_rejects_stale_page_after_brief_change(self) -> None:
        self.put(README, (self.repo / README).read_text().replace("Published lab page.", "Revised lab brief."))
        self.git("add", README)
        self.git("commit", "-qm", "Update lab brief")
        output = self.directory / "release"
        with self.assertRaisesRegex(ValueError, "stale generated page"):
            publish(self.repo, "HEAD", ["web/example"], output)
        self.assertFalse(output.exists())

    def test_rejects_stale_published_image(self) -> None:
        self.put(SOURCE_ASSET, "<svg version='2.0' />\n")
        self.git("add", SOURCE_ASSET)
        self.git("commit", "-qm", "Update lab image")
        output = self.directory / "release"
        with self.assertRaisesRegex(ValueError, "missing or stale published image"):
            publish(self.repo, "HEAD", ["web/example"], output)
        self.assertFalse(output.exists())

    def test_cannot_replace_a_release(self) -> None:
        output = self.directory / "release"
        pin = publish(self.repo, "main", ["web/example"], output)
        with self.assertRaisesRegex(ValueError, "already exists"):
            publish(self.repo, "main", ["web/example"], output)
        self.assertEqual(digest((output / "catalog.json").read_bytes()), pin)


if __name__ == "__main__":
    unittest.main()
