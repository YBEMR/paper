# 连续任务流复现与数据索引

在仓库根目录运行以下命令。继承父研究的 NumPy 1.26.4、SciPy 1.13.1、Matplotlib 3.10.0，并使用 Numba 0.61.2。绘图读取仓库原有宋体或 Noto Serif CJK SC 配置。

```powershell
$study='research/jetson_orin32_constrained_reference/continuous_carryover'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:PYTHONDONTWRITEBYTECODE='1'
python "$study/sweep.py"
python "$study/templates.py"
python "$study/strategies.py"
python "$study/startup_audit.py"
python "$study/strategies.py" --mixed-check
python "$study/plots.py"
```

## 定义与核验

- **原始释放 A**。沿用每 2 s 一次的 1.83 s 释放跨度，保留 0.5 ms 公共释放相位和 B 类 0.37 个任务间隔的相位。原脚本把真实期限和窗口末尾取较早值；本轮分别计算真实期限违约和强制排空违约。
- **连续释放 B、C**。每个 2 s 持续释放 A80、轻/中/重载 B40/B80/B120，A、B 相对期限分别为 100/160 ms。C 只移动规划边界 0.713 s，时间轴和期限哈希与 B 相同。有限流最后一项工作以真实任务完成为准，并统一计能至释放终点后 0.16 s。没有把切窗后的任务扣除。
- **执行规则**。每个释放周期按整数配额均匀交织，设备阶段按真正可执行时刻进入 FIFO。同刻就绪按生成的请求编号消歧。动态模板以释放窗口的冻结命令为该请求映射依据。到切窗时，正在运行的阶段、等待队列、原期限和所有热状态由同一模拟器继续维护。两个加速器分别在首次空闲时应用最新时钟命令，期间禁止派发，计入 0.5 ms 及原开销。仍执行前置 CPU、主阶段、在适用工况的 GPU 回退以及后置 CPU。
- **稳定周期与启动安全**。检验两个相邻周期的完整任务就绪、开始、完成轨迹，以及周期边界附近的在途任务、时钟和功率账本，排除任意增加的积压。指数传播求候选重复周期的热固定点，使用区间峰温上下界。启动取低档空闲热平衡；借助正系统的分量顺序对后续所有周期作上界认证。独立实现使用上一轮通用增广矩阵指数、另一导数上界及独立车道时序核查。
- **双温限与功率**。主结果使用 97°C 热点目标、80°C TTP 与 40 W 包络。静态扫频表保留旧保守功率屏蔽口径，并另按事件功率认证。99°C 后验列同步保留。固定四工况的温度能耗系数均为零，完整能耗目标与参考温度能耗在本轮物理输入下相同。
- **策略权限**。两窗口长期试验扫描角色筛选出的候选的全部有序对及 0/0.5 的映射偏置，区别于全枚举的单动作域。有限策略试验在每个工况、流和分窗下共用一份计划目录。先以期限与功率筛选统一物理域，再由普通能耗方法、逐窗方法和联合方法分别选择。同一批时序与热计算缓存对三种策略均可用。逐窗策略仅以当前继承热状态评估本窗并提交前缀；联合策略评估同一目录中全程通过认证的候选。有限流能耗不与周期总能耗混计。

## 数据索引

| 文件 | 含义 |
|---|---|
| [protocol.json](protocol.json) | 实验前登记、冻结提交和可执行搜索域 |
| [release_audit.csv](results/release_audit.csv) | 五个任务流在三种输入条件下的请求数、真实释放及期限哈希、窗口边界哈希和统一末端计能时域 |
| [constant_counts.csv](results/constant_counts.csv) | 全频率与容量许可整数配额，逐工况、任务输入和排空规则的总数 |
| `constant_P*.csv.gz` | 候选级运行期限、积压、真正周期、功耗、温度、启动证明与 99°C 统一后验 |
| [constant_witnesses.csv](results/constant_witnesses.csv) · [constant_independent.csv](results/constant_independent.csv) | 对照上一轮四个代表点，复算原 A 排空行为和热极值 |
| [template_counts.csv](results/template_counts.csv) · [template_detail.csv.gz](results/template_detail.csv.gz) · [template_independent.csv](results/template_independent.csv) | 跨两个窗口轮换的固定计划以及独立认证 |
| [strategies.csv](results/strategies.csv) · [strategy_candidates.csv.gz](results/strategy_candidates.csv.gz) | 完整普通能耗、当前逐窗及联合决策结果，含共享候选预算、命令压缩序列、能耗与热余量 |
| [strategy_independent.csv](results/strategy_independent.csv) · [startup_independent.csv](results/startup_independent.csv) | 有限流及所选启动过程的独立时序与连续热复核 |
| [边界补检登记](BOUNDARY_CONTROL_zh.md) · [boundary_control_strategies.csv](results/boundary_control_strategies.csv) | 同一切点、同一批任务下，新增共用的提前发令选项，单列于主试验之外 |
| [strategy_traces.csv.gz](results/strategy_traces.csv.gz) · [boundary_witness.csv.gz](results/boundary_witness.csv.gz) · [periodic_trace_plot.csv.gz](results/periodic_trace_plot.csv.gz) | 成图轨迹、真实跨窗待处理请求与期限定锚、周期采样 |

PNG/SVG 随研究记录归档。绘图脚本也导出本地 PDF。最终安全分类按全部事件连续区间证明，图中采样只用于显示。
