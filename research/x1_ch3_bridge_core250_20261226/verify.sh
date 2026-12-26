#!/usr/bin/env bash
# Rebuild in a temporary workspace, no optimizer or search process required.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
sha256sum --quiet -c design.sha256
sha256sum --quiet -c SHA256SUMS
tmp="$(mktemp -d)"
echo "Read-only archive verification in $tmp"
export WORK="$tmp/jobs"
mkdir -p "$WORK" "$tmp/study"
cp -R *.py *.sh *.md *.json *.sha256 .gitattributes SHA256SUMS raw "$tmp/study/"
cd "$tmp/study"
python -ISB -c 'import sys;sys.path.insert(0,".");import core;core.generate()'
python -ISB check_inputs.py
python -ISB audit250.py
python -ISB tight.py
python -ISB report.py
python -ISB crosscheck.py
grep '  tables/' SHA256SUMS | sha256sum --quiet -c -
echo 'All reconstructed tables match'
