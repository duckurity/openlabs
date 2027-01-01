#!/usr/bin/env python3
"""Sanity-check CI routing fixtures against the production router."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

from ci_routing import (  # noqa: E402
    FILTERS,
    JOB_SCOPES,
    changed_paths,
    compute_scope,
    gate_results,
)

FIXTURE = SCRIPTS / "fixtures" / "ci_routing_matrix.json"
REQUIRED_KEYS = frozenset(
    {
        "run_validate",
        "run_security",
        "run_content",
        "run_pdf",
        "run_reference",
        "run_site",
        "run_cli",
        "run_compose",
    }
)
CONTRACT_PATHS = (
    "scripts/test_contract.py",
    "scripts/test_track_registry.py",
    "scripts/tracks.py",
    "scripts/test_m2.py",
    "scripts/openlabs_contract.py",
    "lib/tracks.ts",
    "source.config.ts",
    ".github/ISSUE_TEMPLATE/lab-idea.yml",
    "contracts/lab.schema.json",
    "contracts/tracks.json",
    "contracts/diagnostics.json",
    "contracts/cli-v1.md",
)
TIER1_REFERENCE_PATHS = (
    "openlabs",
    "scripts/openlabs_cli/lab_verify.py",
    "scripts/run_m2_tier1_lifecycle.py",
    "scripts/prove_reference_lab.py",
    "scripts/diagnostic_registry.py",
    "labs/web/duck-cross/README.md",
)


def check_structure(data: dict) -> int:
    failures = 0
    if data.get("required_check") != "CI required":
        print("required_check must be 'CI required'", file=sys.stderr)
        failures += 1
    for case in data.get("examples", []):
        if case.get("labs_workflow_triggers") is False:
            continue
        missing = REQUIRED_KEYS - case.keys()
        if missing:
            failures += 1
            print(f"{case.get('change')}: missing keys {sorted(missing)}")
    return failures


def check_routing_examples(data: dict) -> int:
    failures = 0
    routed = 0
    for case in data.get("examples", []):
        if case.get("labs_workflow_triggers") is False:
            continue
        changed = case.get("changed_files")
        if not changed:
            continue
        scope = compute_scope(changed)
        routed += 1
        for key in REQUIRED_KEYS:
            expected = case.get(key)
            actual = scope.get(key)
            if expected is not actual:
                failures += 1
                print(
                    f"{case.get('change')}: {key} expected {expected}, got {actual} "
                    f"(files={changed})"
                )
    if routed == 0:
        print("routing examples: no changed_files cases to verify", file=sys.stderr)
        failures += 1
    return failures


def check_contract_paths_in_filters(filters: dict) -> int:
    from ci_routing import path_matches_pattern

    patterns = filters.get("lab_scripts", ())
    failures = 0
    for path in CONTRACT_PATHS:
        if not any(path_matches_pattern(path, pattern) for pattern in patterns):
            failures += 1
            print(f"lab_scripts filter missing contract path coverage for {path}")
    return failures


def check_tier1_reference_paths(filters: dict) -> int:
    from ci_routing import path_matches_pattern

    patterns = filters.get("reference", ())
    failures = 0
    for path in TIER1_REFERENCE_PATHS:
        if not any(path_matches_pattern(path, pattern) for pattern in patterns):
            failures += 1
            print(f"reference filter missing tier1 path coverage for {path}")
    return failures


def check_gate() -> None:
    selected = dict.fromkeys(compute_scope([]), "false")
    selected["run_site"] = "true"
    needs = {job: {"result": "skipped"} for job in JOB_SCOPES}
    needs.update({
        "detect-changes": {"result": "success", "outputs": selected},
        "generated-files": {"result": "success"},
        "site": {"result": "success"},
    })
    assert gate_results(needs, "pull_request")[1]
    for result in ("skipped", "failure", "cancelled"):
        needs["site"]["result"] = result
        assert not gate_results(needs, "pull_request")[1], result
    needs["site"]["result"] = "skipped"
    selected.pop("run_site")
    assert not gate_results(needs, "pull_request")[1]
    selected["run_site"] = "false"
    assert gate_results(needs, "pull_request")[1]
    needs["generated-files"]["result"] = "skipped"
    assert not gate_results(needs, "pull_request")[1]
    needs["generated-files"]["result"] = "success"
    selected["run_readiness"] = "true"
    assert not gate_results(needs, "pull_request")[1]
    needs["lab-readiness"]["result"] = "success"
    assert gate_results(needs, "pull_request")[1]
    selected["run_dependency_review"] = "true"
    assert not gate_results(needs, "pull_request")[1]
    needs["dependency-review"]["result"] = "success"
    assert gate_results(needs, "pull_request")[1]
    needs["detect-changes"]["result"] = "failure"
    assert not gate_results(needs, "pull_request")[1]


def check_changed_paths() -> None:
    with tempfile.TemporaryDirectory() as directory:
        repo = Path(directory)

        def git(*args: str) -> None:
            subprocess.run(["git", "-C", directory, *args], check=True, stdout=subprocess.DEVNULL)

        git("init", "--quiet")
        git("config", "user.name", "CI fixture")
        git("config", "user.email", "ci@example.com")
        (repo / "app").mkdir()
        (repo / "app/page.tsx").write_text("site", encoding="utf-8")
        (repo / "pnpm-lock.yaml").write_text("lockfile", encoding="utf-8")
        git("add", ".")
        git("commit", "--quiet", "-m", "base")
        git("mv", "app/page.tsx", "old-page.txt")
        git("rm", "pnpm-lock.yaml")
        git("commit", "--quiet", "-m", "change")
        paths = changed_paths("HEAD^1", cwd=repo)
        assert set(paths) == {"app/page.tsx", "old-page.txt", "pnpm-lock.yaml"}
        assert compute_scope(paths)["run_site"]
        try:
            changed_paths("missing-base", cwd=repo)
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("Missing diff base did not fail")


def main() -> int:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    failures = check_structure(data)
    failures += check_contract_paths_in_filters(FILTERS)
    failures += check_tier1_reference_paths(FILTERS)
    failures += check_routing_examples(data)
    check_gate()
    check_changed_paths()
    if failures:
        print(f"failed {failures} routing checks")
        return 1
    count = len(data.get("examples", []))
    print(f"passed {count} routing examples and merge gate invariants")
    return 0


if __name__ == "__main__":
    sys.exit(main())
