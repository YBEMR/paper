#!/usr/bin/env bash
# Audit in a new directory. Do not overwrite the archived tables.
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK="$(mktemp -d)"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
sha256sum --quiet -c upstream.sha256
(cd "$SIX_U"; sha256sum --quiet -c design.sha256)
export S_TABLES="$S_WORK/tables" S_FIGURES="$S_WORK/figures" S_RAW="$SIX/raw"
echo "Rebuild under $S_WORK"
python -ISB design.py
python -ISB audit_six.py
python -ISB tabulate_six.py
python -ISB paired_stats.py
python -ISB diagnostics.py
grep '  tables/' SHA256SUMS | (cd "$S_WORK"; sha256sum --quiet -c -)
if [[ "${1:-}" == "--figures" ]]; then
    python -B figures_six.py
    grep '  figures/' SHA256SUMS | (cd "$S_WORK"; sha256sum --quiet -c -)
fi
echo "PASS"
