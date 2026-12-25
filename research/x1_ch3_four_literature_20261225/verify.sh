#!/usr/bin/env bash
# Read-only check of the submission and independent reconstruction of all tables.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
sha256sum -c base.sha256
sha256sum -c drivers.sha256
sha256sum -c SHA256SUMS
tmp="$(mktemp -d)"
echo "Rebuild directory $tmp"
export WORK="$tmp/work"
mkdir "$tmp/study"
cp -R .gitattributes *.py *.sh *.md *.json *.sha256 SHA256SUMS raw "$tmp/study/"
cd "$tmp/study"
python -ISB inputs.py
python -ISB audit_lit.py
python -ISB ga_diagnosis.py
python -ISB history_test.py
python -ISB seed_parity.py
python -ISB analysis.py
sha256sum -c SHA256SUMS
