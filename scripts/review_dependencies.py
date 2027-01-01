"""Report added dependencies for site and CI manifests from GitHub's compare API."""

from __future__ import annotations

import json
import os
import sys


def in_review_scope(path: str) -> bool:
    return path in {"package.json", "pnpm-lock.yaml", "requirements-dev.txt"} or path.startswith(
        (".github/workflows/", ".github/actions/")
    )


def review(changes: list[dict]) -> tuple[list[str], bool]:
    lines = []
    blocked = False
    for change in changes:
        if change["change_type"] != "added" or not in_review_scope(change["manifest"]):
            continue
        for advisory in change["vulnerabilities"]:
            severity = advisory["severity"].lower()
            blocked |= severity in {"high", "critical"}
            lines.append(
                f"- {change['manifest']}: {change['name']} {change['version']}, "
                f"{severity}, {advisory['advisory_ghsa_id']}"
            )
    return lines, blocked


def main() -> int:
    pages = json.load(sys.stdin)
    if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
        raise ValueError("Expected an array of dependency review pages.")
    findings, blocked = review([change for page in pages for change in page])
    report = "\n".join(["## Site and CI dependency review", "", *(
        findings or ["No known vulnerabilities were reported for added site or CI dependencies."]
    )])
    print(report)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as summary:
            summary.write(report + "\n")
    return int(blocked)


if __name__ == "__main__":
    raise SystemExit(main())
