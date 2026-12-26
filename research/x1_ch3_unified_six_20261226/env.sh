export SIX="$(pwd)"
export SIX_U="$(realpath "$SIX/../x1_ch3_unified_menu_20261226")"
export S_WORK="${S_WORK:?Set absolute work directory}"
mkdir -p "$S_WORK"/{tmp,logs,lit,uni,locks}
export TMPDIR="$S_WORK/tmp" WORK="$S_WORK/lit"
source "$SIX_U/env.sh"
