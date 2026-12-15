# 第三章 · Core 搜索预算与跨场景结构

[中文报告](REPORT_zh.md) · [方法与证明](METHOD_zh.md) · [命令与证据格式](REPRODUCE_zh.md) · [机器可读结论](decision.json)

**建议保留 Core。** 在原预算和少量放宽预算下，取消重复菜单联选、全局映射压缩或仅按初始能耗提名，都有超过采用线的反例。双场景直接配对与多场景热堆可共用推导。本目录不修改正式登记。

## 先核对三个结果

| 问题 | 从哪里查 | 匹配条件 |
| --- | --- | --- |
| 为什么 384 次检查覆盖不到某些优秀映射 | [获胜路径](winning_paths.csv) 与 [独立流名次](free_stream_rank.csv) | `four_mix_8`，L0，合并后第 11 次检查，独立流第 4090 位 |
| 同一设备串是否有被遗漏的合法频率实现 | [同映射救回明细](mapping_rescue.csv) | `irregular` 与 `PHLI@48.32`，核对设备串及两个频档哈希 |
| 扩大调频名额能否代替节能潜力 | [种子排名](seed_ranks.csv) 与 [各次调频](mapping_outcomes.csv) | `four_mix_8` 的第 11 个种子，初始能耗第 17，修正后第 2 |

## 材料索引

| 主题 | 数据与代码 |
| --- | --- |
| 版本与方案 | [设计](design.json)、[阶段配置](protocols/)、[基准指纹](core_hashes.json)、[历史审计](historic_audit.csv)、[原入口复现](original_reproduction.csv) |
| 预算、联选与代表 | [预算](budget_sensitivity.csv)、[联选](linked_ablation.csv)、[分组](mapping_representatives.csv) |
| 统一与提名 | [统一结构](unified_search.csv)、[双场景实跑](extra_controls.csv)、[配对前缀](pair_prefix.csv)、[等价适用范围](pair_scope.csv)、[提名](nomination_ablation.csv)、[分面板统计](panel_summary.csv) |
| 正式计时 | [逐次](timing.csv)、[中位数、范围与前沿](timing_summary.csv)、[对照图](figures/) |
| 交付与验证 | [历史回归复核](regression.csv)、[预留输入](holdout.csv)、[独立电热核验](independent_replay.csv) |
| 复现 | [候选实现](algorithm/)、[驱动及核验程序](tools/)、[原始 JSON 证据包与索引](evidence/)、[完整文件指纹](manifest.json) |

基准为 `YBEMR/paper@1e9231485906af8860b72158d0994e4cb42b14a8`。预注册设计提交为 `ce14b0b79788222ccf5a140dbdce2a50fa9e8576`，留出前选择提交为 `efe5176a1e5b7159882fdbd6b755144024833ca5`。冷计时使用本轮计数驱动，平行质量试验与其他机器上的历史计时均不参与速度排名。
