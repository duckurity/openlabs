"""Prepare site content from the current checkout or a pinned local release."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import make_shapes
import sync_site_content
from catalog_public import build_public_catalog
from site_catalog_input import STATE_PATH, import_catalog, restore_site_inputs
from sync_catalog_public import patch_site_index

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    source = os.environ.get("OPENLABS_SITE_CATALOG")
    expected = os.environ.get("OPENLABS_SITE_CATALOG_SHA256")
    if source or expected:
        if not source or not expected:
            print("site catalog requires OPENLABS_SITE_CATALOG and OPENLABS_SITE_CATALOG_SHA256", file=sys.stderr)
            return 1
        try:
            count = import_catalog(ROOT, Path(source), expected)
        except (OSError, ValueError) as exc:
            print(f"site catalog: {exc}", file=sys.stderr)
            return 1
        sync_site_content.build_llms()
        print(f"imported {count} labs from pinned site catalog")
        return 0

    if (ROOT / STATE_PATH).is_file():
        if not (ROOT / "labs").is_dir():
            print("restore the lab checkout before switching the site to checkout input", file=sys.stderr)
            return 1
        patch_site_index(build_public_catalog())
        restore_site_inputs(ROOT)
    result = sync_site_content.main()
    return result or make_shapes.main()


if __name__ == "__main__":
    raise SystemExit(main())
