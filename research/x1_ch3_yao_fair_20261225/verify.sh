#!/usr/bin/env bash
# Rebuild every published CSV from the original archive, without scheduling.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
sha256sum -c design.sha256
sha256sum -c SHA256SUMS
tmp="$(mktemp -d)"
echo "Rebuild in $tmp"
export WORK="$tmp/jobs"
mkdir "$tmp/study"
cp -R *.py *.sh *.md *.json *.sha256 .gitattributes SHA256SUMS raw "$tmp/study/"
cd "$tmp/study"
python -ISB verify450.py
python -ISB report.py
sha256sum -c SHA256SUMS
