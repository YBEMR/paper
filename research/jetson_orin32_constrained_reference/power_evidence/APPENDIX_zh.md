# 数值与复现

本目录以父研究内的 [registration.json](../registration.json) 为运行输入。本轮原始 PowerEstimator 数字及规则登记在 [evidence.json](evidence.json)。在仓库根目录运行：

```powershell
$study='research/jetson_orin32_constrained_reference/power_evidence'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:PYTHONDONTWRITEBYTECODE='1'
python "$study/retest.py"
python "$study/continuous.py"
```

依赖沿用 [父研究 requirements.txt](../requirements.txt)。程序读取仓库中的冻结输入与本轮登记表。结果 CSV 用 UTF-8 与 W/J/s/°C/MHz，所有运行流来自父研究。功耗模型表用 W，任务主阶段对照用 mJ。焦点表的额外能耗是在同一 1 s 窗内增加的系统能量。

| 数值表 | 内容 |
|---|---|
| [single_fit.csv](results/single_fit.csv) | 模块低中高输入、CPU 增量、设备开启空闲与活动分解、原始锚点拟合残差 |
| [joint_holdout.csv](results/joint_holdout.csv) | 联合运行独立留出，不同中频和中负载解释全部保留 |
| [archet_compatibility.csv](results/archet_compatibility.csv) | 条件共口径假设下的模块差异、达到文献等效瓦数所需活动占用，以及低功耗模式不可直接配对的原因 |
| [task_energy.csv.gz](results/task_energy.csv.gz) | 冻结时延画像上的 A/B GPU 与 DLA 主段活动能量、含交接的调度边际、设备忙增量和孤立模块口径。带回退时显式加入 GPU 队列工作 |
| `matched_{family}_{mode}.csv.gz` | 可跟踪旧行键的完整分类，两个资源域分别编制；共有 31,104×4 行。四个频域表示全部、低/中/高固定频对，旧新高对分别显示 |
| [transitions.csv](results/transitions.csv) · [full_positive_changes.csv](results/full_positive_changes.csv) | 全量 A/B/C/D 转移和匹配全频域 B 行逐条审计。A 表示能耗最优安全，B 表示可替换超温最优，C 表示存在容量/功耗可行候选但全部热不可行，D 表示容量或功耗不可行 |
| [original_32_crossed_power.csv](results/original_32_crossed_power.csv) | 原 32 条全频档 B 场景换用所有新功耗画像与占用假设后的结果。匹配上一轮功耗标签与交叉结果均单独标出 |
| [retest_checks.json](results/retest_checks.json) | 完整行数、固定与全频统计依据以及独立支路复算残差 |
| [archive_witness_screen.csv](results/archive_witness_screen.csv) · [continuous_gate.json](results/continuous_gate.json) | 先按旧正例路径检验时序与连续热，再登记是否继续比较新优化策略 |
| `policy_*` | 触发完整复验时分别存放工况、三策略及全菜单候选、频点配额与温度轨迹 |
| [periodic_diagnostic.csv](results/periodic_diagnostic.csv) | 求解相同 2 s 事件块无限重复的热固定点，核查有限时域的最低能耗方案以及稳态配额的任务期限 |

冻结的“全部频档”仍指研究枚举域中的全部组合。表内最低能耗点按继承的容差处理并列，优先输出温度约束余量较大的并列点。所报功率包络是模型筛选规则，输入的平均模块估算不能建立实际瞬态峰值的测量上界。

连续事件复验沿用父研究 2 s 窗、相同请求释放与期限、阶段先后依赖、换频、功率事件积分及双热限。逐窗策略继承当前温度，联合策略只在有限完整计划集合中筛选，旧两阶段的原始参数与资产可在父提交直接复算。
