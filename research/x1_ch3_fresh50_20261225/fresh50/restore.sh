set -eu
cd "$(dirname "$0")"
mkdir -p tables charts logs
sha256sum --quiet -c design.sha256
python3 -B generate.py
python3 -B extensions.py
python3 -B postread.py --read
python3 -B cpu_merge.py
python3 -B paths_read.py --read
python3 -B validate.py
python3 -B check_extras.py
