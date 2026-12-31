#!/usr/bin/env python3
"""Verify generated-file ownership: lab pull requests, main, and the refresh pull request."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
REFRESH_BRANCH = "chore/brand-refresh-auto"

sys.path.insert(0, str(SCRIPTS))

from sync_generated import SHARED_FILES, STEPS, run_steps, submitted_problems  # noqa: E402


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


def git(repo: Path, *args: str) -> None:
    identity = ("-c", "user.name=test", "-c", "user.email=test@example.com")
    subprocess.run(
        ["git", *identity, "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def commit(repo: Path, files: dict[str, str | None]) -> None:
    """Write or, for None, delete each file, then commit."""
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "change")


def problems_for(
    files: dict[str, str | None], *, main_files: dict[str, str | None] | None = None
) -> list[str]:
    """Check a branch that commits `files`, merged with main the way GitHub does it."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        repo = Path(tmp)
        git(repo, "init", "-b", "main")
        commit(
            repo,
            {
                "README.md": "old\n",
                "labs/web/old/lab.yml": "name: old\n",
                "content/labs/old.mdx": "old\n",
            },
        )
        git(repo, "switch", "-c", "lab")
        commit(repo, files)
        if main_files:
            git(repo, "switch", "main")
            commit(repo, main_files)
            # The contributor merges the update, then GitHub merges the branch.
            git(repo, "switch", "lab")
            git(repo, "merge", "--no-edit", "main")
        git(repo, "switch", "main")
        git(repo, "merge", "--no-ff", "--no-edit", "lab")
        # Only committed files count, as in a pull request checkout.
        untracked = repo / "content/labs/new.mdx"
        untracked.parent.mkdir(parents=True, exist_ok=True)
        untracked.write_text("untracked\n", encoding="utf-8")
        return submitted_problems("HEAD^1", repo)


NEW_LAB = {"labs/web/new/lab.yml": "name: new\n", "labs/web/new/README.md": "brief\n"}
NEW_PAGE = {"content/labs/new.mdx": "page\n"}


def test_complete_lab_pull_request_passes() -> None:
    assert problems_for({**NEW_LAB, **NEW_PAGE}) == []


def test_lab_pull_request_without_its_page_fails() -> None:
    problems = problems_for(NEW_LAB)
    assert len(problems) == 1 and "content/labs/new.mdx" in problems[0], problems


def test_deleting_the_page_of_a_kept_lab_fails() -> None:
    problems = problems_for({"content/labs/old.mdx": None})
    assert len(problems) == 1 and "content/labs/old.mdx" in problems[0], problems
    assert problems_for({"content/labs/old.mdx": None, "labs/web/old/lab.yml": None}) == []


def test_lab_pull_request_editing_a_shared_file_fails() -> None:
    edits = {shared: "edited\n" for shared in SHARED_FILES}
    problems = problems_for({**NEW_LAB, **NEW_PAGE, **edits})
    assert [problem.split(":")[0] for problem in problems] == sorted(SHARED_FILES), problems


def test_shared_files_merged_from_main_are_not_the_branch_changes() -> None:
    main_files = {"README.md": "refreshed\n", "public/llms.txt": "refreshed\n"}
    assert problems_for({**NEW_LAB, **NEW_PAGE}, main_files=main_files) == []


def test_branch_behind_main_is_not_blamed_for_the_updates() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        repo = Path(tmp)
        git(repo, "init", "-b", "main")
        commit(repo, {"README.md": "old\n"})
        git(repo, "switch", "-c", "lab")
        commit(repo, {**NEW_LAB, **NEW_PAGE})
        git(repo, "switch", "main")
        commit(repo, {"README.md": "refreshed\n"})
        git(repo, "switch", "lab")
        assert submitted_problems("main", repo) == []


def test_shared_file_edits_outside_lab_pull_requests_pass() -> None:
    assert problems_for({"README.md": "new prose\n", "scripts/tool.py": "\n"}) == []
    assert problems_for({"README.md": "new prose\n", "labs/_template/lab.yml": "\n"}) == []


