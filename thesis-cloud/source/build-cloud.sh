#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
name=main-cloud
export TMPDIR="${TMPDIR:-$PWD}"
for pass in 1 2 3; do
  printf 'XeLaTeX %s/3\n' "$pass"
  xelatex -no-pdf -no-shell-escape -halt-on-error -file-line-error -interaction=nonstopmode "$name.tex" > "$name-pass$pass.log" || {
    tail -n 35 "$name-pass$pass.log"
    exit 1
  }
done
if grep -Ei 'undefined references|undefined citations|Citation .* undefined|Reference .* undefined|^Missing character:|multiply defined|Rerun to get|Label\(s\) may have changed|Overfull \\[hv]box' "$name.log"; then
  printf '%s\n' 'Review the LaTeX log before releasing the PDF.' >&2
  exit 1
fi
maps=()
if ! kpsewhich pdftex.map >/dev/null 2>&1; then
  maps=(-f cm.map -f cmextra.map -f symbols.map -f latxfont.map)
fi
xdvipdfmx -V 7 "${maps[@]}" -o "$name.pdf" "$name.xdv"
test -s "$name.pdf"
printf 'Built %s.pdf\n' "$name"
