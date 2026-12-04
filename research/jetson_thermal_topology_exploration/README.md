# 复现 Jetson 热拓扑探索

[中文报告](REPORT_zh.md) · [数值附录](APPENDIX_zh.md) · [预登记](REGISTRATION.json)

在 YBEMR/paper 的完整归档工作树进入本目录。主要依赖 Python 3.12、NumPy、SciPy、Numba、pandas、Matplotlib 和 Pillow。分核心运行使用 psutil。中文和英文绘图使用 SimSun 和 Times New Roman。冻结文件直接从同仓库的历史或相邻研究目录读取，EdgeEngine 系数使用已归档斜率表。源文件与数据指纹见 `results/validation.json`。以下命令按顺序执行，允许物理计算后独立运行持续复放和 DP 诊断。

~~~sh
python replay_study.py physics
python replay_study.py pool
python replay_study.py topology
python replay_study.py parameters
python supplement.py
python continuous.py
python dp_study.py
python campaign.py
python figures.py
python validate.py
~~~

完整对照也可读取 `results/algorithm_selection.json` 的八个模型，以 `python campaign.py --model MODEL --cpu LOGICAL_CPU` 分模型运行，最后执行 `python campaign.py --combine`。每种模型在同一逻辑核心上运行各臂。首次求解之前的共同预热和菜单构造在在线计时之外。本轮用三个互不重叠的逻辑核心分批执行。提交只归档合并后的结果、可复现证书及图件。运行时分模型检查点、验证前的试跑和 Python 编译缓存属于本地临时文件。

本轮有四类温度核查输出。精确事件复放包括计算节点及适用的原生板温，另外保留敏感性 80°C 计算节点预算。独立矩阵指数检查覆盖每种拓扑的代表性配对、DP 夹具及安全算法输出。局部温度投影是搜索和诊断的近似，认证使用连续事件。无真实板温的模型保留空白。集合分母和统计说明见 [数值附录](APPENDIX_zh.md)。
