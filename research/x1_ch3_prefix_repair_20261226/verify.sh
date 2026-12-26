#!/usr/bin/env bash
# Rebuild diagnostics with the old Bridge, then audit all archived outputs.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
tmp="$(mktemp -d)"
export WORK="$tmp/jobs"
mkdir -p "$WORK" "$tmp/study/raw"
echo "Archive replay under $tmp"
cp *.py *.sh *.md change.diff *.sha256 SHA256SUMS "$tmp/study/"
cp raw/*.xz "$tmp/study/raw/"
cd "$tmp/study"
python -ISB diagnose.py
python -ISB validate.py
python -ISB results.py
python -ISB check.py
grep -E '  (tables/|raw/first_paths.json)' SHA256SUMS | sha256sum --quiet -c -
echo "All tables and diagnostic paths match"
