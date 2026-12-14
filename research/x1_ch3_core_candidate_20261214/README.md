# 第三章 Core 候选收束

当前基于 a3d1644 独立交付，未更改正式登记。**功能对照已通过，原始回执归档未闭合，建议暂缓正式冻结。**

先看 [实验与迁移报告](REPORT_zh.md) 和 [冻结建议](freeze_proposal.json)。本轮可按原证据复用 119 行，另 8 行独立受控工况已验证。127 行共 115 组完整输入。所有 121 行安全排程的哈希和整机能耗均保持一致。

| 材料 | 查阅内容 |
|---|---|
| [独立入口](algorithm/algorithm.py) · [算法参数](algorithm/engine/profile.json) · [全部输入](algorithm/cases.json) | Core 的命令行和 Python 接口，生产代码只依赖本目录及科学计算包 |
| [方法与两版流程](METHOD_zh.md) · [论文修改建议](paper_changes.md) | 三处改动的数学依据、伪代码、复杂度及可直接审阅的正文建议 |
| [迁移清单](migration.csv) · [109 项核验](results/prior_109.csv) · [受控匹配](results/control_links.csv) | 每行的原、新结果、来源、哈希和证据范围 |
| [入口检查](results/acceptance.csv) · [受控结果](results/controls.csv) · [逐次计时](results/calls.csv) | 8 个分支工况、8 个独立工况及受限对照 |
| [温度表](results/temperature.csv) · [独立积分](results/independent_replay.csv) · [冷进程计时](results/cold.csv) | 温限余量、上界差异与分批效率 |
| [基线审查](baseline_review.csv) · [统计表](results/baseline_summary.csv) · [缺失排程](results/missing_baseline_plans.csv) | 669 条历史记录、96 组汇总和最小补证范围 |
| [独立适配](results/adaptations.csv) · [共同安全样本](results/adaptation_summary.csv) | 176 条独立审查分支记录及四种方法共同 59 项 |
| [实验审查](experiment_review.csv) · [原图来源](results/figure_review.csv) | A、B、C 三类证据及建议 |
| [第四章审查](chapter4_impact.md) · [后续任务书](chapter4_task.md) | 旧版跨框架比较和 X1 参照分开处理 |
| [复现说明](REPRODUCE_zh.md) · [证据状态](results/raw/README.md) · [文件指纹](manifest.json) | 环境、运行、缺件和恢复步骤 |

断连前 Windows 本机完成的实验与本次提交的重建材料分开标识。请勿把 [重建材料](results/recovered) 作为原始新回执引用。所有历史基线与消融保留原版本。
