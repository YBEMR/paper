# 参数敏感性实验复现

实验目录为 `research/ch3_formal_parameter_sensitivity/`。只需检出独立分支或发布提交。标准负载使用正式整体性能实验中的 12 个原始 CSV，文件位于 `../ch4_independent_final/registration/inputs/`，SHA-256 见[输入清单](config/inputs.json)。[登记与准入快照](config/registry) · [中性预检](config/admission_pass.json) · [逐配置物理见证](config/admission)

本次正式执行的冻结提交为 `a458875669cc6083a1d7b9687f40fed45b2c73d3`。核时相同的每组三次独立观测均从空排程开始。运行器为每个单元建立独立进程族，保持 60 秒绝对截止。基础流固定物理核，配置运行顺序随流和重复轮换。每个单元记录进程退出、求解及实际写后交付时刻。

本批次在 WSL 存储中断后继续未签发单元。恢复规则冻结提交为 `4dc6296b8d238691af02b7fd7d337351185c9a11`。原有 132 份有效回执逐份保留，8 个已签发但缺有效回执的单元登记为中断，364 个未签发单元继续使用原分组、物理核和限时。续跑前重新核对 200 个冻结文件及 DP 二进制。旧启动时钟和恢复时钟各自核对顺序，两者的单元求解时间都从本单元启动时刻度量。

## 环境和入口

Linux 环境沿用整体性能实验的冻结依赖、编译选项与已核对的 DP 二进制。WSL 访问 Windows 关联工作区时，需将 `GIT_DIR` 和 `GIT_WORK_TREE` 指向其 Linux 绝对路径。普通 Linux 检出可直接运行。下列命令从本实验目录执行。

```bash
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export TRANSFER_ROOT="$HOME/ch4_quota_transfer_v1"
export WARM_ROOT="$HOME/ch3_formal_parameters_reproduction"
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMBA_NUM_THREADS=1 MKL_NUM_THREADS=1
PY="$FAST_SCRATCH/python/bin/python3"
"$PY" -B ../ch3_formal_energy_evaluation/runtime_layout.py verify "$FAST_SCRATCH" "$TRANSFER_ROOT"
bash run_parameters.sh check
bash run_parameters.sh preflight
```

重新运行预检会产生新的计时证据。复现时将实测准入凭证与本次代码提交到独立分支，把该新提交传给 `bash run_parameters.sh formal --freeze <提交>`。同一个 `WARM_ROOT` 只签发一次。正式发布数据可直接用下节命令独立核验。发生原始存储中断时，`resume_parameters.py inspect` 只盘点回执。续跑依赖原启动锁、尚未存在的恢复目录及不可变恢复提交。

## 离线复核

```bash
sha256sum -c SHA256SUMS
"$PY" -B verify_parameters.py
```

复核会重新生成核验结果及计时字段。需要保持发布字节时，请在独立副本运行。持有已封账的原始 WSL 目录时，可重新执行离线分析。

```bash
"$PY" -B collect_parameters.py "$WARM_ROOT"
"$PY" -B analyze_parameters.py
"$PY" -B thermal_comparison.py
"$PY" -B verify_parameters.py
"$PY" -B report_parameters.py
```

归档程序逐份读取证书、排程和电热事件，重建压缩轨迹并核对哈希。恢复一个已安全完成的观测，指定尚未存在的目标目录：

```bash
"$PY" -B restore_parameters.py N01 Default 1 <目标目录>
```

Windows 绘图环境沿用论文的宋体及 Times New Roman。导出使用 `python -B plot_parameters.py`，独立 SVG 渲染使用 `python -B verify_parameter_figures.py --proofs <校样目录>`，其渲染器可使用 librsvg 或 Node.js 的 sharp。[图件说明](FIGURE_GUIDE.md)
