# Orin NX 8GB 候选域重建与热源分布探索

[中文报告](REPORT_zh.md) · [数值与复现附录](APPENDIX_zh.md) · [双语图件](results/figures)

在同一实采频档范围内，比较旧候选、按新功耗画像重建的共同候选、以及由特定热网络和功耗画像额外提名的候选。功耗来源是人工采集的 NVIDIA Jetson Power Estimator SOM 估算读数。运行继承估算器画像重建、NX 非对称热网、NX 首轮时序研究和既有原生调频递推。

| 归档 | 文件 |
|---|---|
| 冻结条件和继承文件摘要 | [登记](REGISTRATION.json) · [摘要](results/frozen_hashes.json) |
| 全整数组合域与代表性候选 | [域规模](results/enumeration.csv) · [配额菜单](results/stage_menus.csv) · [跨阶段候选](results/new_candidates.csv.gz) |
| 热源、活动功耗和回路参数 | [背景注入](results/backgrounds.json) · [任务系数](results/gamma.json) · [被动热网](results/networks.json) · [反馈稳定性](results/feedback_stability.csv) |
| 连续认证和温限区间 | [认证](results/certificates.csv.gz) · [排序](results/rankings.csv.gz) · [安全能耗曲线](results/safe_energy_curves.csv.gz) |
| 算法与固定映射调频 | [条件冻结](results/algorithm_selection.json) · [重复运行](results/algorithm_runs.csv) · [同映射 DP](results/same_mapping_dp.csv) |
| 复现检查 | [验证](results/verification.json) |

建议使用已安装 NumPy、SciPy、Numba、Matplotlib 的 Python 3.12 解释器。在本研究目录运行以下命令。连续复放的六个批次仅划分计算工作量，各批次均可独立重跑，合并前须齐备。

```powershell
python -I -S -B run_local.py physics_scan
python -I -S -B run_local.py candidates
python -I -S -B run_local.py electrical_audit
foreach ($shard in 0..5) { python -I -S -B run_local.py continuous --shard $shard }
python -I -S -B run_local.py continuous --merge
python -I -S -B run_local.py campaign
python -I -S -B run_local.py counterfactuals
python -I -S -B run_local.py figures
python -I -S -B run_local.py validate
```

各阶段使用本地冻结输入和已安装依赖。图中字体使用 Times New Roman 与可用的 Microsoft YaHei 或等价中文字体。
