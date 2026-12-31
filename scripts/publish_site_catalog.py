"""Create a site catalog release from a reviewed Git commit.

Hand the printed SHA-256 to the platform maintainer for review and pinning.
The publisher writes local presentation files. See
https://github.com/duckurity/openlabs/issues/232 for the handoff process.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from openlabs_contract import (
    LabMetadataRecord,
    format_validate_error,
    legacy_string_map,
    parse_lab_yml_text,
)
from site_catalog_input import allowed_asset, digest, load_catalog
from sync_site_content import (
    FRONTMATTER_RE,
    lab_techniques,
    read_port,
    render_mdx,
    rewrite_lab_image_links,
)
from tracks import TRACK_SLUG_RE, TRACK_SLUG_SET
from validate import FLAG_PLAINTEXT_RE

ROOT = Path(__file__).resolve().parent.parent


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=repo, stderr=subprocess.PIPE)


def lab_identity(value: str) -> tuple[str, str]:
    track, _, slug = value.partition("/")
    if track not in TRACK_SLUG_SET or slug == "index" or not TRACK_SLUG_RE.fullmatch(slug):
        raise ValueError(f"expected a catalogued lab as <track>/<slug>: {value}")
    return track, slug


def source_content(page: str) -> tuple[list[str], str]:
    """Exclude reviewed attribution and scoring fields from the source check."""
    normalized = page.replace("\r\n", "\n")
    frontmatter = FRONTMATTER_RE.match(normalized)
    if not frontmatter:
        raise ValueError("generated site page is missing frontmatter")
    fields = [
        line for line in frontmatter.group(1).splitlines()
        if line.split(":", 1)[0] not in {"verified", "score", "score_grade"}
        and not line.startswith(("author_", "verifier_"))
    ]
    return fields, normalized[frontmatter.end():]


def check_page_sources(
    lab: LabMetadataRecord, page: str, document: bytes,
    blobs: dict[str, str], read_blob: Callable[[str], bytes],
) -> None:
    source = f"labs/{lab.track}/{lab.name}"

    def read_text(path: str) -> str | None:
        return read_blob(path).decode() if path in blobs else None

    def resolve_image(src: str) -> str | None:
        rel = posixpath.normpath(src)
        original = f"{source}/{rel}"
        if original not in blobs:
            return None
        asset = f"public/labs-assets/{lab.name}/{rel}"
        if not allowed_asset(asset, lab.name) or blobs.get(asset) != blobs[original]:
            raise ValueError(f"{page}: missing or stale published image {asset}")
        return rel

    readme = rewrite_lab_image_links(read_blob(f"{source}/README.md").decode(), lab.name, resolve_image)
    port = read_port(readme, lambda name: read_text(f"{source}/{name}"))
    techniques = lab_techniques(
        list(lab.techniques), lambda slug: read_text(f"content/technique/{slug}.mdx")
    )
    expected = render_mdx(
        legacy_string_map(lab), readme, port, False, {}, techniques, {"score": 0, "grade": ""}
    )
    if source_content(document.decode()) != source_content(expected):
        raise ValueError(f"{page}: stale generated page; regenerate it from the lab source before publishing")


def publish(repo: Path, ref: str, selected: list[str], output: Path) -> str:
    identities = sorted(lab_identity(lab) for lab in selected)
    slugs = {slug for _, slug in identities}
    if not identities or len(slugs) != len(identities):
        raise ValueError("select at least one lab and use each slug once")
    if output.exists() or output.is_symlink():
        raise ValueError(f"release output already exists: {output}")

    revision = git(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode().strip()
    recorded_at = git(repo, "show", "-s", "--format=%cI", revision).decode().strip()
    paths = ["content/labs", "content/technique", "public/shapes", "public/labs-assets"]
    for track, slug in identities:
        paths.append(f"labs/{track}/{slug}")
    tree = git(repo, "ls-tree", "-rz", revision, "--", *paths).decode()
    blobs = {}
    for line in tree.split("\0"):
        if line:
            metadata, path = line.split("\t", 1)
            mode, kind, sha = metadata.split()
            if kind == "blob" and mode in {"100644", "100755"}:
                blobs[path] = sha

    def read_blob(path: str) -> bytes:
        if path not in blobs:
            raise ValueError(f"missing regular file at {revision[:12]}: {path}")
        return git(repo, "cat-file", "blob", blobs[path])

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".site-catalog-", dir=output.parent) as temp:
        release = Path(temp) / "release"
        presentation = release / "presentation"
        labs = []
        for track, slug in identities:
            path = f"labs/{track}/{slug}"
            metadata = parse_lab_yml_text(read_blob(f"{path}/lab.yml").decode())
            if metadata.record is None or metadata.diagnostics:
                errors = ", ".join(format_validate_error(item) for item in metadata.diagnostics)
                raise ValueError(f"{path}/lab.yml: {errors}")
            lab = metadata.record
            if (lab.track, lab.name) != (track, slug):
                raise ValueError(f"{path}/lab.yml does not match its track and slug")

            page = f"content/labs/{slug}.mdx"
            page_content = read_blob(page)
            check_page_sources(lab, page, page_content, blobs, read_blob)
            shape = f"public/shapes/{slug}.svg"
            assets = sorted(name for name in blobs if allowed_asset(name, slug))
            if shape not in assets:
                raise ValueError(f"missing published lab shape: {shape}")
            checksums = {}
            for name in [page, *assets]:
                content = page_content if name == page else read_blob(name)
                file = presentation / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
                checksums[name] = digest(content)

            labs.append({
                "slug": slug,
                "track": track,
                "status": lab.status,
                "difficulty": lab.difficulty,
                "description": lab.description,
                "source_path": path,
                "site_page": page,
                "site_page_sha256": checksums.pop(page),
                "last_modified": git(repo, "log", "-1", "--format=%aI", revision, "--", page).decode().strip(),
                "site_assets": checksums,
            })

        document = json.dumps({
            "version": 1,
            "source_revision": revision,
            "published_at": recorded_at,
            "labs": labs,
        }, indent=2, sort_keys=True) + "\n"
        if FLAG_PLAINTEXT_RE.search(document):
            raise ValueError("catalog contains a plaintext flag")
        catalog = release / "catalog.json"
        data = document.encode("utf-8")
        catalog.write_bytes(data)
        pin = digest(data)
        load_catalog(catalog, pin)
        release.rename(output)
    return pin


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-repo", type=Path, default=ROOT, help="local checkout of the lab source repository")
    parser.add_argument("--revision", required=True, help="Git commit to read")
    parser.add_argument("--lab", action="append", required=True, help="lab as <track>/<slug>, repeat to add labs")
    parser.add_argument("--output", type=Path, required=True, help="new local release directory")
    options = parser.parse_args()
    try:
        pin = publish(options.source_repo.resolve(), options.revision, options.lab, options.output.absolute())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"site catalog publisher: {exc}", file=sys.stderr)
        return 1
    print(pin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
