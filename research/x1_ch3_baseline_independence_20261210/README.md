# X1 第三章文献基线独立性与公平性复核

- [专项复核报告](专项复核报告.md)汇总独立适配、共同候选框架和机制消融的证据及适用边界。
- [逐机制核查表](机制审计表.md)记录四篇原文、实际调用链和机制归属。
- [正式逐工况结果](tables/formal_pairs.csv)、[汇总](tables/formal_summary.csv)和[失败记录](tables/formal_failures.csv)对应同一 88 个冻结工况。
- [176 条正式运行收据](results_v3_parallel/formal)随附排程、认证、计时和参数。早期开发与串行试跑存于原分组。
- [两张矢量图](../latex/figures/x1_ch3_baseline_independence_20261210)与 [PNG 预览](figures)使用同一份结果表。

冻结依据为 `246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5`。从仓库根目录进入本目录后，可按报告复现。核验已有结果的最短路径如下。

```powershell
python -X utf8 prepare_runtime.py --repository ../..
python -X utf8 verify_receipts.py --require-formal-complete
```
