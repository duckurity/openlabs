#!/usr/bin/env python3
"""Regenerate or check every shared file derived from the lab catalog.

Lab pull requests do not commit these files. `brand.yml` regenerates them
after a merge and opens one refresh pull request, so open lab branches never
edit the same generated lines.

    python3 scripts/sync_generated.py --write
    python3 scripts/sync_generated.py --check
    python3 scripts/sync_generated.py --submitted upstream/main

`labs.yml` runs `--submitted` on pull requests, before any generator can repair
the files, and `--check` on the refresh pull request, where the committed files
must match `lab.yml`. Pull requests and `main` also run `--write`, which proves
the generators accept every lab.

Exit codes:
    0  every step passed
    1  a generator failed, --check found stale output, or --submitted found
       a missing lab page or a shared file in a lab pull request
    2  usage error, or git could not compare with the base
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

# Only the refresh pull request commits these after a lab changes. Lab pages
# (content/labs/<lab>.mdx) are not shared, so each lab pull request adds its own.
SHARED_FILES = frozenset(
    {
        ".github/assets/badges/labs-experimental-dark.svg",
        ".github/assets/badges/labs-experimental-light.svg",
        ".github/assets/badges/labs-supported-dark.svg",
        ".github/assets/badges/labs-supported-light.svg",
        "README.md",
        "content/labs/index.mdx",
        "public/llms-full.txt",
        "public/llms.txt",
        "scripts/generated/catalog-public.json",
        "wiki/Home.md",
        "wiki/Lab-Triage-Inventory.md",
        "wiki/M0-Baseline-Evidence.md",
        "wiki/M2-Release-Evidence.md",
    }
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


def git_paths(repo: Path, *args: str) -> set[str]:
    result = subprocess.run(["git", *args, "-z"], cwd=repo, check=True, stdout=subprocess.PIPE)
    return set(result.stdout.decode("utf-8").split("\0")) - {""}


def lab_dir(path: str) -> str | None:
    """Return labs/<track>/<lab> for a path inside a lab, or None."""
    parts = path.split("/")
    if len(parts) < 4 or parts[0] != "labs" or "_template" in parts[1:3]:
        return None
    return "/".join(parts[:3])


def submitted_problems(base: str, repo: Path = REPO_ROOT) -> list[str]:
    """Check the committed files, comparing only what HEAD changed since `base`.

    The comparison starts at the merge base, so updates merged from main do not
    count as changes.
    """
    diff = ("diff", "--name-only", "--no-renames")
    changed = git_paths(repo, *diff, f"{base}...HEAD")
    added = git_paths(repo, *diff, "--diff-filter=A", f"{base}...HEAD")
    committed = git_paths(repo, "ls-tree", "-r", "--name-only", "HEAD")

    problems: list[str] = []
    for path in sorted(committed):
        lab = lab_dir(path)
        if lab is None or path != f"{lab}/lab.yml":
            continue
        page = f"content/labs/{lab.rsplit('/', 1)[1]}.mdx"
        # A page this branch deleted is in `changed` but not in `committed`.
        if page not in committed and (path in added or page in changed):
            problems.append(f"{page}: missing, but {lab} needs its page")
    if any(lab_dir(path) for path in changed):
        problems += [
            f"{path}: shared generated file, leave it out of lab pull requests"
            for path in sorted(changed & SHARED_FILES)
        ]
    return problems


def check_submitted(base: str) -> int:
    try:
        problems = submitted_problems(base)
    except subprocess.CalledProcessError as exc:
        print(f"submitted files: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print("see Generated files in CONTRIBUTING.md", file=sys.stderr)
        return 1
    print("submitted files: ok")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="regenerate shared files")
    group.add_argument("--check", action="store_true", help="fail if shared files are stale")
    group.add_argument(
        "--submitted",
        metavar="BASE",
        help="fail if the commits since BASE omit a lab page or edit shared files in a lab change",
    )
    args = parser.parse_args()
    if args.submitted is not None:
        return check_submitted(args.submitted)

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
