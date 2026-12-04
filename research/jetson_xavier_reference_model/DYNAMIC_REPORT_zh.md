# Jetson AGX Xavier 动态热网络与第三章适用性

**六个八状态热网络均通过物理和数值预检，108 次正式条件仿真全部交付安全排程。** 两条 16 s 流里，Full、Load-risk 和 Ref-DP 最终能耗相同。对同一合法重载排程做 600 s 复放时，CAuWS 相容边界下的三个模型都超过了 80°C 应用预算。保留热历史比场景重置提前 105–106 s 检出越限。GPU/DLA 局部热阻排序还改变了等功率换源产生的热点温差方向。

## 五域封装和散热边界

CPU、GPU、DLA、PVA、DRAM 经各自热阻接入公共扩散节点，再接 TTP、等效散热器和进风环境。CPU 的两个执行队列共用同一集群热节点。DLA0 承担映射任务，DLA1 的空闲功耗并入 DLA 背景。PVA 和 DRAM 各有固定背景功耗。五域热源分配矩阵为单位嵌入，由热账本分别输入沉积功率。

五域均分 1 W 时，最热局部支路为 CPU，热点至 TTP 热阻为 0.275 + 0.375/5 = 0.35 K/W。将 1 W 集中至 CPU 时，该值为 0.275 + 0.375 = 0.65 K/W。三种 GPU/DLA 支路配置和两套热容规则的最大残差均低于 4×10⁻¹⁶ K/W。均衡与集中分布用于复算指南约束，实际工作负载的热分配需要分域测量。 [NVIDIA TDG 表 3-1](https://static5.arrow.com/pdfs/2018/12/12/12/22/1/565659/nvda_/manual/jetson_agx_xavier_thermal_design_guide_v1.0.pdf#page=13) · [装配、边界与残差](five_family_checks.json)

5.5 K/W 在单独的板侧参考夹具中核对。以 PCB 温度为固定参考并令外部上方散热绝热，五域等功率下，扩散节点至 PCB 的共用等效热阻为 5.425 K/W，最高结温至 PCB 响应为 5.5 K/W。六个主要模型省略板侧热导和热容，全部热量从顶部散出。存在真实板侧分流时，顶侧热流和出入口归一化分母会变化，隐藏的板热容也会改变慢极点。该简化在实际装配下的误差方向和大小尚缺测量。

| 散热条件 | 外部总热阻（K/W） | 主导慢模态（s） | 半物理依据 |
| --- | ---: | ---: | --- |
| A 官方设计参考 | 0.8500 | 100.00 | 50°C、均衡 30 W，复算 TTP 75.5°C 和热点 86.0°C。100 s 是预登记构造。 |
| B CAuWS 相容参考 | 2.6711 | 179.15 | 以静室单节点的 3.02115 K/W 和 179.154 s 为目标，用五域均分下的最热结区作为观测代理。 |

局部热容按 50 ms / R 构造主要模型，125 ms / R 做额外物理复放。缺少局部有效体积和独立快响应测量，两组均为 E 级。扩散节点取 0.5 J/K，TTP 以 75×73 mm 接触面积和假设的铝有效厚度 1.5 mm 给出 19.956 J/K。将外部热阻按 15%/85% 分给 TTP–散热器和散热器–环境，再数值求解散热器热容。主要配置的 A、B 散热器热容分别为 116.29–116.37 J/K 和 56.31–56.39 J/K。完整耦合主模型还出现 14.9–15.6 ms 的较快模态与约 0.40–0.43 s 的中间模态。

CAuWS 的 59.3 J/K 和 0.331 W/K 属于静室集总拟合。B 的约束拟合只复现稳态增益和最慢极点，主要配置的单位热阶跃在 0.25 s 仍比集总响应高 0.161–0.164 K/W，16 s 高 0.475–0.476 K/W。Orin 64GB 的约 92–123 s 只用于参考慢尺度量级。证据等级面向 Xavier 32GB，官方设计值为 B，HaX-CoNN 同型计时为 C，跨 SKU 或装配未确认的热响应为 D，条件映射、局部动态和合成功耗为 E。 [CAuWS 附录 A.2.1](https://ismetdagli.github.io/files/ics24.pdf#page=13) · [冻结 Jetson 证据](https://github.com/YBEMR/paper/tree/23c64cd5b9fda678d25748961754a2aac0644aaf/research/jetson_physical_thermal_identification) · [完整矩阵和时模](five_family_models.json) · [逐参数来源](five_parameter_evidence.csv)

## 与 P1 的物理对照

同样增加 1 W 时，原 P1 的 GPU 稳态自热是 12.046 K/W。Xavier 对称型的 A、B 分别为 1.369 和 3.190 K/W，对应 GPU 到 DLA 的互热分别为 1.125 和 2.946 K/W。把 1 W 从 GPU 迁至 DLA，GPU 自身在三套 Xavier 支路下都变凉，但最热结区的稳态温降依次为 **+0.1875、0、−0.1875 K**，反向换源时变号。P1 同方向换源时 GPU 降 9.762 K，最热节点反而升约 2.149 K。由此可见，热源迁移首先改变局部热点，跨源温差与公共慢热积累需要分别追踪。 [单位输入](five_unit.csv) · [双向换源](five_transfer.csv) · [双语响应图](figures/five_dynamics_zh.svg) · [English](figures/five_dynamics_en.svg)

两份冻结 P1 账本按原事件时长、35°C 参考功率和原始调度复放，CPU1/CPU2 功率在 Xavier 汇入同一节点。D2 和 D3 的冻结输入能量分别为 11.2574 和 59.1117 J。P1 原网络的事件端点峰温为 71.76°C 和 62.87°C，六种主要 Xavier 网络为 38.46–41.02°C 和 39.52–42.65°C。此对照固定电气事件和温度反馈口径，用来隔离热网络差异。D3 复放在 P1 侧保留原账本使用的 10 倍热容。标准化热源的 16、60、120、300、600 s 对照和轻重切换沿用 P1 基准热容。P1 高功率外推超过其适用温区的样本带标记。 [冻结 P1 热模型](https://github.com/YBEMR/paper/blob/c721fead0290dd5cc19ff051f329ee438b75bb76/research/ch3_electrothermal_generalization/results/physical.json) · [P1 电气泛化](https://github.com/YBEMR/paper/tree/39dbf003897a7d820ef7885e534050d64bcca35d/research/ch3_electrical_generalization) · [账本和哈希](p1_ledger_sources.json) · [账本复放](five_p1_ledgers.csv) · [温度继承轨迹](five_inheritance.csv.gz)

## 电气画像与接口预检

| 任务 | GPU 独立时延（ms） | DLA 独立时延（ms） |
| --- | ---: | ---: |
| GoogleNet | 1.98 | 3.68 |
| ResNet50 | 2.88 | 6.01 |

时延来自 HaX-CoNN 表 5 的 AGX Xavier 结果；复现材料登记 Xavier 32GB、JetPack 4.5.1、TensorRT 7.1.3 和 MAXN。逐引擎精度、batch、实际频率与逐层 GPU fallback 日志仍缺。仿真按单请求单样本、FP16 场景、理想 DLA0 路径登记。表中时延用于指定参考工作点，900 MHz GPU 时延从 1377 MHz 参考按逆频率外推，DLA 全程固定。DLA 的 1395.2 MHz 是官方 MAXN 上限，现场实际引擎频率和逐请求权限未经核验。Kim 与 Ha、AxoNN 的功耗/能耗来自其他计量边界，本文仅保留供追溯。CPU 前后处理、节点沉积功耗、GPU 切换能量与频档温度系数在同一份合成画像中登记。系统能耗按全部节点热量加 0.30 W 外部电负载计。 [HaX-CoNN 表 5](https://mehmet.belviranli.com/papers/ppopp24.pdf#page=7) · [作者复现材料](https://github.com/ismetdagli/HaX-CoNN) · [时钟与 BSP 保护](https://docs.nvidia.com/jetson/archives/r35.6.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html) · [电气登记](XAVIER_STUDY.json)

配额部分调用冻结的解析约束与多样化采样函数，窗口间保留能耗、排空、风险及综合排序候选。两类任务在每个 1 s 窗口内均匀交织。预估使用窗口热输入和按状态继承的下一窗热风险，正式证书逐事件积分并为区间内部峰温给出上界。全局调频适配为固定映射、固定 DLA、两档 GPU 的逐请求动态规划，用同映射初始轨迹给温度调频目标提供参考。Ref-DP 只令目标中的温度项为零，所有方法用同一个电热求解器和期限检查。这里运行的是独立的第三章机制适配，没有沿用原 P1 的原生执行二进制和事件状态格式。 [冻结算法](https://github.com/YBEMR/paper/tree/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_direct_thermal_final) · [预检证据与源文件哈希](xavier_preflight.json)

各网络和 GPU 活动热反馈模式均通过正热容、正热导、被动导热网络与耦合稳定性预检。主系列和额外热容系列的独立增广矩阵指数误差低于 3×10⁻¹⁴°C，物理检测的能量平衡残差低于 2×10⁻¹² J。按事件区间用分模态符号上界核对峰温，并用密集评价检查。八组四请求频率 DP 与 16 路穷举的目标一致。独立的两条 CPU 队列、运行前置关系、GPU 切频时间、设备映射和各请求期限均在证书里检查。应用预算和 TTP 设计限值虽都取 80°C，各自检查不同节点。软件降频和硬件急停属于 BSP 和供电管理，保留厂商阈值含义。 [数值验证](five_family_checks.json) · [算法预检](xavier_preflight.json)

Jetson Linux r35.6.4 为 AGX Xavier 按功耗模式列出以下设备保护点。AUX 是区域合成热信号，包含靠近 CV 与 SoC 的测点。实机以所用 BSP 和热区读回为准。

| AGX Xavier 热区与模式 | 软件降频（°C） | 硬件降频（°C） | 软件关机（°C） | 硬件关机（°C） |
| --- | ---: | ---: | ---: | ---: |
| CPU，10–30 W | 90.0 | 94.0 | 95.5 | 96.0 |
| GPU，10–30 W | 92.5 | 96.5 | 98.0 | 98.5 |
| AUX，10–30 W | 89.0 | 93.0 | 94.5 | 95.0 |
| CPU，max EDP | 86.0 | 90.0 | 91.5 | 92.0 |
| GPU，max EDP | 88.0 | 92.0 | 93.5 | 94.0 |
| AUX，max EDP | 82.0 | 86.0 | 87.5 | 88.0 |

[厂商 Thermal Specifications](https://docs.nvidia.com/jetson/archives/r35.6.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html#thermal-specifications)

## 有限算法实验

以离散化后的 GPU/DLA 混合服务容量设置负载，释放段占每窗 95%。轻载每秒 210 个请求，重载每秒 454 个请求，分别来自相对容量 36% 和 78% 的规划目标。任务流为 16 s 持续重载和 8 s 轻载接 8 s 重载。每个模型从同一合法轻载排程 600 s 的历史生成热状态，周期尾已排空队列，继承 GPU 当前档位和全部热节点。重置对照保持相同排程、频档和环境，从当前档空载平衡温度开始。求解预算每次 60 s，首次安全证书和所有接纳的候选按证书完成时间计。

| 方法 | 安全交付 | 1 s 截面安全交付 | 首证书时间中位数 | 最晚自然完成 |
| --- | ---: | ---: | ---: | ---: |
| Full | 36/36 | 36/36 | 0.053 s | 1.165 s |
| Load-risk | 36/36 | 36/36 | 0.053 s | 0.569 s |
| Ref-DP | 36/36 | 36/36 | 0.052 s | 0.565 s |

每个共同安全的配对中，三方法交付能耗相同。Full 全部保留初始可认证种子，最终结区峰温上界在 47.75–65.11°C，最小期限余量 11.9 ms。忽略热继承会低估最终排程峰温 3.69–12.84°C，两条短流的安全状态依然一致。Full 与 Ref-DP 的 108 个同映射候选得到相同能耗与峰温，二者均未改频。Load-risk 的搜索选中了一部分不同映射，调频在其候选上实际改变 54 个频率路径，配对能耗最多降低约 4.31%，但该批候选最终未超过共享种子。局部热阻变化可改变温度，短流数据未检出安全覆盖、最终能耗或热感知收益方向的变化。 [逐运行结果](xavier_trials_summary.csv) · [预算和配对汇总](xavier_comparison.json) · [同映射调频对比](xavier_dp_matched.csv) · [排程与温度见证](xavier_schedule_witnesses.json.gz)

### 长时重载下的安全认证

选择高 GPU 档按峰值资源负载均衡的合法固定配额，每秒重复 454 个请求，最小期限余量 30.8 ms。两种初温使用同一排程和同一电气参数，环境均为 35°C。A 的三个模型到 600 s 都可认证安全。B 的三个模型在连续和重置两种初温下均会越限，TTP 峰温上界仍小于 80°C。表中给出首次出现结温下界超出应用预算的完整 1 s 周期。

| 条件 B | 继承初温（s） | 重置初温（s） | 继承初温第 600 s 峰温上界（°C） |
| --- | ---: | ---: | ---: |
| GPU 聚热 | 275 | 380 | 83.56 |
| 对称 | 330 | 436 | 82.45 |
| DLA 聚热 | 409 | 515 | 81.34 |

例如 GPU 聚热型在 300 s 时，连续状态已经越限，重置状态仍通过证书。同一批短流中未发生的安全分类差异，出现在公共散热慢态逐渐蓄热后。热惯性和局部热阻仍是影响结论的主要待标定量。 [固定排程、门槛和初态](xavier_long_conditions.json) · [连续温度](xavier_long_replay.csv) · [中文图](figures/five_history_safety_zh.svg) · [English](figures/five_history_safety_en.svg)

## 复现与使用

依次运行 python -B five_family.py、python -B xavier_campaign.py --preflight、python -B xavier_campaign.py、python -B xavier_long_replay.py、python -B xavier_results.py、python -B xavier_figures.py。依赖 NumPy、SciPy、Numba、Matplotlib 和保存冻结第三章源文件的 Git 历史。正式运行在同一主机顺序执行，等价臂顺序按重复轮转，统一的编译和历史准备在计时外，所有求解和安全接纳在计时内。运行时间受主机、依赖和系统调度影响。50 ms 规则用于全部正式试验，125 ms 只复放物理响应。

本轮结论适用于这六个条件参考模型及登记的合成电气画像。当前尚无同一块 Xavier 32GB 上经独立负载、温度与分轨功耗复核的热标定数据，也没有逐引擎权限与 GPU fallback 的实机验证。可将 Xavier 用于检验连续热认证及选择模型后的算法敏感性。原 P1 正式实验仍提供主平台证据。
