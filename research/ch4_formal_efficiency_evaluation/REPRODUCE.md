# 第四章统一效率实验复现

正式输入仍位于 `research/ch4_independent_final/registration/inputs/`，十二条原始 CSV 的 SHA-256 见[中性预检](config/admission.json)。首波正式运行使用冻结提交 `bb351170850814cf24b4bf992a3d8fdb2a677f09`。首波 108 个回执已闭合后遇到本地归档模块名冲突。归档复核通过后以 `9395d9f9ff9b20b8541b08da38d9144ff8d1c8b8` 从第二波继续。两次修正限于归档器与批次状态恢复。第四章、第三章 20 秒版、第三章 60 秒版分别通过统一入口的 C、A、R 分发。

在保留的冻结 Linux 环境中从本目录执行版本验证和中性预检。

```bash
"$HOME/ch4_inherited312_v1/python/bin/python3" -B ../ch3_formal_energy_evaluation/runtime_layout.py verify "$HOME/ch4_inherited312_v1" "$HOME/ch4_quota_transfer_v1"
bash run.sh preflight
```

本次预检冻结 4 个物理核，按流固定。每波跑完再验证回执、交付证书及归档，确认压缩归档可回读后清理该波原始文件。每波开始和每次签发时检查虚拟磁盘所在 F 盘的实际空间，对剩余空间保留 3 GiB 安全余量。历史求解结果仅用于版本交叉核对。

复核可以从发布目录运行 `sha256sum -c SHA256SUMS`。用 `python -B analyze.py` 从回执、认证索引及在位事件重算全量统计。重算会写入新结果，在独立副本执行。独立复现时需要新的 WARM_ROOT。按 run.sh 的单线程设置启用固定 Python 环境，显式设置 WARM_ROOT 后直接以 Python 调用 run.py。冻结自己的预检与代码后，使用 formal --freeze 传入该新提交。在 WSL 读取 Windows Git 工作区时可将 GIT_DIR 和 GIT_WORK_TREE 指向其 Linux 路径。

从轻量数据中恢复真实实际交付的最后一份在位解，示例使用 N02 的第一重复。在有完整安全证书的观测上执行：

```bash
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export PYTHONPATH="$FAST_SCRATCH/site"
"$FAST_SCRATCH/python/bin/python3" -B restore.py N02 Ch4 1 <输出目录>
```

代表流 N02、N08、N10、N12 保存真实在位事件的热轨迹。其他流可由原排程和冻结认证器离线恢复对应温度轨迹。恢复程序使用离线物理评价。原始在线交付时刻始终取发布索引。[关键物理证据](results/evidence) · [磁盘账本](results/storage_ledger.json)

论文图件从验收通过的表生成。Windows 的宋体及 Times New Roman 环境下执行 `python -B plot.py`，随后通过 `python -B verify_figures_light.py --proofs <校样目录>` 独立渲染并核对。[八组双语图件](results/figures)

图 1 展示完整分母的可靠覆盖。图 2 括号下方为安全交付次数，箱线仅使用已交付首解。图 3 的空心点表示仅一次安全成功，叉号表示该流无安全结果。图 7 绘制三次重复中的已有在位解，缺少曲线表示没有合格安全交付。图 8 把调频内的物理认证计入认证栏，调频栏记录扣除该认证后的其余阶段耗时。
