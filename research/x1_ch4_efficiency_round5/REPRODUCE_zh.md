# 第五轮复现

从本目录运行。程序核对第一轮的冻结代码与平台 blob 登记，逐条核对冻结请求日历哈希。正式求解输入不含冻结参照能耗、胜出排程、离线调频收益或工况成败。等搜索矩阵的第三章列来自冻结复认证材料。正式计时的第三章独立重跑。

## 回执至图表

```powershell
$X1 = '../x1_ch3_progress_20261205'
$R1 = '../x1_ch4_efficiency_round1'
$R2 = '../x1_ch4_efficiency_round2'
python -B -X utf8 analyze5.py $X1 $R2 --published data/evidence --output rebuilt
python -B -X utf8 lineage5.py rebuilt
python -B -X utf8 verify5.py $X1 $R1 --evidence data/evidence --output rebuilt/verification.json
python -B -X utf8 figures5.py rebuilt ../latex/figures/x1_ch4_efficiency_round5 figures
```

| 文件 | 内容 |
|---|---|
| [逐次记录](data/conditions.csv) · [工况汇总](data/cases.csv) | 求解条件、各容差时间、最终能耗、实际返回、超时及内部调用 |
| [预算汇总](data/summary.csv) · [共同达标](data/paired_summary.csv) · [配对最终能耗](data/paired_energy.csv) | 预算前证书与按时交付、共同达标中位时间、仅一方达标次数和共同安全能耗 |
| [配对原表](data/paired_by_trial.csv.gz) · [事件](data/events.csv.gz) · [动作](data/actions.csv.gz) | 重复级对照、认证时间和调频提名 |
| [开发摘要](data/development_summary.csv) · [配置锁定](data/selection.json) · [耗时预测](data/estimation.csv) | 筛选输入、正式配置及有限时调频动作的误差 |
| [正式矩阵](data/matrix.csv) · [退化诊断](data/lineage.csv) | 冻结状态与能耗、胜出身份和种子追踪 |
| [回执](data/evidence) · [摘要](data/evidence_sha256.json) · [复认证](data/verification.json) | 输入登记及认证证据，可独立复建并复认证 |

## 重跑

```powershell
$R3 = '../x1_ch4_efficiency_round3'
$R4 = '../x1_ch4_efficiency_round4'
$Sources = @($X1,$R1,$R2,$R3,$R4)
python -B -X utf8 run5.py @Sources --phase screen --output screen_sweep
python -B -X utf8 run5.py @Sources --phase cold_screen --output cold_screen
python -B -X utf8 analyze5.py $X1 $R2 --inputs . --output development
python -B -X utf8 select5.py development selected.json
$Chosen = (Get-Content selected.json -Raw | ConvertFrom-Json).configuration
python -B -X utf8 run5.py @Sources --phase matrix --selected $Chosen --arms native_mix selected --repeat 1 --output matrix
python -B -X utf8 run5.py @Sources --phase implementation --output implementation
python -B -X utf8 run5.py @Sources --phase flow --selected $Chosen --output flow
python -B -X utf8 run5.py @Sources --phase warm --selected $Chosen --cases D2_25 four_mix_8 --budgets .75 1.5 --output warm
python -B -X utf8 run5.py @Sources --phase cold --selected $Chosen --cases D2_25 'PHHI@49.6' --output cold
python -B -X utf8 run5.py @Sources --phase hard --selected $Chosen --cases D2_25 'PHHI@49.6' --output hard
python -B -X utf8 analyze5.py $X1 $R2 --inputs . --output results
```

`run5.py --phase matrix` 比较完整搜索。正式矩阵允许并行运行，其耗时不进入正式效率比较。其余阶段串行计时。指定 `--selected` 可显式锁定待验证配置，`--arms`、`--cases` 和 `--budgets` 可重放报告登记的子面板。监督返回阶段将结果可用时刻与子进程回收分开。
