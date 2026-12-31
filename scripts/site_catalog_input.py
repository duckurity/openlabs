"""Import presentation files from a maintainer-pinned local catalog release.

The expected catalog digest must come from the platform maintainer. MDX can
execute code at build time, so only accept a release reviewed for publication.
See https://github.com/duckurity/openlabs/issues/232 for the handoff contract.
Set OPENLABS_SITE_CATALOG to the release's catalog.json and
OPENLABS_SITE_CATALOG_SHA256 to its maintainer-approved SHA-256.
Place the page and the hashed site_assets beside the catalog under presentation/.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path, PurePosixPath

from sync_catalog_public import (
    SITE_INDEX_MARKER_END,
    SITE_INDEX_MARKER_START,
    render_site_index_body,
    replace_block,
)
from tracks import TRACK_SLUG_RE, TRACK_SLUG_SET
from validate import FLAG_PLAINTEXT_RE

STATE_PATH = ".openlabs/site-catalog.json"
HEX_DIGEST = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
IMAGE_SUFFIXES = frozenset({".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"})
INDEX = "content/labs/index.mdx"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def timestamp(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("catalog dates must be ISO timestamps with a time zone")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("catalog dates must include a time zone")
    return parsed.isoformat()


def artifact(root: Path, path: str, expected: object) -> bytes:
    file = (root / path).resolve()
    if not file.is_relative_to(root):
        raise ValueError(f"presentation file escapes the release: {path}")
    data = file.read_bytes()
    if not isinstance(expected, str) or digest(data) != expected:
        raise ValueError(f"presentation checksum mismatch: {path}")
    return data


def allowed_asset(path: object, slug: str) -> bool:
    if not isinstance(path, str) or not path or "\\" in path:
        return False
    file = PurePosixPath(path)
    if str(file) != path or ".." in file.parts or file.is_absolute():
        return False
    return path == f"public/shapes/{slug}.svg" or (
        path.startswith(f"public/labs-assets/{slug}/") and file.suffix in IMAGE_SUFFIXES
    )


def known_asset(path: str) -> bool:
    parts = PurePosixPath(path).parts
    if len(parts) < 3 or parts[0] != "public":
        return False
    slug = Path(parts[2]).stem if parts[1] == "shapes" else parts[2]
    return bool(TRACK_SLUG_RE.fullmatch(slug)) and allowed_asset(path, slug)


def load_catalog(catalog: Path, expected: str) -> tuple[dict[str, bytes], dict[str, str], dict[str, int]]:
    data = catalog.read_bytes()
    if not HEX_DIGEST.fullmatch(expected) or digest(data) != expected:
        raise ValueError("catalog SHA-256 does not match the maintainer pin")

    document = json.loads(data)
    if not isinstance(document, dict) or type(document.get("version")) is not int or document["version"] != 1:
        raise ValueError("expected site catalog version 1")
    revision = document.get("source_revision")
    if not isinstance(revision, str) or not COMMIT.fullmatch(revision):
        raise ValueError("catalog needs a full source revision")
    labs = document.get("labs")
    if not isinstance(labs, list) or not labs:
        raise ValueError("catalog must list at least one lab")

    presentation = (catalog.parent / "presentation").resolve()
    if presentation.parent != catalog.parent.resolve():
        raise ValueError("presentation directory must be inside the release")
    files: dict[str, bytes] = {}
    dates = {INDEX: timestamp(document.get("published_at"))}
    counts = {"supported": 0, "experimental": 0}
    for row in labs:
        if not isinstance(row, dict):
            raise ValueError("catalog lab entry must be an object")
        slug, track, status = row.get("slug"), row.get("track"), row.get("status")
        if not isinstance(slug, str) or slug == "index" or not TRACK_SLUG_RE.fullmatch(slug):
            raise ValueError("invalid catalog lab slug")
        if not isinstance(track, str) or track not in TRACK_SLUG_SET:
            raise ValueError(f"{slug}: unknown track")
        if not isinstance(status, str) or status not in counts:
            raise ValueError(f"{slug}: invalid lab status")

        page = f"content/labs/{slug}.mdx"
        if row.get("site_page") != page or page in files:
            raise ValueError(f"{slug}: invalid or duplicate site page")
        content = artifact(presentation, page, row.get("site_page_sha256"))
        if FLAG_PLAINTEXT_RE.search(content.decode("utf-8")):
            raise ValueError(f"{slug}: site page contains a plaintext flag")

        files[page] = content
        dates[page] = timestamp(row.get("last_modified"))
        counts[status] += 1
        assets = row.get("site_assets")
        if not isinstance(assets, dict) or f"public/shapes/{slug}.svg" not in assets:
            raise ValueError(f"{slug}: site_assets must include the lab shape digest")
        for path, sha in assets.items():
            if not allowed_asset(path, slug) or path in files:
                raise ValueError(f"{slug}: invalid or duplicate site asset")
            files[path] = artifact(presentation, path, sha)

    return files, dates, counts


def previous_assets(root: Path) -> set[str]:
    state = root / STATE_PATH
    if not state.is_file():
        return set()
    return {path for path in json.loads(state.read_text(encoding="utf-8"))["assets"] if known_asset(path)}


def import_catalog(root: Path, source: Path, expected: str) -> int:
    files, dates, counts = load_catalog(source, expected)
    index = root / INDEX
    files[INDEX] = replace_block(
        index.read_text(encoding="utf-8"),
        SITE_INDEX_MARKER_START,
        SITE_INDEX_MARKER_END,
        render_site_index_body({
            "supported_count": counts["supported"],
            "experimental_count": counts["experimental"],
            "maintainer": {"uncatalogued_count": 0},
        }),
    ).encode()

    assets = {path for path in files if path.startswith("public/")}
    for path in previous_assets(root) - assets:
        (root / path).unlink(missing_ok=True)
    for path, data in files.items():
        output = root / path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)
    for page in index.parent.glob("*.mdx"):
        if page.relative_to(root).as_posix() not in files:
            page.unlink()
    state = root / STATE_PATH
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"digest": expected, "dates": dates, "assets": sorted(assets)}) + "\n")
    return sum(counts.values())


def restore_site_inputs(root: Path) -> None:
    state = root / STATE_PATH
    if not state.is_file():
        return
    for path in previous_assets(root):
        (root / path).unlink(missing_ok=True)
    state.unlink()
