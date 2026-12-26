set -euo pipefail
export STUDY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PROBE="$(realpath "$STUDY/../x1_ch3_unified_probe_20261226")"
cd "$PROBE"
source env.sh
cd "$STUDY"
mkdir -p "$S_WORK"/{obs,logs,tmp,locks}
