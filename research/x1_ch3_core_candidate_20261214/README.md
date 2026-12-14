# 第三章 Core 候选收束

**独立入口已验收，建议作者批准按当前摘要冻结。尚未变更正式登记。** 127 行中 119 行可直接复用，另 8 行已按原输入独立补跑。全部分类和 121 个安全排程哈希保持一致。安全排程均通过独立电热复算。迁移表的最大能耗绝对差为 3.7821×10⁻¹⁰ J。

先看[完整中文报告](REPORT_zh.md)和[冻结建议](freeze_proposal.json)。本次 Linux 批次保存 26 次观测、2 次公开接口检查和 2 次同机定向对照。旧 Windows 原件没有找回，旧摘要仅作历史参考。

| 材料 | 查阅内容 |
|---|---|
| [独立入口](algorithm/algorithm.py) · [算法参数](algorithm/engine/profile.json) · [全部输入](algorithm/cases.json) | Core 的命令行和 Python 接口，生产代码只依赖本目录及科学计算包 |
| [方法与两版流程](METHOD_zh.md) · [论文修改建议](paper_changes.md) | 三处改动的数学依据、伪代码、复杂度及可直接审阅的正文建议 |
| [迁移清单](migration.csv) · [109 项核验](results/prior_109.csv) · [受控匹配](results/control_links.csv) | 每行的原、新结果、来源、哈希和证据范围 |
| [入口检查](results/acceptance.csv) · [受控结果](results/controls.csv) · [逐次计时](results/calls.csv) | 8 个分支工况、8 个独立工况及受限对照 |
| [温度表](results/temperature.csv) · [独立复积分入口](REPRODUCE_zh.md) · [冷进程计时](results/cold.csv) | 温限余量、上界差异与分批效率 |
| [基线审查](baseline_review.csv) · [统计表](results/baseline_summary.csv) · [缺失排程](results/missing_baseline_plans.csv) | 669 条历史记录、96 组汇总和最小补证范围 |
| [独立适配](results/adaptations.csv) · [共同安全样本](results/adaptation_summary.csv) | 176 条独立审查分支记录及四种方法共同 59 项 |
| [实验审查](experiment_review.csv) · [原图来源](results/figure_review.csv) | A、B、C 三类证据及建议 |
| [第四章审查](chapter4_impact.md) · [后续任务书](chapter4_task.md) | 旧版跨框架比较和 X1 参照分开处理 |
| [复现说明](REPRODUCE_zh.md) · [证据状态](results/raw/README.md) · [文件指纹](manifest.json) | 环境、复现步骤、批次与证据边界 |

### 快速复核

- [28 个文件](results/checksum_algorithm.txt) · [空目录重建](results/clean_export.json) · [源码核对](results/source_equivalence.csv) · [运行时](results/runtime.json)
- [26 个工作进程](results/raw) · [接口输出](results/api) · [同机对照](results/probe) · [跨批对照](results/cross_host.csv) · [历史摘要](results/windows_legacy)
- [路径核查](results/path_audit.csv) · [逐项顺序](results/path_order.csv) · [交替去重](results/merge_order.csv) · [独立分支计数](results/path_details.json)
- [两类任务](results/trajectory_two.csv) · [四类中心](results/trajectory_central.csv) · [四类高](results/trajectory_dla_high.csv) · [四类低](results/trajectory_dla_low.csv)

在本目录运行以下只读验收。需要同一提交下的三份研究源目录，见[复现说明](REPRODUCE_zh.md)。

```bash
python -I -S -B -X utf8 tools/verify_delivery.py
```

**使用限制**　630 条历史安全基线中的 572 条通过新认证，另 58 条缺完整排程。比较表按原实验协议复算。不得用这张表宣称所有基线都在搜索内部使用了新认证器。
