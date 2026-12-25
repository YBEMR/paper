set -eu
cd "$(dirname "$0")"
while [ "$(find results/Both -name '*.gz' ! -name 'F*' | wc -l)" -lt 22 ];do sleep 8;done
taskset -c 6-8 python3 -ISB scale50.py 2 >logs/scale 2>&1
