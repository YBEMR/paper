# 第三章消融实验复现

正式场景以 [冻结协议](PROTOCOL.md)、[输入与哈希清单](inputs/requests.csv) 和 [统计口径](config/analysis_plan.md) 为准。十二条请求流直接复用正式整体评价登记。全部消融组及完整算法均从空排程独立运行。[协议与输入冻结](https://github.com/YBEMR/paper/commit/934e5fb12436585d625509cb21df8448b1bc5569)

## 检出与核验

使用 Linux 或 WSL 和[正式整体实验依赖环境](../ch3_formal_energy_evaluation/REPRODUCE.md)。在独立检出中准备冻结数值依赖，以下命令均从本研究目录启动。Windows 链接工作树在 WSL 运行 Git 时，需将 GIT_DIR 与 GIT_WORK_TREE 指向对应的 Linux 绝对路径。

```bash
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export TRANSFER_ROOT="$HOME/ch4_quota_transfer_v1"
export WARM_ROOT="$HOME/ch3_ablation_independent_replication"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$FAST_SCRATCH/site"
repo_root="$(git rev-parse --show-toplevel)"
python config/main_registry/research/formal_algorithm_registry/check_ch3.py --checkout "$repo_root" --entry native --arm B
python config/main_registry/research/formal_algorithm_registry/check_ch3.py --checkout "$repo_root" --entry formal --arm Proposed
"$FAST_SCRATCH/python/bin/python3" -Bu check_runtime.py
"$FAST_SCRATCH/python/bin/python3" -Bu check_candidate_pools.py
bash run_ablation.sh preflight
# 在独立分支提交本批预检证据与运行器，再使用其不可变提交。
bash run_ablation.sh formal --freeze "$(git rev-parse HEAD)"
```

WARM_ROOT 应指向本次独立批次。正式发放仅允许一次，先验证冻结代码、输入及预检文件，随后启动两波同流同核的 60 秒正式单元。预检和正式公共预热单独计量。候选日志写入和实际计时规则对全部组一致。[机制口径](protocol_notes_zh.md)

## 已发布数据

在发布检出先校验总 SHA-256 清单。在独立副本重算数值证据和图件，生成文件含本次离线计时。正式运行中的能耗均以认证区间和实际写后交付时刻为准。

```bash
sha256sum -c SHA256SUMS
python verify_ablation.py
python plot_ablation.py
python verify_ablation_figures.py
```


从已封口原始日志重建归档与附录，使用冻结 Linux Python 及相同的 PYTHONPATH。恢复命令的目标目录须为新目录；排程、证书与事件轨迹分别保存。

```bash
"$FAST_SCRATCH/python/bin/python3" -Bu postprocess_ablation.py "$WARM_ROOT" --workers 3
python restore_ablation.py N02 Full 1 /tmp/ch3-ablation-N02-full-r1
python verify_historical_nomination.py
```

初次固定池预检因独立脚本的 NumPy 搜索路径退出。随后两次检查发现，去重等价排程可能保留不同的名义频档动作，且保留函数需要从实际窗口构造模块解析。最终通过的中性核查使用 51.357 CPU 秒、149.777 墙钟秒，包含冻结环境预热。此前尝试没有完整资源回执，均未执行正式求解。历史提名回读使用冻结档案和认证轨迹，重建三组提名身份并查验历史恢复排程。[固定池](config/candidate_pools.json) · [历史回读](config/historical_hot_witness/verification.json)

本批次采用 [e632424b](https://github.com/YBEMR/paper/commit/e632424bc04dba957ce505c2dee7a353f715e8b0) 的干预代码和准入快照。九组真实中性入口共用本批冻结模型，使用 535.581 CPU 秒和 244.852 墙钟秒（含公共预热）。[干预身份清单](config/interventions.json) · [中性入口准入](config/admission.json)

集中映射另用 138 个已登记窗口的两种真实类型到达序列，穷举两个配额维度和 30 个设备频档对。100,860 个组合全部保留类型配额及频档，100,620 个组合改变了具体位置。第一次检查因写错登记窗口总数在末尾退出，修正总数后全量检查通过。该核验只执行映射函数。[集中映射核验](config/clustered_assignment.json) · [核验代码](verify_clustered.py)

本次启动时，独立宿主采样器意外继承为冻结监督器的子进程，初次墙钟保护预热超时，退出前没有建立正式单元。核实处于空准备阶段后，使用 [恢复入口](resume_empty_preparation.py) 沿原一次签发锁重新通过守护门。恢复只校验并沿用该锁，进入其后的原冻结执行路径。回执和进程树随原始监督日志归档。

原始单元由本机 WSL 在原目录结账。因宿主 F 盘余量不足以同时存放归档和 Git 对象，离线归档、制图与发布在 C 盘同一分支的独立检出完成。从 GitHub 检出发布提交即可复核同一套文件。
