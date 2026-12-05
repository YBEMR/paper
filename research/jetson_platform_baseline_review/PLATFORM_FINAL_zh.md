# Jetson 合成平台定型与公开证据边界

数值比较冻结为 **P0**。HaX-CoNN 的 AGX Xavier 独立执行时长继续作为两类任务的公开锚点。固定情境中的实际时钟、TensorRT 引擎实现和电源轨观测存在缺项。第 4 节的功率约束能缩小公开完整路径的组合量，暂时无法缩小当前合成 GPU/DLA 各参数的辨识范围。六套八节点热网络与 P0 的合法历史维持原归档。本轮无新版 P-Evidence。 [冻结 P0](https://github.com/YBEMR/paper/blob/40fbacdda857084b3a3d3132d4619fca8c65aa1d/research/jetson_profile_active_energy_search/PROFILE_P0.json) · [约束机器记录](PROFILE_EVIDENCE.json)

## 模型与物理来源

| 项目 | P0 取值与证据等级 |
| --- | --- |
| GoogleNet / ResNet50 | HaX-CoNN 公开独立执行原始锚点，GPU 1.98 / 2.88 ms，DLA 3.68 / 6.01 ms。其正文表 4 与工件的 16/32 GB 描述不一致。P0 将 GPU 锚点绑定 1377 MHz，并按逆频率推导 900 MHz 时延，随后向上量化。两任务分别为 3.1/2.0/3.7 与 4.5/2.9/6.1 ms（GPU 900/GPU 1377/DLA） |
| 功率与反馈 | 两任务复用合成 GPU 活动增量 7.5/12.5 W，DLA 3.8 W，GPU 背景 0.30/0.45 W，GPU 活动温功斜率 0.010/0.026 W/K。CPU、PVA、DRAM、DLA 背景及外部耗电按既有独立项记账。双向换档 0.5 ms、额外 0.375 mJ，另计旧频档背景 |
| Xavier 热网络 | CPU、GPU、DLA、PVA、DRAM、spread、TTP、sink。外部散热条件 A/B 与 GPU 聚热、对称和 DLA 聚热交叉，共六套。局部支路及比例为条件构造。厂商参考封装中均衡/集中热点至 TTP 分别为约 0.35/0.65 K/W，两者由模型归档逐项验算 |
| 外边界与温限 | A 参考 0.85 K/W 与约 100 s，B 的 TTP 到环境约 2.671 K/W、慢尺度约 179.15 s。A 是设计参考条件和模型闭合，B 使用 CAuWS 集总热证据作约束。局部瞬态与真实装配均需额外辨识。环境为 35°C，应用五结区和 TTP 各有 80°C 上限，BSP 热保护另有模式和热区定义 |
| 硬件时钟与轨 | NVIDIA 非 Industrial AGX Xavier 模式表可见 900 和 1377 MHz 的 GPU 上限，模式切换也涉及 CPU、DLA、EMC。devfreq 可查询／设定时钟边界。`VDD_IN` 和分轨代表不同计量范围，CV 轨合并了 DLA/PVA。模式标签和峰值 OPP 都无法证明运行中处在某个固定 GPU 实钟 |

热参数、物理核查和局部构造的证据等级见原八节点归档；静态设计点及慢尺度匹配尚不足以辨识两个散热时间常数之间的每个局部热容与热阻。P0 冻结的 GPU/DLA 频档、温功反馈与切换开销供条件仿真。 [原热模型](https://github.com/YBEMR/paper/tree/63548b0ca133dbe5550b4eb6430548ec5f173c7f/research/jetson_xavier_reference_model) · [时延原表](https://stacks.cdc.gov/view/cdc/207917/cdc_207917_DS1.pdf#page=7) · [NVIDIA AGX Xavier 电源与时钟](https://docs.nvidia.com/jetson/archives/r35.6.1/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html) · [前轮功耗来源审查](https://github.com/YBEMR/paper/blob/40fbacdda857084b3a3d3132d4619fca8c65aa1d/research/jetson_profile_active_energy_search/PROFILE_zh.md)

## AxoNN 的明确路径

| VGG-19 路径 | ms/图 | mJ/图 | 路径能耗除以路径时间（W） |
| --- | ---: | ---: | ---: |
| CPU 前后处理 + 纯 GPU | 8.5 | 205 | 24.12 |
| CPU 前后处理 + GPU/DLA 混合 | 12.4 | 170 | 13.71 |
| CPU 前后处理 + 纯 DLA | 22.6 | 139 | 6.15 |

最后一列是完整路径的平均比例。已知加速器路线允许把未使用的活动项置零，CPU 阶段、背景、共享内存与跨引擎开销仍须保留。论文的 AGX Xavier 实验环境包括 TensorRT 7.1.3；图 1 未为每条路径提供相互对应的频率、背景或轨记录。本轮复用图 6 的 23 个数字化读数及前轮误差范围。ECT 左右边界与实测曲线逐点引擎路由的证据不同，按 ECT 的完整已测路径登记。 [AxoNN 图 1](https://ismetdagli.github.io/files/dac22.pdf#page=2) · [图 6 数字化和误差](https://github.com/YBEMR/paper/blob/40fbacdda857084b3a3d3132d4619fca8c65aa1d/research/jetson_profile_active_energy_search/axonn_fig6.csv)

## VEDLIoT D3.3 §3.4.8 的 FP16 记录

测试对象为 Jetson AGX Xavier 32 GB DDR4-2133，TensorRT 8.4.1 与 ONNX Model Set v1。`trtexec` 测时延与吞吐，`tegrastats` 测功耗和峰值内存。报告将 LP 标为 15 W，将 HP 称为 MAXN 30 W 并列在 30 W 小节。以下保留原标签；未记录实际逐次 GPU/DLA 时钟、JetPack 或功率监控通道构成。第 38、40、42 表只报告准确率，未进入功耗等式。LP 表的 batch 1 由吞吐与时长互证。 [§3.4.8、表 37–45](https://vedliot.eu/wp-content/uploads/2024/05/VEDLIoT_Deliverable_D3.3_v1.1_submitted.pdf#page=119)

| 表 | 网络 | 模式 | 批量 | ms/批 | 运行 W | 空闲 W | 报告 mJ/图 | 条件增量 mJ/图 |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 37 | ResNet50 | LP | 1 | 5.8149 | 10.0140 | 4.000 | 58 | 34.971 |
| 39 | MobileNetV3 Small | LP | 1 | 2.5541 | 7.7921 | 4.000 | 19.9 | 9.685 |
| 41 | YOLOv4 | LP | 1 | 30.2533 | 10.9868 | 4.000 | 332 | 211.374 |
| 43 | ResNet50 | HP | 1 | 3.091 | 32.046 | 9.244 | 99.05 | 70.481 |
| 43 | ResNet50 | HP | 8 | 13.540 | 34.933 | 9.244 | 59.12 | 43.479 |
| 44 | MobileNetV3 Small | HP | 1 | 1.347 | 21.096 | 9.244 | 28.43 | 15.965 |
| 44 | MobileNetV3 Small | HP | 8 | 3.816 | 29.053 | 9.244 | 13.86 | 9.449 |
| 45 | YOLOv4 | HP | 1 | 16.426 | 36.603 | 9.244 | 601.22 | 449.399 |
| 45 | YOLOv4 | HP | 8 | 106.187 | 39.997 | 9.244 | 530.90 | 408.196 |

第 41 表报告约 0.332 J，已换算成 mJ。各条 `P_load × t/batch` 与报告的完整能耗相符，误差不超过 0.4 mJ，包括报告舍入和测量汇总误差。条件增量以该表空闲功率在对应监控边界内一并扣除一次。ResNet50 batch 1 在 LP/HP 的完整路径功率与空闲基线一起变化，实测时间与 P0 GPU 高/低档的映射条件不同。 [LP ResNet50 与工具链](https://vedliot.eu/wp-content/uploads/2024/05/VEDLIoT_Deliverable_D3.3_v1.1_submitted.pdf#page=120) · [HP ResNet50](https://vedliot.eu/wp-content/uploads/2024/05/VEDLIoT_Deliverable_D3.3_v1.1_submitted.pdf#page=122)

## 相容约束与不可辨识量

每份记录使用 $E_{path}=P_{idle}t/b+E_{CPU}+E_{accelerator}+E_{transfer}+E_{other}$。其中 $t$ 为该记录的批时间，$b$ 为 batch，采用 mJ/W/ms。VGG-19 的各路径在报告精度加上 0.5 mJ、0.05 ms 几何舍入余量。若额外假设三路共用非负背景，则其上限约为 6.19 W，由 DLA 路径的能耗／时长上界给出，其他项为逐路径非负分摊。VEDLIoT 可在背景条件下约束增量总和，例如 HP ResNet50 batch 1 的增量约 70.48 mJ 含 CPU、加速器、存储、传输等；在非负模型中某个独立分量可处于 0 至组合总和的区间。两种来源各用自己的软件、批量、时间和测量边界，未跨来源设置等式。图 6 另用已登记的路径观测区间。

这些区间有大量可行分摊。它们仍无法为 P0 的同一档 GPU 和固定 DLA 分别建立任务活动增量的可迁移区间，也无法限定 GPU 待机、温度反馈斜率及切换时间／能耗。现有 P0 的冷背景低/高档为 2.65/2.80 W（包括模型外 0.30 W），应作为模型口径对照；VEDLIoT 的 4.0/9.244 W 为其模式整路径空闲基线，不能合并或回填。
