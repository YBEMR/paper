# 32GB PowerEstimator 最小采集

选传统 Jetson AGX Orin 32GB，记录工具版本、日期、截图或导出、nvpmodel 模式、EMC/TPC/CPU 核数、各集群频率、温度设定（若有）、工具给出的功率名称及总功率。保持显示、PVA、ISP、编解码、I/O 等配置不变。PowerEstimator 给出 SOM 平均功率，不能证明短时峰值或 DLA 独占。[NVIDIA 工具说明](https://forums.developer.nvidia.com/t/support-for-jetson-orin-nx-and-jetson-orin-nano-in-the-jetson-power-estimator-tool/251264) · [入口](https://jetson-tools.nvidia.com/)

| 次序 | 数据块 | 关键固定条件 | 本轮状态 |
|---|---|---|---|
| 1 | 背景：两 CPU、一个 GPU / DLA 禁用或最低活动，保留 EMC | 传统 32GB、7 TPC，控制 GPU/DLA 的关闭与开启空闲；若关闭不可选，标记最低负载 | 待采 |
| 2 | CPU：两核低、中、高负载 | 1113.6 MHz，GPU、DLA 与背景等同 | 待采 |
| 3 | GPU：408、816、930.75 MHz，分别最低可设与高负载；必要时加 612 | 7 TPC，DLA 固定同一状态 | 待采 |
| 4 | DLA：614.4、1228.8、1408 MHz，分别最低可设与高负载；必要时加 1369.6 | 一个 DLA 核，GPU 固定同一状态 | 待采 |
| 5 | 即时基线对照：GPU、DLA 分别禁用与启用但空载 | 如果工具无法区分，使用硬件空载测量与时钟/门控状态同步记录 | 待采 |
| 6 | 联合：中频同开、较高频同开，并至少留一组为验证点 | CPU 负载固定；另记录原生 40 W 下 816/1228.8 MHz | 待采 |
| 7 | 热与任务：同频分别测试 A/B 两任务单独运行和并发，重复两个热稳态 | 同一 JetPack/TensorRT、INT8/输入、DLA 回退开关、时延与采能窗口。记录模块输入和已知包含关系，进行空转与忙态对照 | 待实机 |

如果频率控件只接受附近档位，记录工具实际值。生产板上用当前 nvpmodel、GPU devfreq 的 available_frequencies，以及该模式的 DLA Core/Falcon 和 EMC 可读时钟范围复核各候选组合。低负载与真正空闲各用一列。高低功耗锚点只能约束合计，“活动 A/B 独立瓦数”需使用同端口、同负载核查及计量边界独立分解。采集后的复算先拟合模块功耗，留出联合点报告绝对/相对误差和不相容点，再核验功率包络。附件 [空值登记模板](power_estimator_template.csv) 的空白功率不参加本轮仿真。
