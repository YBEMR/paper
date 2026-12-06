# 第三章正式实验复现

本目录随 Git 提交归档。检出本提交即包含多场景正式程序和 15 个原始工况。研究依赖保留在 `research/x1_ch3_progress_20261205` 的相邻目录中。以下命令使用 PowerShell，在本目录运行。Python 3.12.4，NumPy 1.26.4，SciPy 1.13.1，Numba 0.61.2，pandas 2.3.1，Matplotlib 3.10.0。冻结平台模块将 BLAS/OpenMP/Numba 工作线程设为 1。实测 Windows x86-64，Intel Family 6 Model 165。

## 运行算法

```powershell
python solve.py example.json --out result.json
```

示例是 PHHI（两个 5 s 场景，80 °C 上限）。输入沿用 [正式工况格式](../formal_energy/design.json)。四类输入须带登记的 `profile` 和同一平台对应的入口时钟。条件实验可为两个场景、两类任务 E0 工况增设 `ambient_C`、`limit_C`。常规多场景使用 [已发布的正式算法](../final_algorithm/algorithm.py)。每次 CLI 调用使用一个新的电气画像进程。输出的 `plan` 每行依次为频档、设备开始及设备结束 tick；0–7 属于 GPU，8–11 属于 DLA。普通入口随结果返回任务表，温度扫描入口用工况和 `jobs_hash` 定位由 `formal.workload` 生成的完全相同的请求表。证书给出整机 J、事件峰温和连续温度上界。

## 从归档生成分析与图表

为复核两个源码版本，使用本提交检出目录及迁移提交的只读工作树。请为工作树选用一个空闲路径。命令中的 `$referenceRoot` 只用于读取旧版来源。已经检出该版本时可直接指定相应路径。

```powershell
$currentProject = (Resolve-Path ..).Path
$referenceRoot = Join-Path ([System.IO.Path]::GetTempPath()) "x1-reference-483d57a"
git worktree add --detach $referenceRoot 483d57afa46d16489f6db46bc796a72884806bc8
$env:X1_PROJECT = Join-Path $referenceRoot "research/x1_ch3_progress_20261205"
$env:X1_MULTI_PROJECT = $currentProject
python summarize.py
python physics.py
python figures.py
```

汇总程序核验 270 个 Git blob，逐项核对 73 条冻结回归记录的 SHA-256，检查新增记录的最优安全证书及预算，以 `evidence.json.gz` 为输入重新生成 CSV。报告正文和表格的极小差别来自显示位数。四幅矢量 PDF 在 `research/latex/figures/x1_ch3_comprehensive/`。主表可在加载 `booktabs` 的中文 LaTeX 文档中 `\input{performance.tex}`。

## 从头复算

在新检出的本目录运行。下列程序仅将本次运行的回执写进本目录的 `receipts` 子目录。若中断，已完成回执按工况跳过。计时复现应从空回执目录开始；机器负荷、即时编译和软件版本均会影响秒数。两类 warm 面板单进程顺序执行，四类 cold 面板每个方法启动独立进程。

```powershell
python experiment.py
python supplement.py
python four_time.py
python audit_thermal.py
$oldProject = $env:X1_PROJECT
$env:X1_PROJECT = $currentProject
python parameters.py
$env:X1_PROJECT = $oldProject
python summarize.py
python physics.py
python figures.py
```

`experiment.py` 复用冻结的构造、重放、认证和调频内核，逐臂重建求解状态。温度实验在同一个功耗参考温度下重新建立初始热状态。`audit_thermal.py` 从环境相对坐标独立重算入口、事件轨迹和积分。`parameters.py` 调用多场景后继版本的正式排序与认证程序，读取相同工况档案校验到达流和入口。默认、Map1、Map2 可由已认证事件前缀准确恢复，其他变体逐一运行。

[配置及两个固定提交](design.json) · [两场景主登记](registered.csv) · [新增记录](runs.csv) · [热模型独立复算](thermal_audit.csv) · [母本多场景结果](../multiscene/REPORT_zh.md)
