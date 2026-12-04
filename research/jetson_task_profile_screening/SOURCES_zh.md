# 文献取数与 Xavier 准入证据

## Orin 候选数据

Archet 等的表 III 给出五个网络的任务类型、输入和 GMAC，表 IV 给出六类模拟硬件目标、十组目标与模式、两个执行路径的平均时延和能效。试验在开发套件上用 JetPack 5.1 模拟目标，执行 500 次 INT8 推理。全文未指定批大小、逐层放置日志或关闭回退的构建参数。时延取自 TensorRT 日志，功耗按引用方法估计。被引用的 TX1 方法可读取多条电源轨，Archet 正文没有明确表 IV 使用哪一条，也没有给分轨原始数据。本文存为模块等效代理。20 个 Orin 32GB 数据点涵盖 MAXN、15 W 和两路径。15 W 不是本地原生 40 W 档位数据。表中 Nano 的 10 个 DLA 缺项保留为空。 [HAL 条目](https://hal.science/hal-04186977) · [作者稿表 III–IV](https://pro.orieux.fr/assets/pdf/Archet%20et%20al_2023_Embedded%20AI%20performances%20of%20Nvidia%27s%20Jetson%20Orin%20SoC%20series.pdf#page=3) · [Rodrigues 测量方法](https://doi.org/10.1109/IISWC.2017.8167764)

由能效反推的能量为 `E[mJ] = 1000 × GMAC / (GMAC/s/W)`，再除以毫秒得到瓦数。该数值继承论文计量边界和舍入误差，保持背景与开启空闲独立记账。模型中的活动功耗在同频率上仍取冻结 PowerEstimator 锚。任务特异口径只使用文献功率的相对形状，按设备分别以原先两种任务的平均值归一。扣掉背景与开启空闲的绝对残差单列核查，无法落入锚点区间的残差仍保存。 [原 Orin 模块功耗登记](../jetson_orin32_constrained_reference/power_evidence/evidence.json)

## Xavier 独立运行与联合运行数据

| 来源 | 已提取证据 | 可用于本轮的范围 |
|---|---|---|
| AxoNN，DAC 2022 | 图 1 的 Xavier AGX VGG-19，GPU 8.5 ms / 205 mJ、混合 12.4 ms / 170 mJ、DLA 22.6 ms / 139 mJ。图 4 给出 VGG-19 卷积和池化各五种张量大小的时延与能量，本库记录图上读数。 | 论文 §5 说明所选六种网络支持两设备放置，TensorRT 7.1.3 环境下不发生 GPU 回退。图 1 的流程包含 CPU 前后处理，不能从标注分离时间与能耗。§3.2 提到 IProfiler 和离线画像，未明确能量对应的电源轨、采样频率或去空闲基准。功耗只保留在论文边界。 [作者稿](https://www.jrmcclurg.com/papers/dac_2022_paper.pdf) |
| HaX-CoNN，PPoPP 2024 | 表 5 共 10 个网络，每个保留两平台的 GPU/DLA standalone runtime，Xavier DenseNet 的 DLA 缺项留空。另提取公开 GoogleNet 和 AlexNet 层组时间、18 个 GoogleNet 标记切分示例。 | 论文表 4 给出实验软硬件口径，Orin 的内存与 CPU/GPU 配置按作者报告保留。表 5 的逐项模式、批大小、能量和放置日志未给出。公开复现实例 Xavier FP16、Orin INT8 属于实例构建设置。正文的内存争用与交接开销是联合运行的必要补充。 [表 4–5](https://stacks.cdc.gov/view/cdc/207917/cdc_207917_DS1.pdf#page=7) · [公开复现说明](https://github.com/ismetdagli/HaX-CoNN/blob/ismet-dagli/README.md) |
| Bang for the Buck，SEC 2023 | §5 / 图 4 的 Xavier NX 和 AGX Xavier FP16、INT8 归一化能耗，以及 DLA 目标回退说明。 | Xavier NX 的 DLA 目标相对 GPU 能耗约为 1.25 倍（FP16）、1.22 倍（INT8），AGX Xavier 约 1.42、1.37 倍。含 GPU fallback 的整条推理路径可能更耗能。检索的作者稿公开了归一化终值，未定位到原始耗电仪器、确切电源轨、功率采样日志或去空闲口径。这些数不能拆成 DLA 活动瓦数。 [作者稿 §5–6](https://www.cse.iitd.ac.in/~rijurekha/papers/acmsec_2023.pdf#page=6) |

AxoNN 算子图用本地原文 360 dpi 渲染定位柱顶，按纵轴线性换算。图 4 两组能量柱读同标注的 0–0.8 mJ 刻度。末端很小的柱只保留数量级，卷积时间约 ±0.025 ms、池化约 ±0.006 ms、能量约 ±0.01 mJ。张量大小是图中标记，非输入图片尺寸。原文强调卷积、激活、池化可在 DLA 内融合，这些柱形近似值不叠加成整网时延。

HaX-CoNN 公开脚本 `src/z3_solver_multi_dnn.py` 的 blob 为 `12493a0465acae8c61ad9817c24e6b86f4a7fc93`。层组变量的示例切换与内存慢化数组在原文件中标为 dummy，未导入。`output_expected/transition_results.json` 的 blob 为 `cf25cf5269ddd2eec367dd26e0445568dd872827`，保存的是公开预期输出，GoogleNet 无标记切分基线为 GPU 1.95913 ms、DLA 3.6564 ms。两类资产与表 5 单独保留。 [层组脚本](https://github.com/ismetdagli/HaX-CoNN/blob/ismet-dagli/src/z3_solver_multi_dnn.py) · [公开预期输出](https://github.com/ismetdagli/HaX-CoNN/blob/ismet-dagli/output_expected/transition_results.json)

## Xavier 热参数与频率准入

CAuWS 附录 A.2.1 确认 AGX Xavier 的拟合有效热容 **59.3 J/K** 和静止室内散热系数 **0.331 W/K**。作者运行高强度程序，读 I²C 的 die 温度与功率，用指数曲线估计。文中的 85°C 是该研究设定。按一阶集总 RC 定义，两个值对应约 3.02 K/W 和 179 s；这一换算只是对整机响应尺度的解释。论文能量平衡式用 `C` 乘净功率，却将 `C` 报为 J/K，复用时需按量纲核对。该实验没有辨识 GPU、DLA 的自热容或由各引擎到 die、导热板和环境的传递矩阵。该证据也不直接覆盖 Xavier NX。 [CAuWS 作者稿 A.2.1](https://ismetdagli.github.io/files/ics24.pdf#page=12)

| 平台 | NVIDIA R35.2.1 官方条件 | 计量与联合运行限制 |
|---|---|---|
| Xavier NX | 10/15/20 W，GPU 上限 510/800/1100 MHz，DLA 上限 900/1100 MHz，两个 DLA 核。 | `VDD_IN` 为模块输入，`VDD_CPU_GPU_CV` 合并 CPU、GPU、CV，另有 `VDD_SOC`。模块限流会节流 CPU/GPU，联合高负载下必须核验实际持续频率。 |
| AGX Xavier／64GB | MAXN 上限 GPU 1377、DLA 1395.2 MHz；30 W 上限 GPU 900、DLA 1050 MHz。默认桌面 15 W ID 7 的 DLA 上限仅 115.2 MHz。GPU TPC 可随模式改变。 | GPU、CPU、SOC、CV、DDR 及 SYS5V 有官方监测口径。CV rail 不是单独的 DLA 传感器。功率模式上限只用于锁定范围，尚需核验 GPU/DLA 并发可持频的频对。 |

两板 CPU、GPU、DLA 共享内存，TensorRT 的算子、形状与路径支持限制归因。应分开记录模式、可用频档、实测频率和可持续并发域。切换 TPC mask 可能要求重启，不能视为 1 秒发令可操作的调频。 [NVIDIA Xavier 官方频档与供电监测](https://docs.nvidia.com/jetson/archives/r35.2.1/DeveloperGuide/text/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html) · [TensorRT DLA 支持限制](https://docs.nvidia.com/deeplearning/tensorrt/archives/tensorrt-861/pdf/TensorRT-Developer-Guide.pdf#page=125)

最小补采包应固定 Xavier SKU、JetPack、散热器与风扇、温度和 EMC。每个拟用频域至少采五组同口径输入功率：模块背景、GPU/DLA 各自开启空闲、GPU/DLA 各自独立忙态。另测 CPU 前后处理及至少一个 GPU+DLA 联合高占用点作为留出校验，并记录电源轨、占用、时间戳与限流。两个候选需分别保存 batch 1、精度、输入尺寸、逐层放置与回退、串行图块交接及并发 slowdown。热辨识最少需要独立 GPU、独立 DLA 和混合阶跃，以及各热传感读数可观测性与冷却边界，分别拟合局部与整机热响应。
