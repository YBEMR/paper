# 冻结入口与复现

从本目录运行，默认读取仓库中与本目录同级的第三章冻结目录及第四章第一至第五轮目录。若已有实验目录分散，所有入口都支持用 `--sources` 显式给出第 3 章目录和第 4 章第 1 至 5 轮目录，共六项。正式输入为登记工况或同格式的 JSON，采用原 X1 物理画像和连续电热认证。第三章仍可使用其原入口 [算法代码](../x1_ch3_progress_20261205/final_algorithm/algorithm.py)。

```powershell
python -B -X utf8 algorithm.py --case D2_25 --out solution.json
python -B -X utf8 algorithm.py --warmup PLLI --case heavy_8 two_shift7 --budget 1.5
python -B -X utf8 algorithm.py --case 'PHHI@49.6' --budget 15 --supervised
python -B -X utf8 algorithm.py --config case.json
```

Python 导入 `solve(case, budget_s=None, supervised=False)` 或 `solve_many(cases, warmup=case, budget_s=...)`。前者启动一个新进程，后者在单一电气画像下显式预热后依次求解不同流。两者均返回分类状态、安全证书和可交付排程，另给实际耗时、预算、超时与监督回收字段。预算省略时执行完整搜索。软预算的计时到求解器返回，证据压缩与写盘随后进行。监督计时到父进程结果可用，当前入口用于单个冷进程求解。直接使用 11 s 冷预算前，应参照本次报告给出的适用边界。

## 独立限时确认

六个未参与第五轮开发参数筛选的条件包含四个长流、两个紧期限流。另保留一个容量已证不可行的负对照。每个方法、工况和预算均独立运行两次。按电气画像预热，各自从相同登记工况开始，同一预算的顺序在第二次反转。三档为 0.75、1.5、3 s。四种方案共用同一候选集合、原连续电热认证、搜索上限、计算复用、DP 包络、本流耗时估计和截止前最后一次调频预留规则。

```powershell
python -B -X utf8 confirm.py --output confirm_raw
python -B -X utf8 collect.py --raw confirm_raw --output results
python -B -X utf8 collect.py --published data/evidence --output rebuilt
python -B -X utf8 ../x1_ch4_efficiency_round5/verify5.py ../x1_ch3_progress_20261205 ../x1_ch4_efficiency_round1 --evidence data/evidence --output rebuilt/verification.json
python -B -X utf8 entry_checks.py --output rebuilt/entry_checks.json
python -B -X utf8 figures.py data ../latex/figures/x1_ch4_freeze figures ../latex/chapter04_x1_freeze_table.tex
python -B -X utf8 verify_freeze.py
```

[逐次结果](data/runs.csv) · [工况汇总](data/cases.csv) · [预算汇总](data/summary.csv) · [配对逐次](data/paired.csv.gz) · [共同达标及能耗配对](data/paired_summary.csv) · [证书事件](data/events.csv.gz) · [调频动作](data/actions.csv.gz) · [原始回执](data/evidence) · [复认证](data/verification.json)

完整模式复用第五轮 [109 项逐工况回归](../x1_ch4_efficiency_round5/data/matrix.csv) 与 [原连续认证](../x1_ch4_efficiency_round5/data/verification.json)。冷、热和文献基线的第五轮数据仍分别索引到 [试验数据](../x1_ch4_efficiency_round5/data) 与 [论文矢量图](../latex/figures/x1_ch4_efficiency_round5)。最终冻结参数、依据和入口核对由 [冻结配置](frozen_profile.json)、[数学说明](MATH_zh.md)、[最终报告](REPORT_zh.md) 与 [入口核对](data/entry_checks.json) 绑定。[冻结清单](manifest.json)记录本轮文件摘要，[来源登记](source_pins.json)绑定既有源码与证据。论文结果可通过 [LaTeX 插入件](../latex/chapter04_x1_freeze_results.tex) 引用。
