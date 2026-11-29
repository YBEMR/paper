# 实验四复现

研究目录为 `research/ch3_formal_task_mix_evaluation/`。正式方案及之后授权的顺序键处理均留有记录。[方案](PROTOCOL.md) · [用户补充授权](config/授权补充.md)

## 输入和执行环境

原请求来自冻结提交 `b7998513e9712775dfe8e26723ff00dd37eac2d9`，原始释放相同的槽位已由 stream 决定编号。所有新输入保留原编号、stream、场景、释放时刻、期限及其离散化结果。每一秒重新从零开始累计比例，只改 kind。相同 stream 可以对应不同 kind。这里的 stream 表示原槽位顺序，kind 负责三阶段画像和配额；重分配后的类型不具有原四条子流的独立周期性质。[源代码追溯](config/order_audit.json) · [逐请求映射](inputs/slots) · [场景计数](inputs/scenes.csv)

运行器复用负载实验提交 `1065749859ac447fb5bef76e2dd9627263367777` 已通过预检的双构造器接口及连续认证工具。本轮单独执行静态版本门、原始类型候选与物理回归、各比例全部构造器检查和中性真实入口。36 条正式新输入均从原 CSV 派生。上一轮负载的周期生成器和能耗观测均未用作本轮输入或结果。

在实验一的单线程 Linux 数值环境中，使用以下环境变量。运行器沿用每单元 60 秒、单核、实际写后交付时钟、自然早停和进程组硬限。按基础流固定物理核，同一次重复的各法及各比例轮换起点，比例方向交替。整个批次只能签发一次。Windows linked worktree 经 WSL 访问时，需将 GIT_WORK_TREE 和 GIT_DIR 设为 Linux 路径；普通 Linux 检出无需设置。

```bash
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export TRANSFER_ROOT="$HOME/ch4_quota_transfer_v1"
export WARM_ROOT="$HOME/ch3_formal_mix_eval_20261129_v1"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMBA_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
PY="$FAST_SCRATCH/python/bin/python3"
```

从独立检出和新的 WARM_ROOT 复现时，先执行下列预检。目录标签 A0 仅用于原始类型配置的中性回归。需要在预检通过后提交本次实际程序和准入记录，用该不可变提交作为正式签发的 `--freeze` 参数。

```bash
"$PY" -Bu register_mix.py
python config/main_registry/research/formal_algorithm_registry/check_ch3.py --checkout ../.. --entry native --arm B
python config/main_registry/research/formal_algorithm_registry/check_ch3.py --checkout ../.. --entry formal --arm Proposed
"$PY" -Bu check_runtime.py
bash run_mix.sh input-check
bash run_mix.sh preflight
PYTHONPATH="$FAST_SCRATCH/site" "$PY" -Bu archive_neutral.py "$WARM_ROOT"
# 提交并核对本次重新生成的准入记录后
bash run_mix.sh formal --freeze "$(git rev-parse HEAD)"
```

本次正式运行的输入冻结提交为 `c02cb8ce605f844657ac3cef624a874f33259806`，运行器和预检证据冻结提交为 `b1be25a65743ae05f1315bab364d990733705d11`。封账批次对应的启动命令为 `bash run_mix.sh formal --freeze b1be25a65743ae05f1315bab364d990733705d11`。已发表结果可直接按下节复核。

## 已发表结果的复核

在本实验目录执行 `sha256sum -c SHA256SUMS`。离线程序从排程、压缩轨迹、证书及写盘后交付时刻回读。全部新比例使用同一批次的数据。按时交付 SAFE 且满足实时性和物理认证要求的排程才具有合法能耗。每条流至少两次安全成功才纳入可靠配对。单温限时搜索失败保留原始原因。

```bash
export PYTHONPATH="$FAST_SCRATCH/site"
"$PY" -Bu verify_mix.py
# 从 census.csv 选择一条 state=success 的真实运行，目标目录须尚未存在
"$PY" -Bu restore_mix.py <30|50|70> <基础流> <算法> <重复号> <目标目录>
```

在有封账原始目录的独立副本中可执行 `"$PY" -Bu postprocess_mix.py "$WARM_ROOT"` 重新归档并生成表和附录。核验资源账本记录本次耗时，因此独立重算后字节可能与正式发布不同。双语绘图在实验一的 Windows 字体环境中运行，步骤见[图件说明](FIGURE_GUIDE.md)。

## 设备指标定义

主推理唯一归属 GPU 或 NPU。对每份代表排程，先按 kind 与主推理设备核对每个槽位，再累计各类计数。利用率为有效计算时长除以完整时域。每节点的计算、切换及空闲三者相加等于时域；共享 CPU 调频切换同时占用两个节点。频档驻留从切换完成时起计入新档，跨所有频档之和等于时域。切换时长另列，避免重复相加。

`activity_J` 表示实际执行的各阶段在所用频档上的活动功耗增量，即冻结参考温度下 busy_W 减去同档 idle_W 后乘实际执行时长，四节点之和逐排程核对证书活动项。`busy_energy_J` 则是仅在有效计算区间内按证书事件积分的该设备全功耗，包含同段驻留及温度修正。该值与活动增量是两种计量口径。[设备表](results/tables/device_activity.csv) · [任务分配明细](results/assignments)
