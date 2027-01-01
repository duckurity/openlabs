#!/usr/bin/env python3
"""Exercise readiness routing and Docker lifecycle with a fixture service."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import uuid
from pathlib import Path
from urllib.request import urlopen

from ci_routing import compute_scope
from lab_readiness import check_lab, port_error


def test_config() -> None:
    config = {"services": {"fixture": {"ports": [{"target": 8080, "published": "9000"}]}}}
    assert port_error(config, 9000) is None
    assert port_error(config, None) is None
    assert "9001" in port_error(config, 9001)
    assert compute_scope(["labs/web/example/app/server.py"])["run_readiness"]
    assert compute_scope(["labs/web/example/lab.yml"])["run_readiness"]
    for path in ("labs/web/example/README.md", "labs/web/example/worksheet.pdf", "package.json"):
        assert not compute_scope([path])["run_readiness"], path


def test_lifecycle(*, healthy: bool) -> None:
    with tempfile.TemporaryDirectory(prefix="openlabs-readiness-") as directory:
        root = Path(directory)
        (root / "index.html").write_text("openlabs readiness fixture", encoding="utf-8")
        project = f"openlabs-ci-fixture-{uuid.uuid4().hex[:12]}"
        image = f"{project}:test"
        prefix = ["docker", "compose", "--project-name", project, "-f", "compose.yaml"]
        (root / "Dockerfile").write_text(
            "FROM python:3.12.14-alpine@sha256:4c47124a8391cb7a9f571164147d154777cf012a4ece5f86097130d7a4478111\n",
            encoding="utf-8",
        )
        (root / "lab.yml").write_text(
            "contract_version: 1\nname: fixture\ntrack: web\ndifficulty: easy\n"
            "description: CI readiness fixture\nstatus: supported\ntechniques: []\n"
            f"flag_hash: {'0' * 64}\n",
            encoding="utf-8",
        )
        check = ["CMD", "wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080"]
        if not healthy:
            check = ["CMD", "false"]
        config = {
            "services": {
                "fixture": {
                    "image": image,
                    "build": ".",
                    "command": ["python", "-m", "http.server", "8080", "--directory", "/fixture"],
                    "ports": [{"target": 8080, "host_ip": "127.0.0.1"}],
                    "volumes": ["./index.html:/fixture/index.html:ro"],
                    "healthcheck": {"test": check, "interval": "1s", "timeout": "1s", "retries": 3},
                },
            },
        }
        (root / "compose.yaml").write_text(json.dumps(config), encoding="utf-8")

        def compose(*args: str, check: bool = True) -> subprocess.CompletedProcess:
            return subprocess.run(
                [*prefix, *args], cwd=root, check=check, capture_output=True, text=True, timeout=120,
            )

        try:
            assert not (errors := check_lab(root, build=True, refresh=False)), errors
            result = compose("up", "--wait", "--wait-timeout", "20", check=False)
            if healthy:
                assert result.returncode == 0, result.stderr
                address = compose("port", "fixture", "8080").stdout.strip()
                assert address.startswith("127.0.0.1:"), address
                with urlopen(f"http://{address}/", timeout=5) as response:
                    assert response.read() == b"openlabs readiness fixture"
            else:
                assert result.returncode != 0 and "unhealthy" in result.stderr, result.stderr
        finally:
            compose("down", "--volumes", "--remove-orphans", "--rmi", "all")
            assert not compose("ps", "--all", "--quiet").stdout.strip()
            networks = subprocess.check_output(
                ["docker", "network", "ls", "--quiet", "--filter", f"label=com.docker.compose.project={project}"],
                text=True, timeout=30,
            )
            assert not networks.strip()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", action="store_true")
    options = parser.parse_args()
    test_config()
    if options.docker:
        test_lifecycle(healthy=True)
        test_lifecycle(healthy=False)
    print("Lab readiness checks passed.")
