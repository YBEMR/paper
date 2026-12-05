# Jetson 画像驱动的合成平台参数来源审查

## 冻结结论

实验使用公开 Xavier 执行时长锚点、厂商物理约束及研究用合成电气账本。保留全部已登记的参数值和局部热阻。本轮修订了公开时延的来源口径。HaX-CoNN 表 4 将论文中的 AGX Xavier 写为 16 GB、JetPack 4.5，附录和工件清单写为 32 GB、JetPack 4.5.1。表 5 的数值保留为 AGX Xavier 独立执行参考时长。表 5 原始测量对应的内存 SKU、实际 OPP、精度、批量及回退日志仍待核对。实验中 FP16、单请求单样本及 GPU/DLA 结果等价是固定场景假设。 [HaX-CoNN 表 4、5 与附录](https://stacks.cdc.gov/view/cdc/207917/cdc_207917_DS1.pdf#page=7) · [公开工件](https://github.com/ismetdagli/HaX-CoNN)

| 参数或机制 | 冻结值或证据 | 参数类别与适用范围 |
| --- | --- | --- |
| GoogleNet GPU / DLA | 1.98 / 3.68 ms | 直接公开的 AGX Xavier 单独执行时长。映射到高档 GPU 和固定 DLA 属条件对应 |
| ResNet50 GPU / DLA | 2.88 / 6.01 ms | 同上。时间量化后，高档 GPU 取 2.0 / 2.9 ms，DLA 取 3.7 / 6.1 ms |
| GPU 和 DLA 档位 | GPU 900、1377 MHz。DLA 固定工作点，1395.2 MHz 更新为解读上的 MAXN 上限 | 直接公开模式上限。组合和逐请求切换是仿真权限；GPU 的 900 与 1377 出现在厂商不同模式上限中 |
| GPU 低档时延 | $t_{900}=t_{1377}\cdot1377/900$，向上取整至 0.1 ms。两任务分别为 3.1 / 4.5 ms | 条件推导，逐任务基准时延不同，频率指数共同取 1。Kim 与 Ha §5.2.2 采用 ACET 逆频率估算，其任务为 YOLO 系列，表 7 包含 905.25 和 1377 MHz |
| DLA 频率响应 | 档位固定，沿用同一公开基准时长 | 场景约束。Kim 与 Ha 在其设备上探索 550.4–1395.2 MHz，无法据此拟合这两类任务的 DLA 响应 |
| 活动增量功率 | GPU 低/高档 7.5 / 12.5 W，DLA0 3.8 W，CPU 前/后阶段 1.3 / 0.85 W | 探索性合成。同档不同任务以持续时长区分活动能耗。分轨功率、共享资源功耗分摊均无新增可用数据 |
| 背景与外部电耗 | CPU 0.6 W，GPU 0.30 / 0.45 W，DLA 含闲置 DLA1 共 0.30 W，PVA 0.30 W，DRAM 0.85 W。另计模型热网络之外 0.30 W | 探索性合成。总背景 2.65 / 2.80 W，包括外部项。GPU 切换过程中仍计旧频档背景 |
| GPU 温度功耗反馈 | 参考温度 35°C，活动时低/高档斜率 0.010 / 0.026 W/K | 探索性合成。其余域与 GPU 空闲不使用温度反馈。厂商热管理说明给出温控/降频机制，分域斜率仍需同档同任务数据 |
| GPU 换档 | 0.5 ms，切换段额外 0.75 W，即 0.375 mJ/次 | 切换时间和功率为探索性合成，乘积为条件推导。GPU devfreq 列出可用频率和读写边界，逐请求生效时间、方向差异和开销没有对应测量 |
| CPU 前后处理 | GoogleNet 0.19 / 0.14 ms，ResNet50 0.23 / 0.18 ms。0.1 ms 量化后分别为 0.2 / 0.2 与 0.3 / 0.2 ms | 探索性合成时长。分别串行化前处理、后处理。Kim 与 Ha §3、§5、§6 及 AxoNN 图 1 支持保留 CPU 阶段，支持对象和时长边界与本任务流有差异 |
| DLA / GPU 资源与共享内存 | 单 GPU、单活动 DLA、两条 CPU 阶段队列，按任务前置关系连接。共享资源计入背景功率，拖慢和异构转移开销缺少独立系数 | 探索性合成约束。HaX-CoNN 并发结果表明共享内存能改变执行时间。实机硬期限推论需要同映射、同并行场景的时延上界及 fallback 核对 |
| 散热厂商参考 | 均衡/集中结区至 TTP 约束 0.35 / 0.65 K/W。独立板路径参考 5.5 K/W。设计算例外部热阻 0.85 K/W，TTP 设计温限 80°C | 直接公开参数与条件复算。本轮八节点家族只保留顶部传热路径，独立板路径用于先前核查 |
| 外边界 B | CAuWS 集总 $C=59.3$ J/K、$G=0.331$ W/K。冻结 B 外部总热阻约 2.671 K/W，匹配集总 179.15 s 慢尺度 | 原两参数属于公开实测画像拟合，SKU 和装配仍待确认。将集总目标闭合为八节点为条件推导，只约束稳态和慢极点 |
| 八节点局部网络 | CPU、GPU、DLA、PVA、DRAM、spread、TTP、sink。GPU/DLA 局部热阻使用 0.15 / 0.24375 / 0.3375 K/W 的已登记组合。主要家族局部 RC 标度 0.05 s，A 最慢目标 100 s | 受厂商边界约束的探索性合成。不同热支路工况用于敏感性对照，本轮无参数回调 |
| 温限及服务合同 | 环境和参考 35°C，五个应用结区与 TTP 限值分别 80°C。A/B 等比例，期限 35 ms，原释放规则和精度设定 | 35°C、结区预算、任务合同为冻结研究条件，TTP 限值来自设计指南。厂商 BSP 保护点另查对应热区及模式 |

GPU/DLA 同一模型的活动增量能耗由冻结功率乘以量化执行时长，并计入完整系统账本。例如 GoogleNet 参考活动增量分别为 23.25 mJ（GPU 900）、25.00 mJ（GPU 1377）、14.06 mJ（DLA），ResNet50 分别为 33.75、36.25、23.18 mJ。这些是合成画像的推导值。频率或设备变化还改变背景、队列时序和温度反馈，最终只比较完整账本。

Kim 与 Ha §6.1 使用 AGX Xavier、TensorRT 6、FP16、batch 1、YOLO 与 `tegrastats` 功耗，并在 §5.2.2 使用频率相关动态功率估算。AxoNN 图 1 在 AGX Xavier 上给出 VGG-19 三条含 CPU 前后处理的路径，GPU 8.5 ms / 205 mJ、GPU+DLA 12.4 ms / 170 mJ、DLA 22.6 ms / 139 mJ。两组证据的应用、频率和计量边界均与本轮活动增量不同，因此功耗数值只作外部旁证。NVIDIA 的 AGX Xavier INA3221 说明将模块输入、GPU、CPU、CV、DDR 和载板相关轨区分，CV 包含 DLA 与 PVA。以上证据未达到重拟合 GPU/DLA 相对能效的条件。 [Kim 与 Ha，§5.2.2、§6、表 7](https://doi.org/10.1109/TC.2022.3218991) · [AxoNN 图 1](https://ismetdagli.github.io/files/dac22.pdf#page=2) · [NVIDIA Xavier 功耗、时钟及监测](https://docs.nvidia.com/jetson/archives/r35.6.1/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html)

## 与原 P1 的差异

| 项目 | 原 P1 | 本轮 Xavier 参考场景 |
| --- | --- | --- |
| 热网络与源 | CPU1、CPU2、GPU、NPU 四节点。基准热容分别为 0.04、0.04、0.08、0.06 J/K，D3 账本另有十倍热容变体 | 一级 CPU 结区合并两个串行阶段的热量。五个输入域经 spread、TTP 和 sink 耦合。增加慢积热及分开的应用结区、TTP 限制 |
| 热作用的量级 | 原归档 GPU 单位稳态自热 12.046 K/W | 对称 A/B 的 GPU 自热分别为 1.369、3.190 K/W，GPU 到 DLA 耦合分别为 1.125、2.946 K/W。GPU 与 DLA 的相对热点依赖局部支路 |
| 时延和能耗画像 | 沿用原 P1 任务、CPU1/CPU2、GPU/NPU 画像及原适用区间 | GoogleNet / ResNet50 使用 AGX Xavier 公开时长锚点。CPU 阶段、GPU 两档和固定 DLA 采用上述独立合成账本。外置 0.30 W 仍进入能耗目标 |
| 方法与证据用途 | 用于原第三、第四章正式实验与算法 | 本轮使用单独的定需求对照与连续安全认证。结论限定于已冻结模型和候选域 |

配对复放中，D2、D3 冻结 P1 参考功率账本对应输入能量为 11.2574、59.1117 J。P1 事件端点峰温为 71.76、62.87°C，同输入在六个 Xavier 条件模型上为 38.46–41.02、39.52–42.65°C。D3 在 P1 侧保留原十倍热容，CPU 功率在 Xavier 侧聚合。这项对照隔离了热网络差异。 [冻结物理证据](https://github.com/YBEMR/paper/tree/23c64cd5b9fda678d25748961754a2aac0644aaf/research/jetson_physical_thermal_identification) · [八节点参考模型与 P1 复放](https://github.com/YBEMR/paper/tree/63548b0ca133dbe5550b4eb6430548ec5f173c7f/research/jetson_xavier_reference_model) · [CAuWS 作者稿附录](https://ismetdagli.github.io/files/ics24.pdf#page=13)
