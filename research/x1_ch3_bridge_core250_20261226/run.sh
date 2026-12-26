#!/usr/bin/env bash
# Launch in an isolated directory. Published results stay unchanged.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
: "${EXACT_ROOT:?Set EXACT_ROOT to the prepared registered checkout for the identity check}"
export EXACT_ROOT="$(realpath "$EXACT_ROOT")"
sha256sum --quiet -c SHA256SUMS
tmp="$(mktemp -d)"
export WORK="$tmp/jobs"
echo "Isolated 250-case run in $tmp"
mkdir "$tmp/study"
cp *.py *.sh *.json PLAN.md design.sha256 "$tmp/study/"
cd "$tmp/study"
python -ISB core.py
python -ISB check_inputs.py
python -ISB launch.py
python -ISB bundle.py
python -ISB audit250.py
python -ISB tight.py
python -ISB report.py
python -ISB crosscheck.py
echo "See $tmp/study/tables"
