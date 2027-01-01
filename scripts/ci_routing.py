"""Route CI jobs from the checked-out diff and verify applicable job results."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path, PurePosixPath

from review_dependencies import in_review_scope

FILTERS = {
    "labs": (
        "labs/**",
    ),
    "lab_scripts": (
        "scripts/validate.py",
        "scripts/validate_issue_forms.py",
        "scripts/lab_*.py",
        "scripts/catalog_public.py",
        "scripts/sync_catalog_public.py",
        "scripts/score_lab.py",
        "scripts/prove_reference_lab.py",
        "scripts/openlabs_contract.py",
        "scripts/contract_schema.py",
        "scripts/tracks.py",
        "scripts/check.py",
        "scripts/sync_site_content.py",
        "scripts/make_lab_pdf.py",
        "scripts/make_shapes.py",
        "scripts/test_openlabs_contract.py",
        "scripts/test_contract.py",
        "scripts/test_contract_schema.py",
        "scripts/test_track_registry.py",
        "scripts/test_diagnostic_registry.py",
        "scripts/test_cli_contract_fixtures.py",
        "scripts/cli_contract.py",
        "scripts/openlabs_cli/**",
        "openlabs",
        "scripts/test_openlabs_cli.py",
        "scripts/test_openlabs_issue.py",
        "scripts/test_openlabs_lab_discovery.py",
        "scripts/test_openlabs_environment.py",
        "scripts/test_openlabs_doctor.py",
        "scripts/test_openlabs_state.py",
        "scripts/test_openlabs_namespace.py",
        "scripts/test_openlabs_port.py",
        "scripts/test_openlabs_lab_setup.py",
        "scripts/test_openlabs_lifecycle.py",
        "scripts/test_openlabs_reset_safety.py",
        "scripts/test_openlabs_verify.py",
        "scripts/test_m2.py",
        "scripts/test_run_m2_tier1_lifecycle.py",
        "scripts/evidence_artifact.py",
        "scripts/run_m2_tier1_lifecycle.py",
        "scripts/diagnostic_registry.py",
        "contracts/cli-v1.md",
        "contracts/**",
        "scripts/test_validate*.py",
        "scripts/test_status*.py",
        "scripts/test_lab_triage*.py",
        "scripts/test_sync_catalog*.py",
        "scripts/test_baseline_report.py",
        "scripts/sync_generated.py",
        "scripts/test_sync_generated.py",
        "CONTRIBUTING.md",
        "scripts/m2_release_report.py",
        "scripts/test_m2_release_report.py",
        ".github/workflows/brand.yml",
        "scripts/ci_routing.py",
        "scripts/baseline_report.py",
        "scripts/fixtures/**",
        "lib/tracks.ts",
        "source.config.ts",
        ".github/ISSUE_TEMPLATE/lab-idea.yml",
    ),
    "workflow": (
        ".github/workflows/labs.yml",
        "scripts/ci_routing.py",
    ),
    "security_scripts": (
        "scripts/score_lab.py",
        "scripts/validate.py",
        "scripts/openlabs_contract.py",
        "scripts/check.py",
        ".gitleaks.toml",
    ),
    "reference": (
        "openlabs",
        "scripts/openlabs_cli/**",
        "scripts/run_m2_tier1_lifecycle.py",
        "scripts/prove_reference_lab.py",
        "scripts/diagnostic_registry.py",
        "labs/web/duck-cross/**",
    ),
    "content": (
        "content/**",
        "contentbit.config.ts",
        "contentbit.seo.config.ts",
        "package.json",
        "pnpm-lock.yaml",
        "scripts/sync_site_content.py",
        "scripts/sync_catalog_public.py",
        "scripts/sync_generated.py",
        "scripts/openlabs_contract.py",
        "scripts/contract_schema.py",
        "contracts/tracks.json",
        "lib/tracks.ts",
        "source.config.ts",
    ),
    "pdf": (
        "labs/**/README.md",
        "labs/**/lab.yml",
        "labs/**/*.pdf",
        "scripts/make_lab_pdf.py",
        "scripts/tracks.py",
        "contracts/tracks.json",
        "templates/labsheet.cls",
    ),
    "compose": (
        "labs/**/docker-compose.y*ml",
        "labs/**/compose.y*ml",
        "scripts/validate.py",
    ),
    "cli": (
        "openlabs",
        "scripts/openlabs_cli/**",
        "scripts/test_openlabs_*.py",
        "scripts/test_m2*.py",
        "scripts/test_run_m2_tier1_lifecycle.py",
        "scripts/test_cli_contract_fixtures.py",
        "scripts/test_diagnostic_registry.py",
        "scripts/cli_contract.py",
        "scripts/openlabs_contract.py",
        "scripts/diagnostic_registry.py",
        "scripts/run_m2_tier1_lifecycle.py",
        "scripts/evidence_artifact.py",
        "scripts/lab_*.py",
        "scripts/fixtures/**",
        "contracts/**",
        "wiki/OpenLabs-CLI.md",
        "wiki/M2-Release-Evidence.md",
        "scripts/m2_release_report.py",
        "scripts/test_m2_release_report.py",
        "scripts/check.py",
        "scripts/tracks.py",
        "scripts/contract_schema.py",
        "CONTRIBUTING.md",
        "wiki/M2-*.md",
    ),
    "site": (
        "app/**",
        "components/**",
        "content/**",
        "hooks/**",
        "lib/**",
        "public/**",
        # The site renders each lab’s validation and score from its source tree.
        "labs/**",
        "scripts/sync_site_content.py",
        "scripts/prepare_site.py",
        "scripts/site_catalog_input.py",
        "scripts/make_og_images.py",
        "scripts/verify_site_publication.py",
        "scripts/test_site_publication.py",
        "scripts/make_shapes.py",
        "package.json",
        "pnpm-lock.yaml",
        "next.config.ts",
        "source.config.ts",
        ".github/workflows/site.yml",
        ".github/workflows/site-build.yml",
        ".npmrc",
        "tsconfig.json",
        "postcss.config.mjs",
        "requirements-dev.txt",
        "contracts/**",
        "scripts/openlabs_contract.py",
        "scripts/contract_schema.py",
        "scripts/catalog_public.py",
        "scripts/tracks.py",
        "scripts/validate.py",
        "scripts/sync_catalog_public.py",
        "scripts/ci_routing.py",
        ".github/assets/fonts/**",
        "scripts/lab_inventory.py",
        "scripts/fixtures/lab_creator_github.json",
        "scripts/score_lab.py",
    ),
}

JOB_SCOPES = {
    "validate": "run_validate",
    "reference-lab": "run_reference",
    "security": "run_security",
    "content": "run_content",
    "pdf": "run_pdf",
    "cli": "run_cli",
    "site": "run_site",
    "lab-readiness": "run_readiness",
    "dependency-review": "run_dependency_review",
}


@lru_cache
def path_pattern(pattern: str) -> re.Pattern[str]:
    parts = {
        "**/": "(?:.*/)?",
        "**": ".*",
        "*": "[^/]*",
        "?": "[^/]",
    }
    return re.compile("".join(
        parts.get(part, re.escape(part))
        for part in re.findall(r"\*\*/|\*\*|\*|\?|.", pattern)
    ))


def path_matches_pattern(path: str, pattern: str) -> bool:
    return path_pattern(pattern).fullmatch(path) is not None


def runtime_lab(path: str) -> PurePosixPath | None:
    parts = PurePosixPath(path).parts
    if len(parts) < 4 or parts[0] != "labs" or any(part.startswith((".", "_")) for part in parts[1:3]):
        return None
    if len(parts) == 4 and (parts[3] == "README.md" or parts[3].endswith(".pdf")):
        return None
    return PurePosixPath(*parts[:3])


def compute_scope(changed_files: list[str]) -> dict[str, bool]:
    matching = {
        name for name, patterns in FILTERS.items()
        if any(path_matches_pattern(path, pattern) for path in changed_files for pattern in patterns)
    }
    # Workflow edits exercise the static gates. The reference lifecycle follows its inputs.
    workflow = "workflow" in matching
    return {
        "run_validate": workflow or bool(matching & {"labs", "lab_scripts"}),
        "run_compose": workflow or bool(matching & {"labs", "compose"}),
        "run_reference": bool(matching & {"reference"}),
        "run_security": workflow or bool(matching & {"labs", "security_scripts"}),
        "run_content": workflow or "content" in matching,
        "run_pdf": workflow or "pdf" in matching,
        "run_cli": workflow or "cli" in matching,
        "run_site": workflow or "site" in matching,
        "run_dependency_review": any(
            in_review_scope(path) or path == "scripts/review_dependencies.py"
            for path in changed_files
        ),
        "run_readiness": workflow or any(
            runtime_lab(path) is not None
            or path in {
                ".github/workflows/lab-inventory.yml",
                "scripts/lab_readiness.py",
                "scripts/test_lab_readiness.py",
            }
            for path in changed_files
        ),
    }


def changed_paths(base: str, *, cwd: Path | None = None) -> list[str]:
    # Treat renames as a deletion and an addition so both owners get coverage.
    paths = subprocess.check_output(
        ["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD", "--"], cwd=cwd
    )
    return [os.fsdecode(path) for path in paths.split(b"\0") if path]


def gate_results(needs: dict, event: str) -> tuple[list[str], bool]:
    scope = needs["detect-changes"]
    pull_request = event == "pull_request"
    outputs = scope["outputs"]
    selected_jobs = {
        "detect-changes": "true",
        "generated-files": "true" if pull_request else "false",
        **{job: outputs.get(key) for job, key in JOB_SCOPES.items()},
    }
    if not pull_request:
        selected_jobs["site"] = "false"
        selected_jobs["lab-readiness"] = "false"
        selected_jobs["dependency-review"] = "false"

    compose_scope = outputs.get("run_compose")
    passed = compose_scope in {"true", "false"}
    rows = [f"| Compose scope | {compose_scope or 'missing'} | See Validate labs |"]
    for job, selected in selected_jobs.items():
        result = needs[job]["result"]
        expected = {"true": "success", "false": "skipped"}.get(selected)
        if result != expected:
            passed = False
        rows.append(f"| {job} | {selected or 'missing'} | {result} |")
    return rows, passed


def write_summary(lines: list[str]) -> None:
    print("\n".join(lines))
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scope = commands.add_parser("scope")
    scope_input = scope.add_mutually_exclusive_group(required=True)
    scope_input.add_argument("--base")
    scope_input.add_argument("--full", action="store_true")
    commands.add_parser("gate")
    args = parser.parse_args()

    if args.command == "gate":
        rows, passed = gate_results(json.loads(os.environ["CI_NEEDS"]), os.environ["EVENT"])
        write_summary(["## CI required", "", "| Job | In scope | Result |", "| --- | --- | --- |", *rows])
        return 0 if passed else 1

    if args.full:
        selected = dict.fromkeys(compute_scope([]), True)
    else:
        selected = compute_scope(changed_paths(args.base))
    lines = [f"{key}={str(value).lower()}" for key, value in selected.items()]
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write("\n".join(lines) + "\n")
    write_summary(["## Change scope", "", f"Base: `{args.base or 'full run'}`", "",
                   *(f"- `{line}`" for line in lines)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
