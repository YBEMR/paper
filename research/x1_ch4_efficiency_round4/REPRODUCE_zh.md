# 第四章第四轮复现

从本目录运行。冻结源文件和平台登记由第一轮的 Git blob 清单核验。正式输入仅把任务流、入口、算法和预算发送到子进程。Windows 测试使用 Intel Core i7-10750H，Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1 和 Numba 0.61.2。

## 从交付回执复建

```powershell
$X1 = '../x1_ch3_progress_20261205'
$R1 = '../x1_ch4_efficiency_round1'
$R2 = '../x1_ch4_efficiency_round2'
python -B -X utf8 analyze4.py $X1 $R2 --published data/receipts --diagnostics data/diagnostic_receipts --output rebuilt
python -B -X utf8 "$R1/verify.py" $X1 --receipts data/receipts --output rebuilt/verification.json
python -B -X utf8 "$R1/verify.py" $X1 --receipts data/diagnostic_receipts --output rebuilt/diagnostic_verification.json
python -B -X utf8 figures.py --data rebuilt
```

[条件级结果](data/conditions.csv)包含实际安全证书、达标时间、最终能耗、超时长度、尝试次数及停止原因。[工况重复汇总](data/case_summary.csv)和[预算汇总](data/budget_summary.csv)分别给出每工况与面板结果。`fixed` 是固定搜索的分时截面，`soft` 是独立启动的限时求解，`supervised` 是有在线快照的监督返回。首次安全和能耗容差由[证书事件](data/events.csv.gz)计算，调频与认证顺序保存在[动作事件](data/actions.csv.gz)。回执哈希见[清单](data/receipt_sha256.json)。

[退化漏斗](data/funnel.csv)以第三章正式最终排程使用的种子为追踪对象。[逐种子调频](data/diagnostic_seeds.csv)和[排序对照](data/diagnostic_nominations.csv)只使用独立离线运行。[候选筛查池](data/screened_pool.csv.gz)给出同一诊断的第三轮池索引。正式统计不含离线调频调用。

## 重跑实验

```powershell
$X1 = '../x1_ch3_progress_20261205'
$R1 = '../x1_ch4_efficiency_round1'
$R2 = '../x1_ch4_efficiency_round2'
$R3 = '../x1_ch4_efficiency_round3'
$Sources = @($X1,$R1,$R2,$R3)
python -B -X utf8 diagnose.py @Sources --output raw_diagnostics
python -B -X utf8 experiment.py @Sources --kind flow --fixed --budgets 1.5 4 --output warm_main
python -B -X utf8 experiment.py @Sources --kind cold --arms frozen complete native_mix --output cold_fixed
python -B -X utf8 experiment.py @Sources --kind cold --cases D2_25 'PHHI@49.6' --arms frozen complete native_mix --budgets 11 15 --output cold_wall
python -B -X utf8 experiment.py @Sources --kind flow --arms native_exact native_old native_price --cases loose D2_25 ratio_8 ratio6_new four_mix_8 --repeat 1 --output mechanism
python -B -X utf8 experiment.py @Sources --kind hard --cases D2_25 'PHHI@49.6' --arms frozen native_mix --budgets 11 15 --repeat 1 --output hard_cold
python -B -X utf8 analyze4.py $X1 $R2 warm_main cold_fixed cold_wall mechanism hard_cold --diagnostics raw_diagnostics
```

`frozen` 调用冻结第三章，带独立预算时在原程序的可检查动作边界停止。`complete` 是第三轮完整候选。`native_mix` 保留原始种子集合并互补提名，`wide_mix` 在扩大候选池上应用相同调频和时间规则。`native_old` 与 `native_price` 分别使用一种调频评价。`native_exact` 保留原候选、认证顺序和提名，使用等价缓存及约简内核。每组热试验按任务维度预热一次，随后交错运行同组条件与预算；冷试验从启动子进程前计时。监督试验的返回时刻是父进程结果可用时间，另记子进程回收时间。
