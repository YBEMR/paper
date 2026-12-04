# Jetson 物理参考平台公开热数据核查

**结论。Jetson AGX Xavier 32GB 最适合优先补测。三个目标型号目前均未达到温度预测模型冻结条件。** Xavier 有 NVIDIA 封装热设计依据、公开的 CPU/GPU 实测瞬态图、另一研究拟合的整机慢响应，以及 32GB 的 GPU/DLA 执行画像。两项热研究只标明 AGX Xavier，内存容量和模块料号未确认。官方封装稳态参考为 B 级，两项未确认 SKU 的公开热研究对 32GB 按 D 级使用。局部热阻、热容与 GPU/DLA 之间的热差异仍未辨识。可用于论文的是有明确边界的稳态散热预算和敏感性分析。 [NVIDIA 热设计指南 S1](https://static5.arrow.com/pdfs/2018/12/12/12/22/1/565659/nvda_/manual/jetson_agx_xavier_thermal_design_guide_v1.0.pdf#page=13) · [CPINN-ABPI S3](https://arxiv.org/html/2505.22469v1#S3) · [CAuWS S4](https://ismetdagli.github.io/files/ics24.pdf#page=13) · [HaX-CoNN S5](https://github.com/ismetdagli/HaX-CoNN)

另取得 AGX Orin **64GB** 的 898 条原始样本，复核四条电轨并复现了单节点和双节点的温度滚动预测。单节点的 CPU 留出 MAE 为 0.63°C，GPU 留出 MAE 为 2.64°C。双节点的 GPU 温度拟合对 1 s 时间对齐敏感，GPU 热容触及优化下界。该数据给出了跨型号的慢响应参考和明确的精度限制。 [原始数据、边界及误差](ORIN64_DATA_zh.md)

## 三款候选的物理证据与准入

| 候选 | 本轮核对到的证据 | 当前可用范围 |
| --- | --- | --- |
| AGX Xavier 32GB | S1 给出模组结到板与结到 TTP 的条件热阻。S3 公开 CPU/GPU 瞬态，S4 报告整机集总拟合。S5 确认为 32GB，含 GPU/DLA 执行时间。CPU 与 GPU 单独量轨，DLA 与 PVA 同属 CV。 | 优先补测。B 级约束稳态，D 级参考慢尺度，DLA 局部热网络缺标定。 |
| AGX Orin 32GB | S6 v1.1 的均衡／集中 $\theta_{jp}$ 为 0.42／1.12 K/W，$\theta_{jb}$ 为 5.5 K/W。S5 有 32GB 执行时延，S11 为 SKU 未确认的外壳实验，S12 为 64GB 同期轨迹。 | 保留为第二候选。指定 SKU 的封装数据明确，CPU/CV 与 GPU/SOC 为复合电轨。64GB 留出实验只提供 D 级参考，既有 Orin32 局部网络仍是开放构造。 |
| Orin NX 8GB | S7 v1.5 表 3-5 的 20 W 条件下 SoC $R_{jc}$/$R_{jb}$ 为 0.165／1.543 K/W。表 3-4 的 40 W 条件为 0.28／1.57。设计中以均匀 die 加热描述封装。项目 18 条 SOM W 读数来自 PowerEstimator。 | 保留备选。CPU/GPU/CV 同轨，缺指定 SKU 的同步多热区与分域激励，电热分离的测量要求最高。 |

AGX Orin v1.1 使用 NVIDIA 文件的公共镜像核对表格。下载中心登记了 v1.3，报告中的数值固定为已核对的 v1.1。Orin NX 的 20 W 和 40 W 表保留各自产品功耗与参考面，不合并为通用上界。已有 Orin32 研究的材料、几何和 PowerEstimator 参数保持其估计口径。原 P1 的 TX2 EdgeEngine 画像继续保留在原实验来源。 [AGX Orin TDG S6](https://www.mouser.com/pdfDocs/Jetson_AGX_Orin_Series_TDG-10943-001_v11.pdf) · [NVIDIA 档案 S7](https://developer.nvidia.com/embedded/downloads) · [Orin 供电轨与温控 S8](https://docs.nvidia.com/jetson/archives/r36.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonOrinNanoSeriesJetsonOrinNxSeriesAndJetsonAgxOrinSeries.html) · [Orin 外壳实测 S11](https://doi.org/10.3390/electronics15112467) · [机器人基准 S12](https://open-navigation.github.io/opennav_robotics_workload_benchmark/platforms/jetson-orin/)

证据等级相对于三个目标 SKU 记录。A 为目标板直接实测，B 为与目标板对应的官方设计资料，C 为核实同 SKU 后的公开拟合，D 为未确认 SKU 的同家族资料或其他平台资料，E 为探索假设。未辨识的值保持空白。当前取得目标 SKU 的部分电气时延数据与 B 级封装参数，三个目标 SKU 的 A 级同步热轨迹和 C 级局部 RC 拟合均缺。

## 官方 AGX Xavier 热阻和监测条件

| 数值 | 定义与参考条件 | 模型用法 |
| --- | --- | --- |
| 0.35 K/W | TDG-08981-001 v1.0 表 3-1，结到 TTP。发热在 CPU、GPU、DLA、PVA、DRAM 间广泛分布。 | 对匹配参考分布的有效热点到 TTP 稳态响应施加约束。 |
| 0.65 K/W | 同表的非均衡负载，发热集中在较小的 SoC 区域，CPU-only 是例子。 | 对集中参考激励施加独立稳态约束。发热比例、真实热流和精确边界未给出。 |
| 5.5 K/W | 同表脚注 3，模块结到板，用于商业 CFD 双电阻表示。 | 只在复现封装模型结到板参考条件时使用。PCB 到环境和 CPU 到板各有独立未知量。 |

指南把温差定义在指定测点之间，分母为两点间传递的热负荷。$T_j$ 取内部热传感器最高读数，TTP 取指南图 3-2/3-3 标示的表面测点。模块外的 HS_TIM、散热器与空气路径属于 $\theta_{pa}$。指南的 30 W、50°C 环境、86°C 计算目标均衡示例得到 $\theta_{pa}\leq0.85$ K/W 和 TTP 75.5°C，距离该示例 80°C 限值 4.5°C。三个热阻都属于封装或系统等效量。S1 表 2-1 的 30 W、MaxN 软件降频建议分别为 CPU 90/86°C、GPU 92.5/88°C、AUX 89/82°C，实际热保护应与所用 BSP、电源模式及对应测点关联，模型计算目标另行登记。 [TDG S1，第 4、6、8–11 印刷页](https://static5.arrow.com/pdfs/2018/12/12/12/22/1/565659/nvda_/manual/jetson_agx_xavier_thermal_design_guide_v1.0.pdf#page=13)

Jetson Linux r35.6.4 对 AGX Xavier 公布两个 INA3221。0x40 读取 GPU、CPU、SOC，0x41 读取 CV、VDDRQ、SYS5V。CV 包含 DLA 与 PVA，SOC 供内存子系统及其他引擎，SYS5V 供若干 I/O。采用同一电气边界单独核对模组输入、分轨之和及转换损耗，避免重复记账。Linux CPU-therm 对应 CPU 簇中央 PLLX，GPU-therm 在 GPU 中央，AUX 是靠 CV／SoC 的多个传感器最大值。AGX 另有板上 TMP451 的板温与近 GPU 远端二极管。SOC_THERM 文档给出 0.5°C 精度裕量，实际读数精度和有效刷新率仍需验收。档位以官方表的具体模式为准。MAXN 的 GPU/DLA 上限约 1377/1395.2 MHz，30 W 约 900/1050 MHz，15 W 默认 ID 7 的 DLA 上限约 115.2 MHz。程序记录运行频率、EMC、功率模式、温控和限流标记。 [Xavier Linux S2](https://docs.nvidia.com/jetson/archives/r35.6.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html)

## 实测资料与数据可用性

**CPINN-ABPI。** arXiv v1 §III-A 明确写明最大性能模式、DVFS 启用、风扇 50% 占空比。CPU 用 stress-ng，GPU 执行张量与矩阵运算，并与空闲组合。表 I 列十组 CPU 工作负载和 GPU 张量规模。298.15 K 是配置值，实测入口温度、风扇转速、散热装配、SKU、日志中的完整频档和仪器标签未随正文找到。§III-C 在统一的 1 s 间隔对齐实际功耗与温度。图 4 是 CPU/GPU 双输入、双输出的图面证据。图 8 有约 2500 s 功耗对照，表 II 的 CPU/GPU 误差 0.57/0.98 W 衡量温度到功耗的反演。HotSpot 部分是另一个模拟 SoC。此次核查 HTML/PDF、arXiv 条目、论文 DOI 10.1109/IPCCC66453.2025.11304631，并以论文名、编号、作者和文件名搜索 GitHub、Zenodo、作者网页及网页索引，未定位到作者发布的原始同步数据、代码、独立温度验证轨迹或数值 $A,B,A',B'$。arXiv 图件直链和归档受限情况见方法文件。 [正文和图 4](https://arxiv.org/html/2505.22469v1#S3) · [出版 DOI](https://doi.org/10.1109/IPCCC66453.2025.11304631) · [提取登记](METHOD_zh.md#图-4-复现登记)

**CAuWS。** 附录 A.2.1 对 AGX Xavier 跑高负载，以 I²C 读取 die 温度及功耗后拟合指数。它给出 59.3 J/K 与静止房间下 0.331 W/K，明确的风扇、环境温度、轨名、测点及采样间隔仍缺。附录原式把 C 放在净功率前相乘，按其报告单位重建标准能量平衡应为 $C\dot T=P-G(T-T_a)$。这一口径给出 $R=3.021$ K/W、$\tau=179.15$ s、95% 阶跃响应约 536.70 s。它提供可重现的整机时间尺度计算，无法映射到单一 CPU/GPU/DLA 或 TTP 热容。 [S4，附录 A.2.1](https://ismetdagli.github.io/files/ics24.pdf#page=13)

**Orin 实测对照。** S11 在温控箱及指定外壳里以 MAXN 运行，Jetson 以 1 秒记录。+40°C 箱体工况的压力测试图报告 CPU 约 99°C、GPU 约 95.6°C，并有降频与模块功耗波动。独立 YOLOv8s 推理图在 +40°C 箱体工况报告 CPU/GPU 平台约 75°C、模块稳态功耗约 19 W。与仓库 Orin32 候选的硬件、边界和激励尚未对齐。S12 的 64GB 原始日志已逐字节归档，包含四条电轨及两路温度，覆盖 Nav2/VLM 混合工况。留出段缺单域 DLA、跨热历史和独立冷却阶段。S17 的 Orin NX 实测为 16GB，且论文仅开放图表摘要，8GB 的 RC 参数仍缺数据。 [S11 外壳实验](https://doi.org/10.3390/electronics15112467) · [S12 公开原始数据](ORIN64_DATA_zh.md) · [S17 NX 16GB](https://link.springer.com/article/10.1007/s11227-026-08391-y)

**电气画像与热漂移。** S16 用 Xavier 的 INA3221 以 100 ms 记录 CPU/GPU 功耗，覆盖 CPU 的 730、1200、2300 MHz 与 GPU 的 14 档 DVFS。作者报告其训练条件范围内温度漂移对功耗建模影响较小。该研究缺少本轮所需的受控结温–功率扫描，不能给固定频档的漏电温度斜率或给出 DLA 功耗路径。 [S16 §4–5](https://doi.org/10.1016/j.sysarc.2025.103504)

## 三款设备的运行与观测边界

| 型号 | 版本和模式示例 | 传感、风扇和限温 |
| --- | --- | --- |
| Xavier 32GB | r35.6.4，MAXN GPU/DLA 上限 1377/1395.2 MHz。30 W 档为 900/1050 MHz。默认 15 W ID 7 把 DLA 上限设为 115.2 MHz。 | CPU PLLX、GPU 中央、AUX 为多个 CV/SoC 测点的最大值。quiet/cool 由 nvfancontrol 配置。TDG 的 TTP 限值、动态调频阈值、软件／硬件关机阈值分别使用对应表和测点。 |
| AGX Orin 32GB | r36.4 标准固件，MAXN / 15 / 30 / 40 W，30 W 默认 GPU/DLA 上限 612/1369.6 MHz，两颗 DLA。 | CPU/GPU、CV/SOC 热区是否可读取以运行 BSP 为准。文档的 CV0–CV2 是计算视觉区域监测，未核定一一对应 DLA 核。CPU/GPU 典型软件与硬件降频点为 99/103°C，软件与硬件关机为 104.5/105°C，检查实际设备树。 |
| Orin NX 8GB | r36.4 标准固件，MAXN / 10 / 15 / 20 W，15 W 默认 GPU/DLA 上限 612/614.4 MHz，一颗 DLA。Super 与标准档分别登记。 | CPU/GPU/CV 共用电轨；按实际 BSP 枚举热区。文档对默认非工业 Orin 记录 CPU/GPU 保护阈值。quiet/cool 的 PWM/RPM 配置随板型和 Tmargin 变化，拟合应采集实际 RPM。 |

管理权限可设置 nvpmodel 与 CPU/GPU/EMC 的系统时钟配置。DLA 档位上限与逐档运行时可控制性须分别核对。BPMP 约束、固件版本、GPU TPC 门控和热保护可改变实际频率，本轮未验收普通进程对 DLA 的逐窗时钟控制权限。 [Xavier nvpmodel/热区](https://docs.nvidia.com/jetson/archives/r35.6.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html) · [Orin nvpmodel/风扇/热区](https://docs.nvidia.com/jetson/archives/r36.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonOrinNanoSeriesJetsonOrinNxSeriesAndJetsonAgxOrinSeries.html)

## GPU/DLA 执行画像、功耗与权限

| 资料 | 核实的量 | 适用边界 |
| --- | --- | --- |
| HaX-CoNN，表 4–5 | Xavier 32GB 的 GPU／DLA 单独时延，GoogleNet 1.98/3.68 ms，ResNet50 2.88/6.01 ms，ResNet101 5.34/10.60 ms，VGG19 5.95/19.05 ms。DenseNet 的 Xavier DLA 缺项。 | 公开工具还有切分、切换时延、EMC 和联合运行画像，未给可对齐的分域功耗温度。示例脚本另有预期输出，保持与表 5 区分。 |
| Kim 与 Ha，§3、§5–6 | AGX Xavier，JetPack 4.3/TensorRT 6，FP16、batch 1。实测阶段平均执行时延和平均功耗，使用 tegrastats，按频率近似静／动态功耗。 | 全系统能耗涵盖其他组件。公开材料未给同步分轨热轨迹、传感器位置或时间基准。事先构建并加载 TensorRT engine，CPU 做前后处理，DLA 缺逐 kernel 画像。 |
| AxoNN，图 1 | VGG-19 的 GPU、混合、DLA 分别为 8.5 ms/205 mJ、12.4 ms/170 mJ、22.6 ms/139 mJ。 | 分别给整个推理路径约 24.1、13.7、6.15 W 的 $E/t$ 比值，计量边界保留论文描述。CPU 开销和确切轨口径未拆分。 |

HaX-CoNN 的 Xavier 环境为 JetPack 4.5.1、TensorRT 7.1.3、CUDA 10.2.89、AArch64。公开说明中的 `sudo nvpmodel -m 0`、依赖安装及部分 EMC 和 Nsight 采样属于管理员动作。执行时间和 DLA 硬件访问还需相容的 TensorRT engine 与设备权限。实际部署应记录所选 DLA 核、层放置、GPU fallback、传输开销和并发限制。源码公开及作者提供的复现实例不表明当前工作环境具有远程板卡或 root 访问。第三章和第四章算法与已有正式实验保留在原目录，本轮仅在独立目录归档证据。 [S5 论文表 4–5](https://stacks.cdc.gov/view/cdc/207917/cdc_207917_DS1.pdf#page=7) · [复现说明](https://github.com/ismetdagli/HaX-CoNN) · [Zenodo](https://zenodo.org/records/10225025) · [S9 Kim 与 Ha](https://snu.elsevierpure.com/en/publications/energy-aware-scenario-based-mapping-of-deep-learning-applications/) · [S13 AxoNN](https://www.jrmcclurg.com/papers/dac_2022_paper.pdf)

## 验证账本与停止条件

| 核查项 | 实际取得的结果 |
| --- | --- |
| 根据官方参数核查稳态 | 复算通过，采用指南给出的均衡示例和边界。局部自热、横向耦合和 PCB 分流仍无辨识值。 |
| 稳定性、升温、冷却和换源 | L2/L3/L4/L6 数值夹具通过正热阻/热容、被动性、稳定性、升温与换源后冷却，以及能量守恒检查。CAuWS 单节点与 Orin64 的两个拟合实例也核对了能量平衡。 |
| 温度预测 MAE、RMSE、峰温低估、安全判定 | CPU/GPU/CV/TTP 的独立验证均为 0 条。指标记为缺失。S3 的功耗预测残差和 S11 的观测峰温各自保留原口径。 |
| 公开轨迹时间留出 | Orin 64GB 单次记录的 CPU/GPU MAE、峰值低估、最大瞬时低估及延迟敏感性均已计算。898 条原始记录中有 706 条缺 GPU 温度，缺测与 GPU 利用率明显相关。 |
| 参数不确定性和快慢响应 | 所有热容共同缩放不改变两个稳态约束。等增益快模态在 1 s 可近乎重合，在 250 ms 响应可显著分离。CAuWS 提供固定条件的慢响应量级。 |
| GPU 和 DLA 热差异 | 在同样满足 Xavier 0.35 和 0.65 K/W 的两组正参数中，GPU 和 DLA 局部自热排序相反。DLA 实验输入和独立温度观测都还缺。 |

论文现阶段可表述为“以 AGX Xavier 热设计和已公开部分测量约束的等效仿真”。若要升级为 32GB 的可验证温度预测模型，先取得可核对的同步 CPU/GPU 功耗和温度的独立工况，再决定是否增加 CV／DLA 与封装慢态。分域 DLA 验证需实测 CV 轨、可用传感器以及 GPU 回退和其他耗能源。250 ms 验证还需要独立、足够快的采样。各项误差阈值应与论文温限裕量关联，在看见留出轨迹前登记。本轮的准入判定只用物理证据。

## 文件与复现

- [来源与数据可用性](source_manifest.csv)、[逐参数证据表](parameter_evidence.csv)、[机器可读配置](parameters.json)
- [拓扑与辨识条件](METHOD_zh.md)、[模型拓扑图](topologies.svg)、[最小实机测量方案](MEASUREMENT_zh.md)
- [目标平台验证账本](temperature_validation.json)、[数学和软件检查结果](numerical_checks.json)、[Orin64 原始数据和跨型号检验](ORIN64_DATA_zh.md)
- 进入本目录后运行 python -B rc_network.py、python -B fit_orin64.py 和 python -B plot_topologies.py。分别使用 NumPy/SciPy 和 Matplotlib。代码中的数值夹具只用于检查实现。
