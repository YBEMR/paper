set -eu
cd "$(dirname "$0")"
# Intended for a clean, separate copy. Previously completed input records are skipped.
mkdir -p logs tables results/Both results/Global results/cauws charts
sha256sum --quiet -c design.sha256
python3 -B generate.py
bash run_m.sh & id_main=$!
bash run_c.sh & id_ca=$!
bash run_others.sh & id_others=$!
taskset -c 6-8 python3 -ISB mpf.py 2 1 heat >logs/heat 2>&1 & id_heat=$!
wait "$id_heat"
bash run_scale.sh & id_scale=$!
wait "$id_main"
bash run_ablation.sh & id_abl=$!
wait "$id_ca"
bash run_sensitivity.sh & id_sens=$!
wait "$id_others"
wait "$id_scale"
wait "$id_abl"
bash run_post.sh & id_post=$!
bash run_time.sh & id_time=$!
taskset -c 8 python3 -ISB diagnose8.py
taskset -c 6 python3 -ISB relax50.py
wait "$id_post";wait "$id_time"
bash run_paths.sh
wait "$id_sens"
python3 -ISB audit50.py --once
bash restore.sh
