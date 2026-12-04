# 第三章实现正确性与 NX 适配回归

[中文报告](REPORT_zh.md) · [P1 正式源码逐项审查](FORMAL_AUDIT_zh.md) · [数值附录](APPENDIX_zh.md) · [双语图件](results/figures)

第三章和第四章正式代码通过不可变提交读取。NX 回归从已归档的热网络、历史状态、候选池和认证工具加载。研究目录内的最小适配绑定 `risk`、`drain` 及其他构造字段，并允许 79.9°C 等非整数认证限值。原样保留归档代码及结果。

在研究目录中使用具有 NumPy、SciPy、Numba、Matplotlib 的 Python 3.12。若使用独立 CPU 分批，还需 psutil。P1 审查需要登记的正式版本及 NT、GEN、DP 提交对象在当前 Git 对象库中可读。

```powershell
python -I -B formal_audit.py
python -I -S -B run.py test_fields
python -I -S -B run.py nx_trial --select
python -I -S -B run.py nx_trial
python -I -S -B run.py verify
python -I -S -B run.py search_access
python -I -S -B run.py figures
```

可以在不同物理核执行互不重叠的条件。例如 `python -I -S -B run.py nx_trial --only 'L1:80,L1:79.9' --cpu 4`。计时逐次包含 NX 映射搜索、全局调频和新产生排程的连续认证。模型装载、候选整型域的预登记及数值内核校验在计时外。每完成一个条件才写入可续接标记和文件摘要，全部条件执行后汇总。原 C2 菜单诊断另行计数。

源码与图件通过后，可从 `results/validation.json` 检查零超预算及逐排程复放总量。结果中 `ordinary_dp` 仍使用热搜索作映射，差异是全局调频的能耗目标。各版本以同一热限、同一历史入口和同一连续认证判定。固定 DLA 在调频重建和完整复放时始终锁定 614.4 MHz。GitHub 归档提供双语 PNG 预览及 SVG 矢量图，绘图命令同时生成本地矢量 PDF。
