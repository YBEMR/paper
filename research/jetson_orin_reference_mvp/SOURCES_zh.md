# 完整参数及来源表

[parameters.json](parameters.json) 是可执行参数的完整副本。下表中的区间为诊断取值；它们不表示统计置信区间，也不表示制造商保证的范围。统一采用 MHz、ms、s、W、J、°C、K/W、J/K 和 GMAC/次。温差以 K 计算，与摄氏温差数值相同。原始来源和可识别性记录在同一行。

| 参数或证据 | 数值与单位 | 来源及适用边界 |
| --- | --- | --- |
| 模块 | Jetson AGX Orin 64GB | NVIDIA [S1]。硬件有 12 CPU 核与 2 DLA 核。 |
| CPU | 2 核，各 1113.6 MHz；一核前处理、一核后处理 | 频率见 [S1] 15W 模式的 CPU 上限。该模式开启 4 核。2 核和流水线角色来自本轮候选设定。 |
| GPU | 8 TPC；408、510、612、714、816、918、1020、1122、1224、1300.5 MHz | 8 TPC 见 [S1] MAXN，名义上限显示为 1301 MHz。精确频档见 [S2]，文档还列出 306 MHz，本轮无对应功耗锚点。 |
| DLA | 1 核；614.4、1369.6、1600 MHz | [S1] 三档是不同整机模式的 DLA 上限。候选笛卡尔积有 30 对，需独立核验时钟可控性、DLA Falcon 和 EMC 依赖。 |
| EMC | 3199 MHz、低负载 | [S1] 的 devkit flash 上限之一；工具低负载口径来自 [U1]。并发带宽、动态 EMC 和额外外设未单独校准。 |
| 模块功耗预算 | 60 W；额外筛选余量 0.1 W | [S3] §1.3 与表 2‑1。TMP 指稳态平均模块功耗。本轮筛选采用两引擎重叠高态并加余量，非硬件限流设定；0.1 W 来自唯一联合点的绝对差，用于诊断。 |
| 温度 | 功耗参考 70°C；环境 25、35、45°C；结温研究上限 80°C | [U1] 和任务书。 [S3] 表 2‑1 的 TTP 最大工作温度也是 80°C，但其 SoC 推荐温限为 99°C，两者属于不同温度量。 |
| 公共参考及 CPU 功耗 | 11.4 W；CPU 中、高负载相对增量 0.2、0.4 W | [U1]。两个 CPU 角色按平均占用线性分摊增量，峰值筛选总计 0.4 W。0.2 W 对应本模型中的聚合占用 50%；工具的实际中负载档占用未知。 |
| GPU 低/高档功耗增量 | 408: 4.7/7.1 W；612: 6.9/11.0 W；816: 10.4/17.2 W；1020: 15.6/25.9 W；1300.5: 26.4/44.7 W | [U1]。曲线按频率分段线性插值，频率以表中范围为界。 |
| DLA 低/高档功耗增量 | 614.4: 1.2/1.6 W；1369.6: 2.2/3.6 W；1600: 3.0/5.4 W | [U1]。三档都直接读取锚点。 |
| 中档与联合点 | GPU 816 MHz 中档 15.2 W；DLA 1369.6 MHz 中档 2.8 W；二者加 CPU 联合高档 32.5 W | [U1]。中档用于检查功率排序，无工具忙占比故不拿来拟合时间利用率。联合点用于检查模块功率加法。 |
| 一次推理的负载与时延 | A，ResNet50，3×224×224、4.2 GMAC，MAXN 0.79/1.64 ms，15W 3.76/2.05 ms；B，ResNet34‑SSD，3×1200×1200、216.8 GMAC，8.20/29.40 ms、59.50/59.80 ms；M，MobileNetV2，3×224×224、0.39 GMAC，0.49/1.04 ms、1.83/1.87 ms | [S4] 表 III、IV；每对为 GPU/单 DLA；JetPack 5.1、INT8、500 次。论文的 TensorRT 日志时延未细分此处采用的前/后处理、交接及分层执行归属。1 MAC 如按乘和加各计一次，可记作 2 operations；本模型直接使用时延，无 FLOP/TOPS 换算。 |
| 论文能效，GPU/DLA | A MAXN 151/138、15W 106/188；B 485/374、328/369；M 30.4/22.1、21.9/22.5，单位 GMAC/J | [S4] 表 IV。该论文功率是其方法下的估计，转换为每次推理能耗后作旁证，不与这里分项模块增量或 [S5] 的加速器功耗单独拟合。 |
| 模型覆盖和 fallback | 纯 DLA 假定；额外 GPU 占用 0、5%、15% × 同档 GPU 主处理时间。并行资源占用独立或统一放大 15% | [S5] [S6]。NVIDIA 对通用示例列出 ResNet50 的 Top‑K、SSD‑ResNet34 的 NMS 为 GPU 层；准备脚本另给出重写模型后不带 allowGPUFallback 的 DLA 命令，其中 ResNet50 为 batch=2。两类证据可以并存，实际由图、TensorRT 和构建参数决定。资料未证实 [S4] 同一引擎逐层归属，MobileNetV2 同样未核证。额外 GPU 占用与并发放大是诊断情景，实际需要逐层日志与联合占用。 |
| NVIDIA DLA 外部性能对照 | 模式顺序 MAXN/50W/30W/15W；SSD‑ResNet34 83/76/74/36 images/s（bs=1）；ResNet50 2037/1948/1928/1072 images/s（bs=2） | [S5]，JetPack 5.1.1，两个 DLA 合计吞吐，不换算成本文单请求时延。Dense SSD‑ResNet34 的 DLA/GPU images/s/W 比 3.7、3.0、2.7、4.1；ResNet50 的比较另有 batch 差异。 |
| GPU 性能形状 | 指数名义为频率 1、TPC 1；频率 0.75/1.15，TPC 0.65/1.15 单因素 | [S1] [S4] 锚定两个整机模式、按假设分解频率敏感和恒定项。固定 8 TPC 时 TPC 指数对本轮筛选无影响。 |
| DLA 性能形状 | 逆频率名义指数 1；0.6、1.4 以同两模式锚点重拟合 | [S1] [S4]。频率响应仍为插值模型，EMC、Falcon、引擎调度等因素可能共同随整机模式变化。 |
| CPU 前/后处理 | A 前处理 1 ms（0.3、2），后处理 0.3 ms（0.1、1）；B 前处理 3 ms（1、10.51），后处理 1.5 ms（0.3、5.34） | [S10] 的不同 AGX Orin 视觉管线给出约 10.51/5.34 ms 的前后段对照。A/B 实际前后处理依赖模型图、输入内存与处理实现。用候选范围检查瓶颈，且无跨 GPU/DLA 模型迁移或隐藏批处理。 |
| 交接 | A/B 合计 0.10/0.30 ms；另试 0/0、0.20/1.10、0.40/2.20 ms | [S8] 说明传输、提交与计算的计量口径，[S9] 公开日志给出其他推理引擎约 0.013–2.145 ms 的示例 H2D 均值，另有 D2H。此模型把两端交接计入引擎占用；同一任务合计时间对两设备先用相同候选值。 |
| 调频等待与切换能耗 | 固定基线无切换；压力诊断每启用引擎每秒一次，等待 0.1/1/5 ms；在 5 ms 下附加 0.5/5/50 mJ 每次 | [S11] 仅提供 Orin Nano CPU/GPU/EMC 尺度的旁证（阻塞通常 <0.1 ms，GPU 新点约 5 ms）。本轮把等待全部计作资源不可用。切换能耗无实测支撑，仅为情景，最大值相当于 5 ms 内额外 10 W/引擎。 |
| 功耗投入 | 已开启空闲增量 = 低档增量 × 0.5；另试 ×0、×1。名义未用设备的增量为零，还检查保持开启 | [U1] 锚定低/高档，无法唯一确定空闲。高态与基准差决定忙占比斜率，中/低工具标签不可当作空闲测量。 |
| 热源分配 | 背景 11.4 W 按 CPU/GPU/DLA/TTP = 15%/10%/5%/70%；另测 0/0/0/100 与 20/30/10/40%；各模块增量局部占 65%（35%、100%），其余入公共 TTP | [S3] 对工作负载空间分布有定性解释。具体比例是候选参数，任何情景均守恒。 |
| 稳态热阻 | 手册 θjp 0.36/0.77 K/W（均衡/不均衡）；模型单条局部分支 0.565 K/W（0.36、0.77）；plate 到环境总热阻 0.58 K/W（0.40、0.85）；五节点串联分配 20%/80% | [S3] 表 3‑1 及 §3.2.1，0.58 K/W 是 50 W、50°C 环境设计算例的散热器要求；θjp 是按总模块功耗归一的有效值。模型借用其数值量级供局部分支扫参，没有把有效值等同于芯片局部实测阻值。忽略板侧并联通路，作为全部模块热进入主散热路径的等效假设。 |
| 热容和时间 | 四节点 CPU/GPU/DLA/TTP 为 2/3/2/35 J/K；五节点另显式建散热器，CPU/GPU/DLA/TTP/散热器为 2/3/2/8/60 J/K；整体 ×0.5/×2 | [S7] [S12] 提供外部热轨迹尺度，无法辨识本配置热容。这里使用秒级芯片瞬态加公共热惯性的候选网络。四/五节点固定 R 与稳态相同，动态差别由 C 与串联分配产生。 |
| 温度依赖功耗 | 固定功耗 α=0；情景 α=0.001、0.003 K⁻¹，对每个节点采用 P(T)=P70×[1+α(T−70°C)] | 参数取值为小信号诊断，分别对应 10 K 升温下功耗总比例 +1%、+3% 的上界。只有一个 PowerEstimator 参考温度，无法拟合泄漏斜率。 |
| 负载及时间诊断 | 每 1 s：A 60、B 20/60/100；M 按 60 次/s 替换 A。1,800 s 持续；120/120/360 s 轻→重→轻；20/40/60/80/100/120/600 s 同一重载对比不同初温；FIFO 20 个窗口 | 任务书及用于观察稳态和快慢尺度的仿真设置。窗口内只约束资源占用，FIFO 证据无应用截止期和到达抖动。 |
| 联合压力情景 | 较弱散热 0.85 K/W、局部分支 0.77 K/W、增量 100% 局部；该组合另加 α=0.003 K⁻¹。运行时联合情景为 15% fallback、15% 并发放大、交接 0.20/1.10 ms | 取自独立情景的高侧参数，检查单因素结论能否合并。数值不是估计置信界。 |

