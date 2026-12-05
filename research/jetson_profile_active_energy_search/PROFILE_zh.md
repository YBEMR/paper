# 任务特异性画像证据与冻结决定

采用 P0。GoogleNet 与 ResNet50 已有不同的公开执行时长锚点和合成活动能耗。现阶段模型将设备的活动增量功率和 GPU 温度功耗斜率同时用于两类任务，设备能效差异只通过执行时长、GPU 档位和调度轨迹表现；同档的模型相关功率、温度系数及并发影响无法由现有旁证唯一辨识。画像冻结依据下表，与后续搜索结果无关。

| 来源 | 设备、软件和场景 | 数据、测量边界与可用性 |
| --- | --- | --- |
| AxoNN，§5、图 6d/f | AGX Xavier，§5.1 报告 Ubuntu 18.04、CUDA 10.2、TensorRT 7.1.3、cuDNN 8.0.0，并说明所选网络的层均可由 GPU 或 DLA 执行。图中逐点内存 SKU、JetPack、实际频率、功耗模式、精度、输入、batch 和 fallback 日志未列出。单网络多层映射，路径随 ECT 变化 | 红/绿实线分别为对应路径的实测能耗/时长，点为估计。路径包括层间转移及程序开销，端点附近支持同一模型存在运行时/能耗权衡。ECT 横轴是约束值；频档、活动功率测点及空闲扣除字段不足以构造可迁移的分域画像。作者稿及作者发表页未找到逐点原始 CSV 与功率轨记录 |
| HaX-CoNN 表 4/5、图 5、公开工件 | Xavier 表 4 标为 16 GB、JetPack 4.5，工件标为 32 GB、JetPack 4.5.1、TensorRT 7.1.3、MAXN、Xavier FP16 示例。表 5 每条引擎实钟、精度、batch、输入及 fallback 未完全绑定。图 5 和工件同步示例涉及 GPU/DLA 并发 | 表 5 给出 GoogleNet 1.98/3.68 ms、ResNet50 2.88/6.01 ms 的 GPU/DLA 独立时长。工件提供构建和采集时长、传输、EMC/内存的流程，不能由此辨识 GPU、DLA 活动功率或待机扣除。并发证据仅作时延敏感性旁证 |
| Kim 与 Ha，§5.2、§6、表 7 | AGX Xavier，TensorRT 6，YOLO 系列，COCO2017，256×256、FP16、batch 1。CPU/GPU/DLA 频率组合。含 CPU 前后处理、并发干扰分析和 TensorRT NPU 路径限制 | `tegrastats` 测功耗，提出按 ACET 逆频率推算及频率相关动态功率估算。任务及分轨对象与本轮不同，支持条件推导和测量设计。没有目标两网络在匹配 OPP 的逐轨空闲/活动观测 |
| NVIDIA NVDLA 公开基准 | AGX Xavier Developer Kit，单 DLA，NVDLA 大配置编译器。INT8、1356 MHz，ResNet50 224×224、batch 1/8。该表未给统一对应的 TensorRT FP16 路径或 JetPack 版本 | batch 1 为 3.5 ms、283 fps。另有 411 images/s/W 能效指标，表项未绑定到同一次逐轨空闲扣除采集。INT8 数据独立记账 |
| NVIDIA Jetson Linux R35.6.1 及公开 15 W 性能演示 | AGX Xavier 厂商功耗模式表、devfreq 以及 INA3221 轨定义。15 W 图为 GPU 和两个 DLA 协同，含 GoogleNet 和 ResNet50、多 batch | 模式频率上限、可读写 GPU 边界和整机/分轨是公开资料。CV 轨涉及 DLA/PVA，协同能效含组合执行。无目标两任务匹配的独立增量轨、温功斜率或双向切换延迟/能耗 |

[AxoNN 正文](https://ismetdagli.github.io/files/dac22.pdf#page=5) · [作者出版记录](https://jrmcclurg.com/) · [HaX-CoNN 论文](https://stacks.cdc.gov/view/cdc/207917/cdc_207917_DS1.pdf#page=7) · [工件](https://github.com/ismetdagli/HaX-CoNN) · [Kim 与 Ha 全文 DOI](https://doi.org/10.1109/TC.2022.3218991) · [NVIDIA NVDLA](https://developer.nvidia.com/blog/nvdla) · [NVIDIA Xavier 电源与频率](https://docs.nvidia.com/jetson/archives/r35.6.1/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html) · [15 W 性能演示](https://info.nvidia.com/rs/156-OFN-742/images/Jetson_AGX_Xavier_New_Era_Autonomous_Machines.pdf#page=23)

| 参数 | 冻结值 | 类型 |
| --- | --- | --- |
| $d[k,r,f]$ | GoogleNet GPU 900/1377/DLA 为 3.1/2.0/3.7 ms，ResNet50 为 4.5/2.9/6.1 ms | 以 HaX-CoNN 独立时长为公开锚点，高档绑定、低档逆频率外推及向上量化为条件推导 |
| $P_{active}[k,r,f]$ | 两任务复用 GPU 7.5/12.5 W、DLA 3.8 W | 合成，各任务仍有不同的活动时长及活动增量能耗 |
| $P_{idle}[r,f]$ | GPU 0.30/0.45 W，DLA 合计 0.30 W | 合成。CPU、PVA、DRAM 和外围电耗沿用分项背景 |
| $\beta[k,r,f]$ | 两任务复用 GPU 活动 0.010/0.026 W/K，其余模型域为 0 | 合成，参考 35°C |
| 双向切换时间与增量能耗 | 两方向 0.5 ms、0.375 mJ，另记旧频档空闲项 | 合成时间、合成功率及条件乘积 |

图件旁证保留整条执行路径的读数和误差，数值不进入 P0。维持原计算和持续热容量凭证，合法历史按原八节点初态、时钟及源指纹读取。 [前轮平台参数与 P1 差异](https://github.com/YBEMR/paper/blob/d3437ee1c65d19e9678ed983ffed1922579d1185/research/jetson_fixed_demand_energy/PLATFORM_zh.md)

## AxoNN 图 6 数字化

本地作者稿 PDF 第 5 页 SHA-256 为 `6631c80fe081356f7a9dc6451933a1dba02aef7f48b826295766d9d2bdc832c2`。使用 Poppler SVG 矢量路径读取红、绿实线各折点，按标注的 ECT 横轴逐点对齐。图 6d 在 SVG 局部坐标的纵轴零点为 289.496160，上端为 34.504206，对应左右量程 50 mJ 和 8 ms。图 6f 零点为 334.507314，上端为 34.510057，对应 20 mJ 和 4 ms。采用逐点线性变换 $v=v_{max}(y_0-y)/(y_0-y_{max})$。取三局部单位（半线宽两单位加一单位标定余量），d 的数字化误差约 ±0.59 mJ、±0.095 ms，f 约 ±0.20 mJ、±0.040 ms。误差只描述几何读数。

ResNet50 图的 ECT 18 和 40 两端实测路径约为 18.88 mJ / 5.903 ms 和 40.47 mJ / 2.657 ms。GoogleNet 图的 ECT 10 和 20 两端约为 11.13 mJ / 3.057 ms 和 18.37 mJ / 1.970 ms。端部 ECT 的定义关联 all-DLA/all-GPU 能耗范围，图中实测线的逐点引擎分割位置和实际频率未给出，读数按对应 ECT 的完整路径登记。 [数字化记录与坐标](axonn_fig6.csv)
