# 输入、数值与复现

## 冻结清单

- 第三章原结构 `a38630d8b9e2a025e13992203e64b760b8e33870`，正式能耗评价执行现状 `b7998513e9712775dfe8e26723ff00dd37eac2d9`。
- 32GB 参考平台 `3dc17b4357d7cf9eed61c4ee100104b4e5bb2bcf`，功耗补证 `dec5bb7514a11b9fba1412de702af28c417259b4`，连续任务继承及周期认证 `d2ae5af729f3ef62af3a6f8db3aae674ead1f6d3`。
- P1–P4 逐项复用功耗补证工况。E 使用 MAXN、nominal 占用、nominal 时延、对称热网、50°C、0.75 K/W、0 背景旁路、原理想 DLA、基准热容。E 的模型输入是事先登记的设计边界对照，未参与选取任何电热参数。
- 五组都用已经登记的节点功率、背景、阶段时延、切换延迟和开销。只使用冻结 32GB 功耗数据已有频点。A/B 真实相对期限为 100/160 ms。2 秒连续 B 流，每个 2 秒保留 A80、B40/80/120 个释放。三条 16 秒流只用 B20/B60。容量复算保留 B40。
- 低档空闲入口取相同环境下的六节点稳态。历史入口用独立认证的持续 A40/B60 安全排程，时长为最慢时间常数的五倍向上取整至完整周期。利用周期仿射传播到真实历史终点。先核对各节点热状态和持有的设备档位，再通过两窗口预滚重构同一有限状态队列。由于预滚任一暂态不代表真实历史，优化热初值使用准确的历史时刻温度，历史进入时刻的功耗不重复计入求解能量。

## 运行命令

在包含完整冻结 Git 对象的仓库根目录运行。使用父平台依赖 NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2 与 Matplotlib 3.10.0。

```powershell
$study='research/jetson_orin32_ch3_migration'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:NUMBA_NUM_THREADS='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:NUMBA_CACHE_DIR=Join-Path (Get-Location) 'migration_kernel_cache'
python "$study/preflight.py"
python "$study/run.py" --workers 5 --scratch 'migration_certified_cells'
python "$study/analyze.py" --scratch 'migration_certified_cells'
python "$study/audit_physics.py"
python "$study/plots.py"
```

求解矩阵为 5 工况 × 2 入口 × 3 流 × 3 方法，各一次。方法次序轮换，各工作进程单线程，首个数字构造在同一诊断主机上测量。共享输入的历史生成与通用数值内核初始化在预算之前完成。计时包括本条件的电气/容量构造、搜索、联合调频、共同物理验证和按单次运行实际写入证书与最终回执。预算内首次安全时间自本次求解开始计。决策作出后生成的对照统计与绘图不作为求解开销。候选数、回放、热计算、调频及认证开销均按真实执行记录。

在当前端到端试验中，普通方法按系统能耗保留一条前缀，逐窗口方法同等生成权限下按当前窗口双温限风险再按能耗保留一条前缀，第三章结构移植使用冻结四种特征并处理后续热风险。最后处理完全部请求并统一计能到 16.16 秒。后缀检查在 16 秒继续释放，并延续终端命令、时钟与队列，验证相邻周期时序、功率、固定点及启动支配条件。后缀检查不改变原来的 16 秒比较能耗。

## 可复算文件

| 记录 | 内容 |
|---|---|
| [源门禁](results/source_gate.json) · [模块对应](MODULES_zh.md) | 正式入口对象摘要、旧 D2 回归及五个入口的物理预检 |
| [历史](results/histories.csv) · [入口完整状态](results/thermal_inputs.json) · [周期复验](results/periodic_preflight.csv) | 历史长度、热固定点、在途阶段和真实期限、独立先验检查 |
| [逐条件结果](results/results.csv) · [配对](results/paired.csv) · [安全覆盖](results/coverage.csv) | 每方法有效交付、首次安全时间、最终能耗、双温限、调频前后、资源及后缀 |
| [物理审计](results/physical_audit.csv) · [功耗和容量](results/capacity_audit.csv) | CPU/GPU/DLA/回退及后台能量拆解，独立时序检查，时间舍入误差上界，所有三档负载的容量复算 |
| [计时回执](results/receipt_verification.csv) · [原始回执](results/receipts.jsonl.gz) · [工况登记](results/case_registration.csv) | 每次求解实际写入的方案、摘要、时间及五组条件 |
| [候选认证](results/certificates.csv.gz) · [逐窗行动](results/window_actions.csv.gz) · [温度数据](results/traces.csv.gz) | 候选来源，GPU/DLA 频对与两任务配额，所有热节点轨迹 |
| [运行元数据](results/run_info.json) · [图件](figures/) | 单次运行预算、主机计时与进程数，代表轨迹 PNG/SVG |

模型结果取决于既有任务时延、功耗分解、回退及热网条件。输出用 °C、K、MHz、J、W、s。图件展示点用于读图，连续事件认证覆盖所有中间时间。PDF 可由脚本在本地导出。
