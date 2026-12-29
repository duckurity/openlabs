#!/usr/bin/env python3
"""Regenerate or check every shared file derived from the lab catalog.

Lab pull requests do not commit these files. `brand.yml` regenerates them
after a merge and opens one refresh pull request, so open lab branches never
edit the same generated lines.

    python3 scripts/sync_generated.py --write
    python3 scripts/sync_generated.py --check

`labs.yml` runs `--write` on pull requests, which proves the generators
accept the new lab. It runs `--check` on `main` and on the refresh pull
request, where the committed files must match `lab.yml`.

Exit codes:
    0  every step passed
    1  a generator failed, or --check found stale output
    2  usage error
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"


@dataclass(frozen=True)
class Step:
    script: str
    write_args: tuple[str, ...]
    check_args: tuple[str, ...]


def wiki_step(script: str, page: str) -> Step:
    return Step(script, ("--write-wiki", page), ("--check", "--wiki", page))


# Order matters: the site text files include the catalog block that
# sync_catalog_public.py writes into content/labs/index.mdx.
STEPS = (
    Step("sync_catalog_public.py", ("--write",), ("--check",)),
    Step("sync_site_content.py", (), ("--check",)),
    wiki_step("lab_triage_inventory.py", "wiki/Lab-Triage-Inventory.md"),
    wiki_step("baseline_report.py", "wiki/M0-Baseline-Evidence.md"),
    wiki_step("m2_release_report.py", "wiki/M2-Release-Evidence.md"),
)


def run_script(argv: list[str]) -> int:
    # Hermetic output depends on the repository alone, not on GitHub API access.
    env = {**os.environ, "OPENLABS_SYNC_HERMETIC": "1"}
    return subprocess.run(
        [sys.executable, str(SCRIPTS / argv[0]), *argv[1:]],
        cwd=REPO_ROOT,
        env=env,
    ).returncode


def run_steps(*, write: bool, run: Callable[[list[str]], int] = run_script) -> list[str]:
    """Run every step, even after a failure, and return the scripts that failed."""
    failed: list[str] = []
    for step in STEPS:
        args = step.write_args if write else step.check_args
        if run([step.script, *args]) != 0:
            failed.append(step.script)
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="regenerate shared files")
    group.add_argument("--check", action="store_true", help="fail if shared files are stale")
    args = parser.parse_args()

    failed = run_steps(write=args.write)
    if failed:
        print(f"generated files: failed {', '.join(failed)}", file=sys.stderr)
        if args.check:
            print("run: python3 scripts/sync_generated.py --write", file=sys.stderr)
        return 1
    print(f"generated files: {'written' if args.write else 'up to date'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