## 核查来源

- **[U1]** 用户提供的第二、三轮 PowerEstimator 采集摘录，列于任务书 §3。采用该摘录逐点转录和重算。本轮可用证据为任务书数表，缺少原始导出/工况记录；对两轮各自配置、标签占用及所有联合组合不作额外推断。[NVIDIA PowerEstimator 说明](https://forums.developer.nvidia.com/t/support-for-jetson-orin-nx-and-jetson-orin-nano-in-the-jetson-power-estimator-tool/251264)
- **[S1]** NVIDIA Jetson Linux r35.3.1 Developer Guide，Jetson AGX Orin 64GB NVP Model Clock Configuration，和论文年代接近。核对两种 flash EMC 上限和 MAXN 的频率/TPC 配置。[Power and Performance](https://docs.nvidia.com/jetson/archives/r35.3.1/DeveloperGuide/text/SD/PlatformPowerAndPerformance/JetsonOrinNanoSeriesJetsonOrinNxSeriesAndJetsonAgxOrinSeries.html)
- **[S2]** NVIDIA Jetson Linux r36.5 Developer Guide，Configuring GPU Clocks 表的可用频率，原单位 Hz。[Clocks](https://docs.nvidia.com/jetson/archives/r36.5/DeveloperGuide/SD/Clocks.html)
- **[S3]** NVIDIA TDG‑10943‑001 v1.1，§1.3、表 2‑1、图 3‑1、表 3‑1、§3.2.1 算例。[Thermal Design Guide](https://www.mouser.com/pdfDocs/Jetson_AGX_Orin_Series_TDG-10943-001_v11.pdf)
- **[S4]** Archet 等，2023，Embedded AI performances of Nvidia's Jetson Orin SoC series，表 III–IV、§III–IV。HAL 落地页受访问保护，本轮从含相同 HAL 编号的作者 PDF 核查数据。[HAL 条目](https://hal.science/hal-04186977) · [作者归档 PDF](https://pro.orieux.fr/assets/pdf/Archet%20et%20al_2023_Embedded%20AI%20performances%20of%20Nvidia%27s%20Jetson%20Orin%20SoC%20series.pdf)
- **[S5]** NVIDIA DLA‑SW，模型准确率表的 GPU 层、Orin DLA Dense performance、Power Efficiency，及配套准备命令。[官方基准](https://github.com/NVIDIA/Deep-Learning-Accelerator-SW) · [模型准备](https://github.com/NVIDIA/Deep-Learning-Accelerator-SW/blob/main/scripts/prepare_models/README.md) · [算子表](https://github.com/NVIDIA/Deep-Learning-Accelerator-SW/blob/main/operators/README.md)
- **[S6]** NVIDIA TensorRT Working with DLA，支持 FP16/INT8 的算子限制、loadable 与 GPU fallback。[官方文档](https://docs.nvidia.com/deeplearning/tensorrt/11.5.0/inference-library/work-with-dla.html) · [trtexec 源仓库文档](https://github.com/NVIDIA/TensorRT/tree/main/samples/trtexec)
- **[S7]** *Ambient Temperature Impact on the Thermal Behavior and Power Consumption of the NVIDIA Jetson AGX Orin in an Outdoor Enclosure*，§3.3、图 4、6–9。MAXN 下每秒记录 tegrastats/jtop 并公开曲线。+40°C 名义环境下，压力测试芯片前约 30 min 升温较快，约 150 min 触及热调节，此时存在箱体、风扇与环境漂移影响；YOLOv8s 在约 19.1 W 时平台约 75°C。这里只采用曲线所明示统计和事件时间，不反推本机局部 RC。论文未提供逐秒文件直链。[论文](https://www.mdpi.com/2079-9292/15/11/2467)
- **[S8]** NVIDIA TensorRT Benchmarking，分列 Enqueue、H2D、D2H、Compute 和 Host Latency。[官方文档](https://docs.nvidia.com/deeplearning/tensorrt/latest/performance/benchmarking.html)
- **[S9]** Jetson AGX Orin 社区 trtexec 输出示例，其他网络和设置，提供交接量级。均值 2.145 ms H2D、0.088 ms D2H 为第一例；均值约 0.013 ms H2D 为第二例。[示例一](https://forums.developer.nvidia.com/t/performance-discrepancy-python-api-vs-trtexec-on-jetson-agx-orin-board/258856) · [示例二](https://forums.developer.nvidia.com/t/error-loading-trt-model/307143)
- **[S10]** UTRGV University Transportation Center for Railway Safety，*GIS-based Spatial Pattern Analysis of Traffic Accidents in Lancaster County*，§4.5 表 4，Jetson AGX Orin TensorRT/C++ 图像管线。用途是 B 类主处理之外的时间量级旁证。[报告 PDF](https://www.utrgv.edu/railwaysafety/_files/documents/reports/o7cy24_track-intrusion-detection-and-track-integrity-evaluation_year-2_091925.pdf#page=17)
- **[S11]** *Beyond CPU-GPU Frequency: Memory-Clock and Tail Effects in Edge Inference Latency Estimation*，预印本 arXiv:2606.16106。[预印本](https://arxiv.org/abs/2606.16106)
- **[S12]** Open Navigation Robotics Workload Benchmark，AGX Orin 64GB 的 900 s max-power 运行。公开页面由每秒采样生成，整体板输入平均 31.34 W、CPU/GPU 最高 63.10/61.40°C。公开表未给该段可对齐的环境阶跃；本轮核查网页统计，原始 CSV 下载未成功。[基准页面](https://open-navigation.github.io/opennav_robotics_workload_benchmark/platforms/jetson-orin/) · [CSV 来源](https://open-navigation.github.io/opennav_robotics_workload_benchmark/data/csv/max_power__jetson_orin.csv)
