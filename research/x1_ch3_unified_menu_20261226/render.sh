#!/usr/bin/env bash
# Optional high resolution PNG exports. The SVGs require only plot_menu.py.
set -euo pipefail
cd "$(dirname "$0")"
dest="${1:-$(mktemp -d)}"
mkdir -p "$dest"
for name in coverage overhead energy grid; do
    inkscape "$name.svg" --export-width=2088 --export-type=png --export-filename=- | magick png:- -strip -define png:exclude-chunk=date,time "$dest/$name.png"
done
echo "PNG exports $dest"
