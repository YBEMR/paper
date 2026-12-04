# Orin NX 8GB 电热适用边界与热感知搜索机制

[中文报告](REPORT_zh.md) · [数值与复现附录](APPENDIX_zh.md) · [双语图件](results/figures)

按上一轮归档的事件时序和中央电气画像，比较外部散热、DLA 局部热响应、背景热源空间分布。沿用上一轮 C2 的联合电气条件作为第二条受控路线。冻结适配算法用于独立任务流对照，注入已知排程的版本只用于定位搜索损失。

| 研究记录 | 文件 |
|---|---|
| 登记与继承 | [REGISTRATION.json](REGISTRATION.json) · [继承文件摘要](results/reused_input_hashes.json) |
| 全部物理组合 | [热网和代理偏差](results/physics.csv) · [均值筛查](results/region_screen.csv.gz) · [连续分类](results/region_exact.csv.gz) |
| 官方兼容长时复放 | [连续分类](results/long_exact.csv.gz) · [逐候选](results/long_certificates.csv.gz) · [重置对照](results/long_reset.csv.gz) |
| 稳健性 | [逐扰动](results/robustness.csv.gz) · [交集汇总](results/robustness_summary.csv) |
| C2 见证 | [账本复现](results/C2_replay.csv) · [窗口去留](results/C2_beam_trace.csv) · [原任务流权限池](results/original_C2_permissions.csv) |
| 独立测试 | [条件冻结](results/independent_selection.json) · [逐次运行](results/algorithm_independent.csv) · [算法汇总](results/algorithm_summary.csv) |
| 校验和复现实证 | [validation.json](results/validation.json) |

从本目录运行下列命令。系统使用已有 Python 3.12、NumPy、SciPy、Numba 与 Matplotlib，其余实现引用冻结研究目录。6 个物理批次互相独立。

```powershell
python -I -S -B run_local.py diagnose
python -I -S -B run_local.py diagnose --batch
python -I -S -B run_local.py region
foreach ($shard in 0..5) { python -I -S -B run_local.py region --shard $shard }
python -I -S -B run_local.py region --merge
foreach ($shard in 0..5) { python -I -S -B run_local.py long_run --shard $shard }
python -I -S -B run_local.py long_run --merge
python -I -S -B run_local.py sensitivity
python -I -S -B run_local.py confirmation --select
python -I -S -B run_local.py confirmation
python -I -S -B run_local.py confirmation --merge
python -I -S -B run_local.py diagnose --binding
python -I -S -B run_local.py diagnose --binding-permissions
python -I -S -B run_local.py verify
python -I -S -B run_local.py figures
python -I -S -B run_local.py verify
```
