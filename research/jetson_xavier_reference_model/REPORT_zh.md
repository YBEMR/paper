# Jetson AGX Xavier 可运行电热参考模型

五域动态 RC 家族、108 次第三章适用性试验及连续重载结果见 [最新研究报告](DYNAMIC_REPORT_zh.md)。本文记录此前的四区参考构造。

**本轮建成 17 个可运行的 Xavier 多节点配置及一个 CAuWS 单节点模型。** 推荐 `central_pcb` 复算 NVIDIA 的稳态设计点，用 `weak_cauws_pcb` 和四个简化的静室配置研究较慢的连续热积累。证据支持“受 AGX Xavier 官方封装参数和公开整机热拟合约束的参考仿真”。局部热容、GPU/CV 互热、实际边界与 250 ms 温度预测仍未在指定 32GB 实机上辨识。证据分级沿用上轮口径，封装条件和整机拟合约束属 B 级，局部动态属 C 级。第三章迁移暂缓，下一步的判据是同一块板卡上有独立 GPU／CV 激励、同步功耗温度和足够的时间分辨率。 [冻结资料核查](https://github.com/YBEMR/paper/tree/0d414e4cb650d29a941c7f4feaeccc8dd76b7caa/research/jetson_physical_thermal_identification) · [硬件验证记录](hardware_validation.json)

## 参考边界和模型构造

| 配置 | 结构 | 获得数值参数的依据 | 可用范围 |
| --- | --- | --- | --- |
| `CAuWS_lumped` | 单节点 | 公开的 59.3 J/K 和 0.331 W/K | 静室条件下的集总温度诊断 |
| `*_design` | CPU、GPU、CV、SoC、TTP、散热器 | 两个稳态工况约束及 0.85 K/W 的外部串联路径 | NVIDIA 散热设计示例 |
| `*_pcb` | 加 PCB 并保留一条 SoC 等效板路径，板外表面绝热 | 另核对双电阻 CFD 的 5.5 K/W 参考面，分配 PCB 有效热容 | 顶部散热设计，另考察板参与储热 |
| `*_vented` | 增加 PCB 到环境的 0.06 W/K 探索支路 | 保持顶侧结构与 5.5 K/W 板参考夹具，单测热流分担及残差 | 通风边界敏感性 |
| `*_cauws`、`weak_cauws_pcb` | 独立的静室外部边界 | 四个结区等权输出匹配 3.02115 K/W，调整散热器等效热容匹配 179.154 s | 慢动态参考，另报告阶跃形状差异 |

NVIDIA 的 $T_j$ 对应内部传感器中最高读数，TTP 对应指定板面测点。指南定义热阻分母为两点间传递的热负荷。均衡工况覆盖 CPU、GPU、DLA、PVA、DRAM，集中工况以 CPU-only 为例。本文用 CPU、GPU、CV、SoC 等效区各 25% 的热输入作为可复算代理。SoC 节点承载背景热，外部 DRAM、调压损耗以及该代理与实物区域的映射仍未校准。CPU 前处理和后处理在执行层维持固定角色，热输入合并进 CPU 节点。DLA/CV 节点代表聚合热区。热输入均按已沉积的瓦数记账。 [NVIDIA TDG §1.3.3、§3.1.1–3.1.2](https://static5.arrow.com/pdfs/2018/12/12/12/22/1/565659/nvda_/manual/jetson_agx_xavier_thermal_design_guide_v1.0.pdf#page=13) · [供电轨和温度区](https://docs.nvidia.com/jetson/archives/r35.6.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html)

将网络写成 $C\dot x=p-Kx$，$x=T-T_a$。先把 TTP 固定为参考温度，关闭板边界。等导热 $g$ 从四个结区接至 TTP，CPU 向其余三个结区的横向热导均为 $h$。等分 1 W 产生 $1/(4g)=0.35$ K/W。CPU 单独 1 W 对应 $1/(4g)+3/[4(g+4h)]=0.65$ K/W。得到每条垂直等效支路 $g=0.71429$ W/K、每条 CPU 横向支路 $h=0.44643$ W/K。其余三条横向支路可变，同时保留这两个约束。0.65 K/W 由多条热流路径共同形成。

5.5 K/W 的核对单独固定 PCB 参考面并令顶外侧绝热。以四区等功率下的最高结温计算模组到板的有效热阻，用一条 SoC 等效出口承担全部板侧热流。扣除出口前内部温差后，四种构造的该支路为 **4.931–5.190 K/W**。这是根据双电阻参考量构造的模型夹具，指南未公开这一多节点映射及完整试验边界。实际使用时的 PCB 通风支路需要独立的数据。通风敏感性中约 5.15%–5.17% 的均衡热功率经板流出，报告同时给出按模块总热与按顶部热流归一化的热阻。

| 工况 | 4 组无板外散热的热点至 TTP（K/W） | 与所列 TDG 锚点的差（K/W） |
| --- | ---: | ---: |
| 等分 25/25/25/25% | 0.3500 | 0 |
| CPU-only | 0.6500 | 0 |
| CPU/GPU/CV/SoC 为 20/35/15/30% | 0.3773–0.4090 | +0.0273 至 +0.0590 |
| 35/25/15/25% | 0.3900 | +0.0400 |
| 20/25/35/20% | 0.3771–0.4085 | +0.0271 至 +0.0585 |
| 85/5/2.5/7.5% | 0.5900 | −0.0600 |

样例工况复算 $R_{pa}=(86-50)/30-0.35=0.85$ K/W，$T_{TTP}=50+30\times0.85=75.5$°C，距离 80°C 的 TTP 限值 4.5°C。相同外部边界若保持 30 W CPU-only，该模型得 95.0°C 的结温，但仍是设计外推。外部阻值按假设的 15% TTP 到散热器、85% 散热器到环境拆分。散热器、风扇、材料接触及各功率的实物比例仍待匹配。 [边界检查](boundary_checks.csv) · [全部稳态残差](tdg_residuals.csv)

### 热容与慢模态的不确定性

公开 NVIDIA 图给出约 350 mm² 的 Xavier die 面积。硅质量比热取 700 J/(kg·K)，密度取 2328 kg/m³。局部有效面积占比和 0.10/0.25/0.50 mm 厚度为探索量，四区硅热容合计 0.0570–0.2852 J/K。TTP 用指南 75×73 mm 主接触面、代表铝物性及假设 1–2 mm 的有效蓄热厚度，得 13.30–26.61 J/K。厚度用于等效热容，实际 TTP 有热扩散结构及其他材料。PCB 三档 12/20/27 J/K 和设计散热器 26/42/55 J/K 都为条件构造。模型族范围是设定范围内的响应包络，未提供统计置信区间。 [NVIDIA GTC 第 4 页](https://developer.download.nvidia.com/video/gputechconf/gtc/2019/presentation/s9165-euclidean-distance-transform-on-xavier.pdf#page=4) · [硅热物性](https://www.ioffe.ru/SVA/NSM/Semicond/Si/thermal.html) · [硅密度](https://ssd-rd.web.cern.ch/data/si-general.html) · [逐参数证据](parameter_evidence.csv)

CAuWS 附录 A.2.1 报告的单位明确指向 $59.3\dot T=P-0.331(T-T_a)$。本文按单位重建原文净热量关系并独立复算稳态阻值和单阶时间常数。静室多节点配置使用完全独立的散热边界，令总外部阻值 $3.021148-0.35=2.671148$ K/W，以保持均衡功率下的四区平均结温增益，再由最慢极点拟合散热器有效热容。$59.3$ J/K 只直接用于单节点。多节点的总热容 68.93–78.49 J/K，归因与论文集总参数不一一对应。 [CAuWS 作者稿 A.2.1](https://ismetdagli.github.io/files/ics24.pdf#page=13)

若同时保留板路径和板热容，可以在散热器热容趋于零时消元该节点。得到的最慢时间常数下界依次为 **114.78、189.57、255.64、188.27 s**（弱、中央、强、非对称）。在固定热导和其余热容的条件下，增加正的散热器热容使最大广义热时间常数单调不减。仅弱配置可同时达到目标 179.15 s，拟合到的散热器热容为 43.57 J/K。另三组保留其设计模型和不含 PCB 的静室模型，避免用负热容抵消多出的慢动态。匹配稳态和最慢极点只固定两个量。例如 `central_cauws` 的均衡单位阶跃在 250 ms、10 s 仍分别比单节点高 0.351、0.491 K/W，1200 s 差降至 0.001 K/W。 [边界检查](boundary_checks.csv) · [波形形状差异](cauws_step_match.csv)

## 单节点升温、冷却及周期响应

全部 15 个环境温度与功率组合实算 600 s 加热及其后 600 s 零功率冷却。$R=3.02115$ K/W，$\tau=179.154$ s，95% 阶跃时间 536.70 s。35°C、15 W 时，600 s 为 78.73°C，零输入冷却到 36.54°C。35°C 环境下，以 5 W／25 W 各 30 s 周期加载，其极限循环为 77.79–82.84°C。45°C、25 W 的恒功率计算在 135.11 s 穿过 85°C，600 s 达到 117.88°C。这一结果超出参考温区，仅反映同一个定功率方程在温控作用之外的外推。模型不含温控降频、风扇变化和温度相关功率。15 个组合中，6 个在 600 s 已超过 85°C，7 个的恒定功率稳态超过 85°C，均在计算账本标记。 [升降温数据](lumped_response.csv) · [双语温度图](figures/temperature_zh.svg) · [English](figures/temperature_en.svg)

## 与冻结 P1 的物理比较

共同输入直接单位化为节点热功率，不采用各设备执行时长或功率画像。给 CPU 的 1 W 在 P1 分为 0.5 W 前处理和 0.5 W 后处理，接收温度取两节点均值。P1 NPU 与 Xavier CV 做计算热区级对照，无独立背景 SoC 输入。稳态增益的口径为温升除以对应源的沉积功率，CPU/GPU/CV 分别单独激励。这里关闭两者的温度功耗反馈，保留 P1 的原矩阵及原热容。

| 指标 | P1 冻结基线 | Xavier 中央设计加 PCB |
| --- | ---: | ---: |
| CPU 自热稳态 K/W | 9.774 | 1.500 |
| GPU 自热稳态 K/W | 12.046 | 1.500 |
| NPU 或 CV 自热稳态 K/W | 14.195 | 1.500 |
| GPU 对另一加速器的稳态互热 K/W | 2.284 | 1.100 |
| GPU→NPU／CV 单位换源后的 GPU 温降 K（0.25/1/10 s/稳态） | 2.668 / 7.010 / 9.762 / 9.762 | 0.399 / 0.400 / 0.400 / 0.400 |
| 时间常数 | 0.541–1.185 s | 局部约 0.008–0.048 s，较慢模态约 1.68、37.98、139.77 s |

四组顶部散热设计带 PCB 配置下，GPU 换源稳态温降为 0.253–0.611 K/W。与此同时，换源后的**最热节点稳态温降**为 −0.141 至 +0.010 K/W，原 P1 为 −2.149 K/W。局部 GPU 变凉时，热源接收区可能成为新的热点。多节点快模态来自几何估计和导热结构，250 ms 指的是本轮数值求解的报告时刻。 [单位源响应](unit_responses.csv) · [切换结果](switch_responses.csv) · [时模](time_constants.csv) · [换源图中文](figures/transfer_zh.svg) · [English](figures/transfer_en.svg)

相同 35°C 环境，五个 120 s 场景以 2、4、1、5、1 W 依次加载，每段按三个可比计算域等分。P1 连续与重置的全程峰温均为 65.66°C，切换刚发生时仍可见显著的短暂温差。Xavier 静室中央配置连续为 46.17°C，重置为 43.98°C。相同轮廓放大至 10、20、5、25、5 W 时，静室配置为 90.86/79.89°C，P1 的约 188.28°C 超出原模型 20–100°C 适用范围，属于公式外推，不用于平台温限判定。归档中同时保留了高档四区等分且只适用于 Xavier 的情况。 [逐阶段温度](inheritance.csv.gz) · [继承图中文](figures/inheritance_zh.svg) · [English](figures/inheritance_en.svg)

### P1 冻结功率账本的有限复放

从冻结归因档案选 D2、D3 各第一份既有排程，用原事件生成逻辑恢复 595 和 2,987 个区间。两条账本的节点输入分别是 11.2574 J 和 59.1117 J，CPU 双阶段在 Xavier 聚合为一个结区，0.3 W 外围功耗按原账本位于热网络之外，复放能耗单列。D2 为 P1 原热容，D3 按归档的 10 倍热容；共同单位热激励比较仍统一用原热容。各模型从各自空闲平衡出发，环境均为 35°C。冻结功率是在 35°C 的事件参考值。P1 原仿射功率另行复算以核对归档，其温度和能耗不用于相同输入的物理对比。

| 场景 | P1 冻结输入 | Xavier 中央设计 | Xavier 设计加 PCB | Xavier 静室匹配 | P1 原仿射反馈复算 |
| --- | ---: | ---: | ---: | ---: | ---: |
| D2 事件端点峰温 °C | 71.76 | 39.03 | 38.96 | 41.34 | 73.93 |
| D3 事件端点峰温 °C | 62.87 | 40.18 | 40.02 | 42.90 | 64.18 |

这些结果只反映热网络替换，保留 P1 的时序、节点功率和频率事件。端点峰值是区间峰温的下界。完整的 Xavier 电热实验仍需按 Xavier 的执行画像、散热边界和功耗计量重建。 [账本来源和哈希](p1_ledger_sources.json) · [复放结果](p1_replay.json) · [P1 冻结热参数](https://github.com/YBEMR/paper/blob/c721fead0290dd5cc19ff051f329ee438b75bb76/research/ch3_electrothermal_generalization/results/physical.json) · [P1 电气泛化](https://github.com/YBEMR/paper/tree/39dbf003897a7d820ef7885e534050d64bcca35d/research/ch3_electrical_generalization)

## 数值验证、实测缺口与使用决策

19 套配置（含两套对照模型）通过正热容、正热导、接地网络稳定性、能量守恒与独立增广矩阵指数复算。最大矩阵传播差约 $2.20\times10^{-9}$ °C，能量平衡残差约 $1.94\times10^{-9}$ J。单节点解析回归最大差约 $1.43\times10^{-14}$ °C。全套数值指标单独记账。

本轮重查了 CPINN-ABPI 正文、图 4 原图入口及作者公开资产索引。可读图件入口和 1 秒同步口径已确认，工作区未取得可归档原始图文件或作者同步日志，故未提取图像数值、未拟合局部动态，MAE、RMSE、峰温低估和温限误判均缺失。HaX-CoNN 的时延、Kim 与 Ha 的阶段功耗以及 AxoNN 全推理能耗按原口径保存。各来源的功耗或能耗条件不同，暂无 Xavier 独立 DLA 分域活动瓦数与现场自由逐任务调频证据。论文现阶段可使用稳态设计核对和热动力学敏感性对照，并标注构造边界、状态观测和不可辨识量。 [CPINN-ABPI §III 与图 4](https://arxiv.org/html/2505.22469v1#S3.F4) · [电气来源表](electrical_sources.csv) · [数值验证](numerical_validation.json) · [硬件验证记录](hardware_validation.json)

## 复现

在本目录运行 `python -B run.py` 与 `python -B plot.py`，依赖 NumPy、SciPy 和 Matplotlib。随附压缩账本可直接重算，无需重跑排程。由冻结归因资产重新导出两条账本时，用 `python -B generate_p1_replay.py <归因工作树>/research/platform_electrothermal_attribution`。给定节点顺序可直接求任意常功率阶跃，例如 `python -B thermal.py CAuWS_lumped --heat 10 --seconds 1 10 600 --ambient 35`。多节点输入向量以 [模型参数](models.json) 的节点顺序为准。完整复现定义见 [实验登记](registration.json)。
