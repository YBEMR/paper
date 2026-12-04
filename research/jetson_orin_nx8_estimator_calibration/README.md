# Orin NX 8GB 官方功耗估算器画像重建

结果见[中文研究报告](REPORT_zh.md)，公式、输入边界和字段见[复现与数值附录](APPENDIX_zh.md)。

本轮使用用户人工采集的 [Jetson Power Estimator](https://jetson-tools.nvidia.com/powerestimator/) SOM 读数。承接 [NX 8GB 负载与非对称热网络研究](https://github.com/YBEMR/paper/tree/1e44df38cfa62bf6ea18d60820761a78593d7a73/research/jetson_orin_nx8_refinement) 及 [NX 8GB 首轮候选平台研究](https://github.com/YBEMR/paper/tree/d46b89b077a11f30e6a718cce80c1216746676ef/research/jetson_orin_nx8_feasibility)。

| 内容 | 入口 |
|---|---|
| 原始读数与冻结设置 | [原始读数](inputs/user_readings.csv) · [分析登记](REGISTRATION.json) |
| 新旧每任务画像与设备能效交叉 | [单任务能量](results/task_energy.csv) · [逐频档交叉](results/frequency_crossovers.csv) |
| 候选时序、热安全、热源分配 | [时序复验](results/timing_recertification.csv) · [认证记录](results/thermal_certificates.csv.gz) · [热源能量账本](results/event_energy.csv.gz) |
| 新旧配对及复现检查 | [热排序](results/thermal_rankings.csv.gz) · [新旧变化](results/paired_changes.csv.gz) · [校验记录](results/validation.json) |

在本目录用已安装 NumPy、SciPy 的 Python 解释器执行。归档运行使用 Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1。相邻两个冻结研究目录必须存在。

```powershell
python -I -S -B run_local.py calibrate
python -I -S -B run_local.py diagnose
python -I -S -B run_local.py validate
```

本研究只运行固定排程与连续电热认证。第三章、第四章正式实现和正式平台沿用各自冻结版本。
