# 第四章第三轮复现

以下命令从本目录运行。冻结平台与源文件用第一轮登记的 Git blob 哈希核验。旧模型和旧原型在隔离进程内运行，第三章入口重新建立每条流的合法入口状态。已初始化进程按任务维度与电气画像分组，每个方法、每组先执行一次不计入样本的预热。冷进程墙钟从启动 Python 子进程前计起。

## 从交付回执复建

```powershell
$X1 = '../x1_ch3_progress_20261205'
$R1 = '../x1_ch4_efficiency_round1'
$R2 = '../x1_ch4_efficiency_round2'
python -B -X utf8 analyze.py $X1 $R2 --published data/receipts --diagnostics data/diagnostic_receipts --output rebuilt
python -B -X utf8 "$R1/verify.py" $X1 --receipts data/receipts --output rebuilt/verification.json
python -B -X utf8 "$R1/verify.py" $X1 --receipts data/diagnostic_receipts --output rebuilt/diagnostic_verification.json
python -B -X utf8 figures.py --data rebuilt
```

`conditions.csv` 记录每次运行的首安全、五档容差、最终能耗、安全状态、筛查与调频用量和超时量。`case_summary.csv` 是逐工况重复汇总，`budget_summary.csv` 另列主面板和留出面板的分母。`budget_by_run.csv.gz` 同时保存固定轨迹截面和独立限时结果。`events.csv.gz` 与 `decisions.csv.gz` 分别保存证书和动作时间。`diagnostic_seeds.csv` 保存逐种子离线调频结果，`diagnostic_rankings.csv` 保存同池排序对照。通常可直接展开 gzip 文件进行核对。两套证书回执共用原连续认证器复核，另附 [SHA-256 清单](data/receipt_sha256.json)。

## 重跑实验

```powershell
$X1 = '../x1_ch3_progress_20261205'
$R1 = '../x1_ch4_efficiency_round1'
$R2 = '../x1_ch4_efficiency_round2'
$Flow = @('loose,four_mix_8,mix6_new,same_flow_22,tight,loose,four_mix_8,mix6_new,same_flow_22,tight', 'PHHI@49.6,ratio_8,ratio6_new,D2_25,PHHI@49.55,PHHW@72,PHHI@49.6,ratio_8,ratio6_new,D2_25,PHHI@49.55,PHHW@72')
$Cold = @('loose','PHHI@49.6','D2_25','same_flow_22')
$Short = @('loose','PHHI@49.6')
python -B -X utf8 "$R2/experiment.py" $X1 $R1 --mode flow --sequence $Flow --arms frozen combined --output base_warm_fixed
python -B -X utf8 "$R2/experiment.py" $X1 $R1 --mode flow --sequence $Flow --arms combined --mix-budgets --budgets 1.5 4 --output base_warm_wall
python -B -X utf8 "$R2/experiment.py" $X1 $R1 --mode cold --cases $Cold --arms frozen combined --repeat 2 --output base_cold_fixed
python -B -X utf8 "$R2/experiment.py" $X1 $R1 --mode cold --cases $Short --arms combined --budgets 11 15 --repeat 2 --output base_cold_wall
python -B -X utf8 run.py $X1 $R1 $R2 --kind flow --output new_warm_fixed
python -B -X utf8 run.py $X1 $R1 $R2 --kind flow --budgets 1.5 4 --output new_warm_wall
python -B -X utf8 run.py $X1 $R1 $R2 --kind cold --output new_cold_fixed
python -B -X utf8 run.py $X1 $R1 $R2 --kind cold --cases $Short --budgets 11 15 --output new_cold_wall
python -B -X utf8 run.py $X1 $R1 $R2 --kind flow --arms complete_late --cases loose 'PHHI@49.6' ratio_8 four_mix_8 --repeat 1 --output new_ablation
python -B -X utf8 run.py $X1 $R1 $R2 --kind diagnostic --output raw_diagnostics
python -B -X utf8 analyze.py $X1 $R2 base_warm_fixed base_warm_wall base_cold_fixed base_cold_wall new_warm_fixed new_warm_wall new_cold_fixed new_cold_wall new_ablation --diagnostics raw_diagnostics
```

`complete` 和 `gradual` 分别为完整候选、两级渐进。`complete_late` 采用完整候选但将调频移到构造结束后。固定搜索的时间截面标为 `trajectory`，独立启动的同墙钟运行标为 `budgeted`。正式子进程只接收任务输入、方法及预算。冻结参照能耗由聚合器离线连接，诊断回执由另外的进程生成。正式计时、候选名额和能耗结果均独立于诊断。Windows 上的测试使用 Intel Core i7-10750H，Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2 和 Matplotlib 3.10.0。
