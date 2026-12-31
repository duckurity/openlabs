#!/usr/bin/env bash
# Run the site-only pilot documented at https://github.com/duckurity/openlabs/issues/232.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
pilot_dir="$(mktemp -d)"
trap 'rm -rf -- "$pilot_dir"' EXIT
site="$pilot_dir/site"
release="$pilot_dir/release"
revision="$(git rev-parse HEAD)"
mkdir "$site"

# This pin belongs to the test release. Deployment pins come from reviewed platform configuration.
pin="$(python3 scripts/publish_site_catalog.py --revision "$revision" \
  --lab web/duck-cross --lab web/aegis-ctf --output "$release")"
git archive "$revision" . ':(exclude)labs' | tar -xf - -C "$site"
test ! -e "$site/labs"
test ! -e "$site/.git"

pnpm --dir "$site" install --frozen-lockfile
OPENLABS_SITE_CATALOG="$release/catalog.json" \
OPENLABS_SITE_CATALOG_SHA256="$pin" \
NEXT_TELEMETRY_DISABLED=1 \
  pnpm --dir "$site" run build

python3 - "$site" <<'PY'
from pathlib import Path
import sys

site = Path(sys.argv[1])
out = site / "out"
slugs = {"aegis-ctf", "duck-cross"}
pages = {path.stem for path in (out / "labs").glob("*.html")}
if pages != slugs or not (out / "labs.html").is_file():
    raise SystemExit(f"unexpected site export: {sorted(pages)}")
sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
for slug in sorted(slugs):
    if f"/labs/{slug}</loc>" not in sitemap or not (out / "shapes" / f"{slug}.svg").is_file():
        raise SystemExit(f"missing sitemap URL or shape: {slug}")
print("Verified both lab pages, shapes, and sitemap URLs without a lab source tree.")
PY

expected="$(PYTHONPATH=scripts python3 -c 'from catalog_public import build_public_catalog; print(build_public_catalog()["catalogued_count"])')"
git archive "$revision" labs | tar -xf - -C "$site"
OPENLABS_SYNC_HERMETIC=1 pnpm --dir "$site" sync:labs
test ! -e "$site/.openlabs/site-catalog.json"
count="$(find "$site/content/labs" -maxdepth 1 -name '*.mdx' -type f | wc -l)"
test "$count" -eq "$((expected + 1))"
echo "Verified rollback to checkout input with $expected lab pages."
