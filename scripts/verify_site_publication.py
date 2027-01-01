"""Verify the Pages export and check the deployed revision."""

from __future__ import annotations

import argparse
import json
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.error import URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

from catalog_public import build_public_catalog

SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
IMAGE_NS = "{http://www.google.com/schemas/sitemap-image/1.1}"
BUILD_MARKER = "openlabs-build.json"


def sitemap_paths(xml: bytes) -> tuple[set[str], set[str]]:
    root = ET.fromstring(xml)
    pages = {unquote(urlsplit(node.text or "").path).rstrip("/") or "/"
             for node in root.findall(f"{SITEMAP_NS}url/{SITEMAP_NS}loc")}
    images = {unquote(urlsplit(node.text or "").path)
              for node in root.findall(f"{SITEMAP_NS}url/{IMAGE_NS}image/{IMAGE_NS}loc")}
    if not pages:
        raise ValueError("Sitemap has no page URLs.")
    return pages, images


def exported_page(out: Path, route: str) -> bool:
    if local_asset(out, f"{route.rstrip('/')}/index.html"):
        return True
    return route != "/" and local_asset(out, f"{route}.html")


def local_asset(out: Path, route: str) -> bool:
    path = (out / route.lstrip("/")).resolve()
    return path.is_relative_to(out.resolve()) and path.is_file() and path.stat().st_size > 0


def verify_export(out: Path, labs: set[str]) -> list[str]:
    pages, images = sitemap_paths((out / "sitemap.xml").read_bytes())
    expected = {f"/labs/{slug}" for slug in labs}
    actual = {route for route in pages if route.startswith("/labs/")}
    checks = (
        (expected - actual, "Missing catalog URL in sitemap"),
        (actual - expected, "Unexpected lab URL in sitemap"),
        ({route for route in pages | {"/", "/labs"} if not exported_page(out, route)}, "Missing exported page"),
        ({route for route in images if not local_asset(out, route)}, "Missing sitemap image"),
        ({slug for slug in labs if not local_asset(out, f"/shapes/{slug}.svg")}, "Missing lab shape"),
    )
    return [f"{message}: {item}" for items, message in checks for item in sorted(items)]


def fetch(base: str, path: str, commit: str) -> bytes:
    url = f"{base.rstrip('/')}/{path}?openlabs_build={commit}"
    request = Request(url, headers={
        "Cache-Control": "no-cache",
        "User-Agent": "OpenLabs-Pages-Smoke/1.0",
    })
    try:
        with urlopen(request, timeout=5) as response:
            body = response.read()
            if not body:
                raise ValueError("empty response")
            return body
    except (OSError, ValueError) as exc:
        raise ValueError(f"{url}: {exc}") from exc


def verify_live(base: str, commit: str, slug: str) -> None:
    marker_bytes = fetch(base, BUILD_MARKER, commit)
    try:
        marker = json.loads(marker_bytes)
    except ValueError as exc:
        raise ValueError(f"{base.rstrip('/')}/{BUILD_MARKER} did not return JSON.") from exc
    if not isinstance(marker, dict) or marker.get("commit") != commit:
        raise ValueError(f"{base.rstrip('/')}/{BUILD_MARKER} does not report {commit}.")
    route = f"/labs/{slug}"
    sitemap = fetch(base, "sitemap.xml", commit)
    try:
        pages, _ = sitemap_paths(sitemap)
    except (ValueError, ET.ParseError) as exc:
        raise ValueError(f"{base.rstrip('/')}/sitemap.xml: {exc}") from exc
    if route not in pages:
        raise ValueError(f"{base.rstrip('/')}/sitemap.xml is missing {route}.")
    for path in ("", route.lstrip("/")):
        if b"<html" not in fetch(base, path, commit).lower():
            raise ValueError(f"{base.rstrip('/')}/{path} did not return HTML.")
    asset = f"shapes/{slug}.svg"
    image = fetch(base, asset, commit)
    try:
        tag = ET.fromstring(image).tag
    except ET.ParseError as exc:
        raise ValueError(f"{base.rstrip('/')}/{asset} did not return valid XML.") from exc
    if tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError(f"{base.rstrip('/')}/{asset} did not return SVG.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--export", type=Path)
    target.add_argument("--live")
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    catalog = build_public_catalog()
    supported = [row["name"] for row in catalog["supported"]]
    labs = set(supported) | {row["name"] for row in catalog["experimental"]}
    if not supported:
        parser.error("No supported lab is available for publication checks.")

    if args.export:
        try:
            errors = verify_export(args.export, labs)
        except (OSError, ValueError, ET.ParseError) as exc:
            errors = [str(exc)]
        if errors:
            print("\n".join(errors))
            return 1
        (args.export / BUILD_MARKER).write_text(json.dumps({"commit": args.commit}) + "\n", encoding="utf-8")
        print(f"Verified the export for {len(labs)} catalogued labs.")
        return 0

    exit_code = 0
    for attempt in range(6):
        try:
            verify_live(args.live, args.commit, supported[0])
        except (ValueError, URLError, ET.ParseError) as exc:
            print(f"Attempt {attempt + 1}: {exc}", flush=True)
            if attempt == 5:
                exit_code = 1
                report = f"Pages verification failed for `{args.commit}`. {exc}"
                break
            time.sleep(10)
        else:
            report = (
                f"Verified Pages revision `{args.commit}` at {args.live}. "
                f"Checked the homepage, `{supported[0]}`, sitemap, and lab shape."
            )
            break
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write(f"## Pages publication\n\n{report}\n")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
