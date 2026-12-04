# Jetson Orin NX 8GB 可行性诊断

[研究报告](REPORT_zh.md) · [数值与复现附录](APPENDIX_zh.md) · [来源和版本](SOURCES_zh.md) · [登记](REGISTRATION.json) · [中英文图件](results/figures)

使用 Python 3.12、NumPy 1.26.4、SciPy 1.13.1。绘图需要 Matplotlib、宋体和 Times New Roman。所有数值入口均只读本目录的冻结输入并写入 results。许可证随第三方原始 CSV 一同归档。

```powershell
python -I -S -B run_local.py preflight
python -I -S -B run_local.py study
python -I -S -B run_local.py sensitivity
python -I -S -B run_local.py clock_fixture
python -I -S -B run_local.py long_normalized
python -I -S -B run_local.py summarize
python -I -S -B run_local.py figures
```

预检检查 NumPy 和 SciPy 导入，拦截 Python 套接字及子进程。正式数值入口使用同一限制。使用默认受管沙箱，外部资料与本机计算分开。Python 事件审计无法验证主机其他进程及原生库流量。运行不需要 Git、API、模型下载或网络服务。

- `study` 完成条件画像、被动性、模态、整数配额和 16/60/120 s 固定排程复放。其中连续热状态采用分段常功耗闭环的矩阵指数推进，窗口接缝上仅在重置对照清除温度。
- `sensitivity` 固定电气画像，独立改变共享外部散热和局部热源响应，另核对 DLA GPU 回退的容量敏感性及局部散热主导反事实。
- `clock_fixture` 在固定映射和冻结温度轨迹下用两条最优前驱递推及全路径独立枚举评估频率评分。与冻结三因素实验共用参考温度和温度系数构造方法。本入口采用 Python 小夹具实现，第三章正式 DP 二进制与整套流程未在 NX 上运行。
- `long_normalized` 从共同候选池冻结时延回执提取 SSD 策略，以 60/120 s 的固定窗口命令重复复放。所有路径始终使用相同任务输入、相同截止期和模型内允许的频档。
- `summarize` 比较实际共同池的最低整机能耗、最低温和最低安全能耗，汇总同一排程热继承与温度重置配对。
- 电源模式代码是官方配置，不作为瞬时功率门槛。研究矩阵特别保留 GPU-only / DLA 固定顶档，用于当前无法证实的 DLA 逐任务控制。
