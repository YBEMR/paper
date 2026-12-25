set -eu
cd "$(dirname "$0")"
mkdir -p render/cache
export TMPDIR="$PWD/render" XDG_CACHE_HOME="$PWD/render/cache"
python3 -B report50.py "$@"
if [ $# = 0 ];then sourcefile=../MixedPrefix-fresh50.pdf;else sourcefile=render/preview.pdf;fi
pdftoppm -scale-to 940 -png "$sourcefile" render/page
