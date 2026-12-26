set -euo pipefail
export HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export S_WORK="${S_WORK:?absolute scratch path}"
cd "$HERE/../x1_ch3_unified_six_20261226"
source env.sh
cd "$HERE"
mkdir -p "$S_WORK"/{logs,obs,out}
