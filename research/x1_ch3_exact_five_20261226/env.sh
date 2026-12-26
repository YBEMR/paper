set -euo pipefail
export EF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export STATE="$(realpath "$EF/../x1_ch3_state_beam_20261226")"
cd "$EF/../x1_ch3_unified_six_20261226"
source env.sh
cd "$EF"
mkdir -p "$S_WORK"/{obs,logs,native}
