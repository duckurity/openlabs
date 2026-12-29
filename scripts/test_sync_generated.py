#!/usr/bin/env python3
"""Verify generated-file ownership: pull requests write, main checks, brand refreshes."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
REFRESH_BRANCH = "chore/brand-refresh-auto"

sys.path.insert(0, str(SCRIPTS))

from sync_generated import STEPS, run_steps  # noqa: E402


def test_steps_point_at_real_files() -> None:
    for step in STEPS:
        assert (SCRIPTS / step.script).is_file(), step.script
        for arg in (*step.write_args, *step.check_args):
            if not arg.startswith("--"):
                assert (REPO_ROOT / arg).is_file(), arg


def test_write_and_check_use_their_own_arguments() -> None:
    for write in (True, False):
        calls: list[list[str]] = []

        def record(argv: list[str]) -> int:
            calls.append(argv)
            return 0

        assert run_steps(write=write, run=record) == []
        assert [argv[0] for argv in calls] == [step.script for step in STEPS]
        assert all(("--check" in argv) is not write for argv in calls), calls


def test_failure_is_reported_and_later_steps_still_run() -> None:
    calls: list[str] = []

    def fail_first(argv: list[str]) -> int:
        calls.append(argv[0])
        return 1 if argv[0] == STEPS[0].script else 0

    assert run_steps(write=False, run=fail_first) == [STEPS[0].script]
    assert len(calls) == len(STEPS)


def test_labs_workflow_checks_only_main_and_the_refresh_branch() -> None:
    text = (WORKFLOWS / "labs.yml").read_text(encoding="utf-8")
    mode = (
        "GENERATED_MODE: ${{ github.event_name == 'pull_request' "
        f"&& github.head_ref != '{REFRESH_BRANCH}' && '--write' || '--check' }}}}"
    )
    assert mode in text
    # Validate labs and Content contracts both need the generated files.
    assert text.count('python3 scripts/sync_generated.py "$GENERATED_MODE"') == 2


def test_brand_workflow_refreshes_generated_files() -> None:
    text = (WORKFLOWS / "brand.yml").read_text(encoding="utf-8")
    assert "python3 scripts/sync_generated.py --write" in text
    assert f'branch="{REFRESH_BRANCH}"' in text
    # `gh pr view <branch>` also matches merged pull requests, which would stop
    # every refresh after the first one.
    assert "gh pr view" not in text
    assert "--state open" in text


def main() -> int:
    tests = [
        test_steps_point_at_real_files,
        test_write_and_check_use_their_own_arguments,
        test_failure_is_reported_and_later_steps_still_run,
        test_labs_workflow_checks_only_main_and_the_refresh_branch,
        test_brand_workflow_refreshes_generated_files,
    ]
    failures = 0
    for test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL {test.__name__}: {exc!r}", file=sys.stderr)
    if failures:
        print(f"sync generated: failed {failures} tests", file=sys.stderr)
        return 1
    print(f"sync generated: passed {len(tests)} tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
