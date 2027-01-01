"""Check Compose configuration and image availability without starting lab services."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
from pathlib import Path

from ci_routing import changed_paths, runtime_lab
from lab_inventory import (
    LabRecord,
    build_inventory_report,
    discover_catalog,
    format_github_step_summary,
    lab_status,
)
from openlabs_cli.lab_discovery import compose_path
from openlabs_contract import load_lab_metadata
from validate import REPO_ROOT, compose_check_env


def port_error(config: dict, expected: int | None) -> str | None:
    if expected is None:
        return None
    published = {
        str(port["published"])
        for service in config["services"].values()
        for port in service.get("ports", [])
        if "published" in port
    }
    if str(expected) not in published:
        return f"Compose does not publish the host port declared in lab.yml ({expected})"
    return None


def check_lab(lab: Path, *, build: bool, refresh: bool) -> list[str]:
    compose = compose_path(lab)
    if compose is None:
        return ["missing Compose file"]
    prefix = ["docker", "compose", "-f", compose.name]
    env = compose_check_env(lab)

    def run(*args: str, capture: bool = False) -> subprocess.CompletedProcess:
        return subprocess.run(
            [*prefix, *args], cwd=lab, env=env, check=True, timeout=240,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    try:
        config = json.loads(run("config", "--format", "json", capture=True).stdout)
        metadata = load_lab_metadata(lab / "lab.yml").record
        if metadata is None:
            return ["invalid lab.yml"]
        if error := port_error(config, metadata.port):
            return [error]
        if refresh:
            run("pull", "--ignore-buildable")
        if build:
            build_args = ("build", "--pull") if refresh else ("build",)
            run(*build_args)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        return [f"`{shlex.join(exc.cmd)}` failed. Run it from this lab directory to reproduce."]
    except (KeyError, ValueError):
        return ["Compose did not return a valid service configuration"]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--base", help="check labs with runtime changes since this commit")
    selection.add_argument("--all", action="store_true", help="check the full lab inventory")
    parser.add_argument("--build", action="store_true", help="build the selected lab images")
    parser.add_argument("--refresh", action="store_true", help="pull image-only services and fresh build bases")
    args = parser.parse_args()
    subprocess.run(["docker", "compose", "version"], check=True)
    labs, _ = discover_catalog()
    if args.base is not None:
        changed = {runtime_lab(path) for path in changed_paths(args.base)}
        labs = [lab for lab in labs if lab.relative_to(REPO_ROOT) in changed]
    elif not labs:
        parser.error("no catalogued labs found")

    records = []
    for lab in labs:
        path = lab.relative_to(REPO_ROOT).as_posix()
        errors = check_lab(lab, build=args.build, refresh=args.refresh)
        status = lab_status(lab)
        records.append(LabRecord(path, lab.name, status, not errors, errors))
        print(f"{path} ({status}): {'; '.join(errors) if errors else 'passed'}", flush=True)
    print(f"Checked {len(records)} catalogued labs.")

    report = build_inventory_report(records, selection="all", uncatalogued=[], tool="lab readiness")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write(f"Checked **{len(records)}** catalogued labs.\n\n")
            output.write(format_github_step_summary(report))
    return int(bool(report["blocking"]))


if __name__ == "__main__":
    raise SystemExit(main())
