# 负载实验复现

本目录的 [原协议](PROTOCOL.md)、[统计口径](config/分析口径.md)、输入生成器及请求 CSV 在正式运行前冻结于 [11708dc8](https://github.com/YBEMR/paper/commit/11708dc8da1a7c9811bc73586dc1bf3e49808cfb)。正式输入覆盖 12 条场景序列、三个请求速率。中性夹具单独登记，不计入正式分母。[正式输入](inputs/requests.csv) · [中性输入](inputs/neutral.json)

## 离线核对

以下命令在研究目录中运行。可先在发布检出中验证 SHA-256，再于独立副本重新执行输入与证据核验。核验程序会保存本次复核计时。

```bash
sha256sum -c SHA256SUMS
python generate_inputs.py
python verify_load.py
python restore_load.py 100 N02 Proposed 1 /tmp/load-study-N02-r1
```

generate_inputs.py 按冻结的 profiles.requests 周期释放循环生成记录，仅将 A、B 两类的每子流速率乘以负载倍率。独立的闭式表达式检查每个请求的准确有理数时间、相位、窗口和整数时刻。每秒 A 总数依次为 32、40、48，轻场景 B 为 16、20、24，重场景 B 为 48、60、72。100% 的全部请求文件同时与历史登记比对原始字节及哈希。[输入生成器](generate_inputs.py) · [历史请求登记](../ch4_independent_final/registration/cases.json)

## 独立复现实验

使用 Linux 环境，按[实验一说明](../ch3_formal_energy_evaluation/REPRODUCE.md)准备冻结 CPython、软件库和数值内核。正式批次每个单元最多签发一次。独立复现应使用新的空 WARM_ROOT、独立 Git 工作树及自己的冻结提交。Windows 创建的 Git linked worktree 由 WSL 读取时，GIT_DIR 与 GIT_WORK_TREE 需指向该工作树元数据和根目录的 Linux 绝对路径。

```bash
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export TRANSFER_ROOT="$HOME/ch4_quota_transfer_v1"
export WARM_ROOT="$HOME/ch3_load_independent_replication"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
repo_root="$(git rev-parse --show-toplevel)"
python config/main_registry/research/formal_algorithm_registry/check_ch3.py --checkout "$repo_root" --entry native --arm B
python config/main_registry/research/formal_algorithm_registry/check_ch3.py --checkout "$repo_root" --entry formal --arm Proposed
"$FAST_SCRATCH/python/bin/python3" -Bu check_reuse_runtime.py
bash run_load.sh input-check
bash run_load.sh preflight
# 提交本次独立检出的代码、请求和已通过的预检记录后，使用其不可变提交。
bash run_load.sh formal --freeze "$(git rev-parse HEAD)"
```

每单元限制 60 秒。相同基础流的两个新负载由同一逻辑核交替运行，算法顺序随流与重复轮换。GA 从本单元的 C2 构造开始计时。100% 历史批次的接纳决定及证据见[复用条件](config/reuse100_decision.json)。[版本静态门](config/registry_gate.json) · [宿主及运行时比对](config/load_runtime.json)

## 从封账日志重建

正式批次同时保存原始运行回执、证书写后交付日志、候选及其完整物理证据。以下命令在独立副本内运行，使用已封账的原始 `WARM_ROOT`。资源计量分别写入正式、离线及绘图账本。

```bash
export PYTHONPATH="$FAST_SCRATCH/site"
"$FAST_SCRATCH/python/bin/python3" -Bu postprocess_load.py "$WARM_ROOT"
```

`restore_load.py` 读取温度为 35°C、指定负载和具体重复的真实证书，输出 `plan.json`、`certificate.json` 与 `trace.npz`。目标目录须为新目录。80% 和 120% 从本轮物理归档恢复，100% 从实验一不可变提交恢复。预检源码、原始记录与物理数据对应的哈希可分别在准入记录、[历史复用清单](inputs/reuse100_manifest.csv)及各流物理索引中核对。[图件说明](FIGURE_GUIDE.md)

本次实跑采用 [4d7ed79b](https://github.com/YBEMR/paper/commit/4d7ed79be863519354ce6f59e46819478e23d740) 的运行器及准入记录。中性比较覆盖七种实际入口，标准负载的七份首安全排程与历史逐一相同。原版与适配版对中性流均记录 218 次候选动作、129 个保留状态，两份动作及状态签名一致。[双入口及窗口容量](config/load_input_gate.json) · [物理重放](config/load_physics.json) · [中性排程、证书和轨迹](config/neutral_witnesses)
