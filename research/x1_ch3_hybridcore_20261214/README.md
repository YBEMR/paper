# 第三章 HybridCore 代表性实验

本目录对应 2026 年 12 月 14 日的独立验证。研究基于 [冻结版 246cef9](https://github.com/YBEMR/paper/commit/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5) 与 [简化实验 ca19f1f](https://github.com/YBEMR/paper/commit/ca19f1f4b71e553d0ca973ab41169a1c4d057499)。六个指定工况，四种方法，40 次独立冷进程求解。未变更冻结入口、算法登记、论文和第四章。

**建议先读[中文实验报告](REPORT_zh.md)**，其中包含对是否采用 HybridCore 的判断、计时波动、适用范围及后续验证问题。

| 阅读目的 | 文件 |
|---|---|
| 比较算法与理论依据 | [求解步骤、排序依据和复杂度](METHOD_zh.md) · [HybridCore 源码](hybrid.py) |
| 核对输入和实验设计 | [复现步骤](REPRODUCE_zh.md) · [运行清单](results/design.json) · [环境](environment.json) |
| 核对每次测量 | [逐次数据](results/tables/calls.csv) · [原始回执](results/raw/) · [实际搜索输入](results/inputs/) |
| 比较交付与成本 | [解质量](results/tables/quality.csv) · [完整计时](results/tables/timing.csv) · [分阶段计时](results/tables/stages.csv) |
| 对照种子与调频 | [初始种子列表](results/tables/seeds.csv) · [提名和调频结果](results/tables/nominations.csv) |
| 核查候选生成 | [搜索计数](results/audit/search.csv) · [分层明细](results/audit/details.json) · [双场景配对](results/audit/pair_order.csv) |
| 核查两条多场景路径 | [热耦合前 384 项](results/audit/thermal_order.csv) · [独立及联选排序](results/audit/mapping_order.csv) · [交替与去重](results/audit/mapping_merge.csv) |
| 复算与验证 | [串行驱动](run.py) · [单次求解](worker.py) · [离线核对](audit.py) · [统计](summarize.py) · [一致性检查](verify.py) |

回执中的 profile 保留正式入口的 MixedPrefix384 标识。arm 标明本次实际启用的实现，counts 记录变体函数调用。给定本轮多场景结构，HybridCore 的热耦合分支与甲共用实现，加性分支与乙共用实现。四个方法均实际执行，未在方法间复用求解结果。
