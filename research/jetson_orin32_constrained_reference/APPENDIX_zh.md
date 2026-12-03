# 数值索引与复现

在仓库根目录运行。Python 3.12，依赖见 [requirements.txt](requirements.txt)。绘图沿用上一轮仓库的中英文字体配置，使用 SimSun 或 Noto Serif CJK SC。

```powershell
$study = 'research/jetson_orin32_constrained_reference'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python "$study/steady.py"
python "$study/audit.py"
python "$study/event.py"
python "$study/plots.py"
```

程序中的单位为 s、J、W、°C、MHz、K/W、J/K。事件图的输出点用于展示，安全判定使用全部完整事件区间。PDF 与 SVG 同时由脚本导出。

| 归档 | 内容 |
|---|---|
| [registration.json](registration.json) | 五个冻结提交与实验前登记的输入全集 |
| [电气来源及假设](PARAMETERS_zh.md) · [功耗采集](POWER_CAPTURE_zh.md) | 技术文档、两点时延结构、功耗边界及留出联合验证 |
| [anchor_residuals.csv](results/anchor_residuals.csv) | 192 行。锚点残差、模块等效功率、条件拆分、两个时钟解释。代理功率残差列针对论文换算，实测拟合残差待采集 |
| [thermal_reference_checks.csv](results/thermal_reference_checks.csv) | 108 行，含热源权重、各目标热阻、节点稳态温度、总热容、最短与最长时间常数 |
| [steady_counts.csv](results/steady_counts.csv) 与 `steady_各模式_各功耗.csv.gz` | 全部 31,104 案，从全频档及三组固定频对视角报告 A/B/C/D；行键为模式、功耗、时延、回退、任务率、热网、旁路、环境、散热和频域。另含 99°C 数量、能耗并列、最低峰温及最大双温限余量各最优点 |
| `front_各模式_各功耗.csv.gz` | 完整二维能耗—局部峰温前沿成员。掩码将每个整数配额和频对的稳定枚举编号映射到一个二进制位，解包后复算峰温、TTP、能耗、频档与配额 |
| [steady_audit.json](results/steady_audit.json) | 独立支路方程、能量守恒、分类与 Pareto 解包核查。复跑误差汇于 [reproduction.json](results/reproduction.json) |
| [event_menu.csv](results/event_menu.csv) 与 [事件取样](EVENT_SELECTION_zh.md) | A/B/C/D 代表工况、候选量及完整选择规则 |
| [event_selected.csv](results/event_selected.csv) · [event_sections.csv](results/event_sections.csv) | 三种方法的持续可行性、代价、频档、整数映射、局部/公共节点初末温和峰值上下界 |
| [event_candidates.csv.gz](results/event_candidates.csv.gz) · [event_window_history.csv.gz](results/event_window_history.csv.gz) | 有限计划全集、场景级重置的反事实，以及相同 2 s 窗口按历史初温和空载初温复算 |
| `event_tasks_*.csv.gz` · `event_trace_*.csv.gz` | 各入菜单基本窗口逐任务阶段日志；各方法连续状态下采样曲线，分卷按 `case` 拼接 |
| [independent_certificates.csv](results/independent_certificates.csv) | 独立资源并发、请求、功率事件复算与所选完整计划连续认证 |
| [图件](figures/) | 名义稳态网格、Pareto、温度轨迹；配套 SVG/PNG；脚本同时生成本地 PDF |

例如导出 50°C、0.75 K/W、MAXN 名义功耗、全频档、B60 的完整 Pareto 数值：

```powershell
python "$study/pareto.py" maxn nominal --ambient 50 --rpa 0.75 --load 60 --scope full --out .
```

稳态整数配额中 `a_dla,b_dla` 均为每秒给 DLA 的任务数。连续实验的 2 s 窗口释放每秒服务量的两倍，释放跨 1.83 s 分散，A/B 相对截止期分别为 100/160 ms，全部请求在窗口结束前清空。两 CPU 核分别执行前后处理；任务不可抢占，阶段 FIFO 并计划可能的 GPU 回退。频率只在窗口边界变，功耗账本按进入和退出每项操作、进入和退出切换期分段。

## 数值认证

稳态主算使用热导矩阵解；独立验证逐支路复算散热器、TTP、公共及局部温度。分类 A 允许最低能耗并列集中有安全解，输出同时保留所有并列温度范围与可行数。最冷解按最高局部温度排序，最有热余量解考虑两条温限，完整输出保留 TTP 温度。

连续认证沿用上一轮基于对称容量坐标与分段解析推进的思路；每一事件间隔中同时积分温度反馈能耗。对相邻端点的二阶导界 M，区间内的峰值最多超过端点最大值 M·Δt²/8；能证明单调时直接用端点。窗口热状态从前一窗口继承。独立校验用 8×8 增广矩阵指数复算温度和能量，并用不同的对数范数上界验证连续热点；还独立用阶段占用重建逐事件功率。临界区间若上界不能证明安全，归为未决或保守功率上界失败。

联合优化只对所登记候选计划求最优。菜单内规划能效和热安全的结论均以相同释放和截止期、相同 OPP 许可、相同温度认证和账本为前提。落在近满载整数平均稳态的计划，在实现中可能因释放分布和清空约束进不了事件菜单。两阶段结果按各自可执行域解释。
