#!/usr/bin/env python3
"""Verify the public catalog generator renders every lab from lab.yml metadata.

Freshness of the committed listings belongs to sync_generated.py, which runs
strictly on main.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from catalog_public import build_public_catalog  # noqa: E402
from sync_catalog_public import expected_outputs, load_chip_snippets  # noqa: E402
from validate import discover_labs  # noqa: E402


def main() -> int:
    catalog = build_public_catalog()
    outputs = expected_outputs(catalog, load_chip_snippets(REPO_ROOT / "README.md"))
    failures: list[str] = []

    total = catalog["supported_count"] + catalog["experimental_count"]
    labs = discover_labs()
    if total != len(labs):
        failures.append(f"catalog counts {total} labs, lab.yml discovery finds {len(labs)}")
    for lab in labs:
        rel = lab.relative_to(REPO_ROOT).as_posix()
        if f"]({rel})" not in outputs["readme_block"]:
            failures.append(f"README listing misses {rel}")
    for name in ("readme_block", "readme_badges", "site_index", "wiki_block"):
        if f"{catalog['experimental_count']} experimental" not in outputs[name]:
            failures.append(f"{name} misses the experimental count")
    if json.loads(outputs["json"])["experimental_count"] != catalog["experimental_count"]:
        failures.append("catalog JSON misses the experimental count")

    if failures:
        for line in failures:
            print(line, file=sys.stderr)
        return 1
    print(f"catalog public generator ok: {len(labs)} labs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
