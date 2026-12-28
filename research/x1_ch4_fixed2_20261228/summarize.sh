#!/usr/bin/env bash
set -eu
dir="$(cd "$(dirname "$0")" && pwd)"
for script in analyze costs neighbors prior; do
    python -I -S -B "$dir/$script.py"
done
python -B "$dir/figures.py"