def test_shared_files_cover_the_generators_and_the_contributor_guide() -> None:
    guide = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    listed = guide.split("these files in a lab pull request:\n", 1)[1].split("After a merge", 1)[0]
    assert set(re.findall(r"`([^`]+)`", listed)) == SHARED_FILES
    for shared in SHARED_FILES:
        assert (REPO_ROOT / shared).is_file(), shared
    for step in STEPS:
        for arg in step.write_args:
            assert arg.startswith("--") or arg in SHARED_FILES, arg


def test_strict_check_rejects_a_stale_refresh() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        clone = Path(tmp) / "repo"
        git(REPO_ROOT, "clone", "--quiet", "--shared", str(REPO_ROOT), str(clone))

        def sync(mode: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, "scripts/sync_generated.py", mode],
                cwd=clone,
                capture_output=True,
                text=True,
            )

        assert sync("--write").returncode == 0
        # The site step rewrites its files while checking, so each pass has one stale file.
        for stale, script in (
            ("public/llms.txt", "sync_site_content.py"),
            ("wiki/M2-Release-Evidence.md", "m2_release_report.py"),
        ):
            with (clone / stale).open("a", encoding="utf-8", newline="\n") as page:
                page.write("stale\n")
            result = sync("--check")
            assert result.returncode == 1, stale
            assert f"generated files: failed {script}\n" in result.stderr, result.stderr


def workflow_job(text: str, job: str) -> str:
    """Return one job block from a workflow file."""
    body = text.split(f"\n  {job}:\n", 1)[1]
    lines = []
    for line in body.splitlines():
        if line.startswith("  ") and not line.startswith("   "):
            break
        lines.append(line)
    return "\n".join(lines)


def test_labs_workflow_requires_the_generated_files_job() -> None:
    text = (WORKFLOWS / "labs.yml").read_text(encoding="utf-8")
    job = workflow_job(text, "generated-files")
    # No dependency on path filters: a wiki-only refresh must still run it.
    assert "needs:" not in job
    assert "    if: github.event_name == 'pull_request'\n" in job
    assert f"github.head_ref == '{REFRESH_BRANCH}'" in job
    # A fork can use the same branch name, but not the same repository.
    assert "github.event.pull_request.head.repo.full_name == github.repository" in job
    assert (
        "if: env.REFRESH_PR != 'true'\n"
        "        run: python3 scripts/sync_generated.py --submitted HEAD^1"
    ) in job
    assert (
        "if: env.REFRESH_PR == 'true'\n"
        "        run: python3 scripts/sync_generated.py --check"
    ) in job
    required = workflow_job(text, "ci-required")
    # GitHub counts a skipped required check as passing, so this job never skips.
    assert "\n    if: always()\n" in required
    assert 'check "Detect change scope" "true" "$RESULT_SCOPE"' in required
    assert "continue-on-error" not in job
    assert "      - generated-files\n" in required
    assert "RUN_GENERATED: ${{ github.event_name == 'pull_request' }}" in required
    assert "RESULT_GENERATED: ${{ needs.generated-files.result }}" in required
    assert 'check "Generated files" "$RUN_GENERATED" "$RESULT_GENERATED"' in required


def test_labs_workflow_regenerates_before_validating() -> None:
    text = (WORKFLOWS / "labs.yml").read_text(encoding="utf-8")
    for job in ("validate", "content"):
        assert "python3 scripts/sync_generated.py --write" in workflow_job(text, job), job
    # main stays green between a lab merge and its refresh.
    assert text.count("sync_generated.py --check") == 1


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
        test_complete_lab_pull_request_passes,
        test_lab_pull_request_without_its_page_fails,
        test_deleting_the_page_of_a_kept_lab_fails,
        test_lab_pull_request_editing_a_shared_file_fails,
        test_shared_files_merged_from_main_are_not_the_branch_changes,
        test_branch_behind_main_is_not_blamed_for_the_updates,
        test_shared_file_edits_outside_lab_pull_requests_pass,
        test_shared_files_cover_the_generators_and_the_contributor_guide,
        test_strict_check_rejects_a_stale_refresh,
        test_labs_workflow_requires_the_generated_files_job,
        test_labs_workflow_regenerates_before_validating,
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
