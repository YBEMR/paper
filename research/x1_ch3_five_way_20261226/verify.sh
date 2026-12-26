#!/usr/bin/env bash
# Read-only replay. Write derived tables in an isolated temporary directory.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
sha256sum --quiet -c design.sha256
sha256sum --quiet -c SHA256SUMS
tmp="$(mktemp -d)"
echo "Independent reconstruction in $tmp"
export WORK="$tmp/jobs"
mkdir -p "$WORK" "$tmp/study"
cp -R *.py *.sh *.md *.json *.sha256 .gitattributes SHA256SUMS raw "$tmp/study/"
cd "$tmp/study"
python -ISB verify5.py
python -ISB report5.py
python -ISB crosscheck.py
grep '  tables/' SHA256SUMS | sha256sum --quiet -c -
echo 'All reconstructed tables match'
