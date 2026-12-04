# Jetson Orin NX 8GB 非对称热网络与容量适配

[研究报告](REPORT_zh.md) · [数值附录](APPENDIX_zh.md) · [条件性上界](BOUNDS_zh.md) · [估算器采集](ESTIMATOR_zh.md) · [证据](SOURCES_zh.md) · [研究登记](REGISTRATION.json)

完整仓库中保留相邻的 `jetson_orin_nx8_feasibility` 和三因素研究的原生 DP 文件。使用同一 Windows Python 3.12 环境及 NumPy、SciPy、Numba 和 Matplotlib。图件用宋体和 Times New Roman。本次数值入口只读取本地冻结输入，通过隔离运行阻断 Python 出站套接字和子进程，环境审计写入 results。局部查询记录仅包含事件或栈，未保存主机名和本机命令参数。

```powershell
python -I -S -B run_local.py estimator
python -I -S -B run_local.py physics
python -I -S -B run_local.py screen
python -I -S -B run_local.py continuous
python -I -S -B run_local.py campaign --gate
python -I -S -B run_local.py campaign
python -I -S -B run_local.py summarize
python -I -S -B run_local.py figures
python -I -S -B run_local.py validate
```

`algorithm_selection.json` 固定算法前的模型、任务流、温限、历史见证与证据摘要。没有找到符合条件的非对称冲突就保留未触发记录。试验组覆盖同一候选域、每臂相同 60 秒预算、三次重复与统一最终连续认证。原生递推的小夹具核验在正式计时外进行，固定映射普通/引导 DP 的诊断和独立 expm 抽查单列。

官方估算器数据本次缺失，采集计划与冻结条件画像可独立使用。输出 [目录](results) 中同时保留兼容、开放配置及不可行记录。
