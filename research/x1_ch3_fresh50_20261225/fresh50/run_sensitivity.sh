set -eu
cd "$(dirname "$0")"
while [ "$(find results/cauws -name 'F4*.gz' |wc -l)" -lt 250 ];do sleep 10;done
taskset -c 5 python3 -ISB retry_ca.py >logs/recheck 2>&1
