# 第四章接入精简第三章后的验证与消融

2026 年 12 月 17 日。本目录是独立研究候选，沿用[精简第三章](../x1_ch3_simplified_candidate_20261217)的完整搜索与[第四章冻结策略](https://github.com/YBEMR/paper/tree/7e2acb94788e8ae0d0f350b2dd48734ffad91a34/research/x1_ch4_freeze)的限时决策。保留论文主文件、正式算法登记及原冻结分支。

- [完整报告和论文写作建议](第四章算法迁移与精简实验.md)及[复现说明](ch4study/复现说明.md)
- [算法实现](ch4study/src/budget4.py)、[调频剪枝](ch4study/src/compact4.py)、[评分和提名规则](ch4study/src/pricing.py)
- [完整模式逐项对照](ch4study/tables/regression.csv)、[计时对照](ch4study/tables/paired_time.csv)、[独立核验](ch4study/tables/audit.csv)
- [限时结果](ch4study/tables/soft_summary.csv)、[相同工作量比较](ch4study/tables/fixed_comparison.csv)、[估时补测](ch4study/tables/reserve_summary.csv)

## 结论与使用边界

完整模式与精简第三章在 109 项登记工况中一致，其中 104 项有安全解。六项工况两轮配对，启用轨迹复用和完成时间剪枝后，合计耗时降低 14.06%。此结果来自本机预热进程，不涵盖冷启动。

限时主试验共 294 次。在六项正例下，采用容量价格和只取零价格都达标 32/36 次。在其余 98 项中固定认证两个候选并调频一次，采用容量价格的方案有 91 项能在安全约束下达到完整参考能耗的 101% 以内，采用第三章顺序有 82 项，零价格有 61 项。建议保留容量价格。单一高温工况的估时改进单列为事后试验，未替换冻结参数。

## 快速复核

在本目录下执行以下命令。仅需 Python 3.12 标准库和 sha256sum 即可还原并核对原回执、重建统计。独立物理复核及重跑所需的固定依赖见[复现说明](ch4study/复现说明.md)。

```bash
sha256sum -c SHA256SUMS
python -B restore_records.py
python -B ch4study/src/analyze.py
```

[回执索引](receipts/index.json)记录了 403 份主试验回执与 16 份补测回执的字节长度和 SHA-256。每个分片保存多份连续的 gzip 数据，须先还原再读取单个 JSON。回执中的超时与未交付结果均保留。
