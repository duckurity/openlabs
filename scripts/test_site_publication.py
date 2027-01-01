#!/usr/bin/env python3
"""Test publication checks and scoped dependency review with local fixtures."""

from __future__ import annotations

import json
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ci_routing import compute_scope
from review_dependencies import review
from verify_site_publication import BUILD_MARKER, verify_export, verify_live


class FixtureHandler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.headers.get("User-Agent") != "OpenLabs-Pages-Smoke/1.0":
            self.send_error(403, "Expected the OpenLabs smoke check user agent")
            return
        super().do_GET()

    def log_message(self, *_args: object) -> None:
        pass


def test_publication() -> None:
    with tempfile.TemporaryDirectory() as directory:
        out = Path(directory)
        (out / "index.html").write_text("<html>Home</html>", encoding="utf-8")
        (out / "labs").mkdir()
        (out / "labs" / "index.html").write_text("<html>Labs</html>", encoding="utf-8")
        lab_page = out / "labs" / "fixture"
        lab_page.mkdir()
        (lab_page / "index.html").write_text("<html>Fixture</html>", encoding="utf-8")
        (out / "shapes").mkdir()
        shape = out / "shapes" / "fixture.svg"
        shape.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        (out / "sitemap.xml").write_text(
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            '<url><loc>https://example.test/labs/fixture</loc></url></urlset>',
            encoding="utf-8",
        )
        assert verify_export(out, {"fixture"}) == []
        assert "Missing catalog URL in sitemap: /labs/missing" in verify_export(out, {"missing"})
        shape.unlink()
        assert "Missing lab shape: fixture" in verify_export(out, {"fixture"})
        shape.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")

        with ThreadingHTTPServer(("127.0.0.1", 0), partial(FixtureHandler, directory=directory)) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                (out / BUILD_MARKER).write_text(json.dumps({"commit": "old"}), encoding="utf-8")
                try:
                    verify_live(base, "new", "fixture")
                except ValueError as exc:
                    assert BUILD_MARKER in str(exc)
                else:
                    raise AssertionError("A stale deployment passed")
                (out / BUILD_MARKER).write_text(json.dumps({"commit": "new"}), encoding="utf-8")
                verify_live(base, "new", "fixture")
            finally:
                server.shutdown()
                thread.join()


def test_dependency_review() -> None:
    add = {
        "change_type": "added",
        "manifest": "pnpm-lock.yaml",
        "name": "fixture",
        "version": "1.0.0",
        "vulnerabilities": [{"severity": "high", "advisory_ghsa_id": "GHSA-fixture"}],
    }
    assert review([add])[1]
    assert review([{**add, "manifest": ".github/workflows/site.yml"}])[1]
    assert review([{**add, "manifest": "labs/web/fixture/pnpm-lock.yaml"}]) == ([], False)
    assert review([{**add, "change_type": "removed"}]) == ([], False)
    warned, blocked = review([{**add, "vulnerabilities": [{"severity": "low", "advisory_ghsa_id": "GHSA-low"}]}])
    assert warned and not blocked
    assert compute_scope(["pnpm-lock.yaml"])["run_dependency_review"]
    assert not compute_scope(["labs/web/fixture/pnpm-lock.yaml"])["run_dependency_review"]


if __name__ == "__main__":
    test_publication()
    test_dependency_review()
    print("Publication and dependency review fixtures passed.")
