# Jetson 画像驱动的合成异构平台立项补证

## 决策

**保留论文原题目及完整系统总能耗最小化目标，停止在当前画像上启动新的热感知算法设计或正式计时对照。** 现有证据能够解释温度为何可能改变能效排序，也能复现同一映射、同一频率计数下的周期安全差异。实测排序反转来自 TX2 的板级或电源轨数据。Xavier 定期安全替代来自合成配置，且在预登记扰动下不能保持安全或期限。完整能耗排序加连续认证的强基线在本轮所有有解工况均直接找到共同池最优。

任务释放、请求数量、精度、逐请求期限、CPU/GPU/DLA 资源互斥、频率切换及连续热安全均为硬约束。安全覆盖和证书工作量用来解释结果，持续容量只用于冻结负载。原 P1 及历史实验保留。本轮使用公开画像和热物理约束驱动的仿真。

## 画像来源与筛选

| 来源 | 可直接使用的证据 | 计量边界与缺口 |
| --- | --- | --- |
| Kim 与 Ha，IEEE TC 2023 | AGX Xavier，JetPack 4.3/TensorRT 6，COCO2017 val、FP16 单张，GPU 675.75–1377 MHz、DLA 550.4–1395.2 MHz。报告固定频率下空闲功耗测量和动态功耗建模方式 | tegrastats 采样。JEDI 对 YOLO 网络部分激活做兼容替换。同构形、同频率和同精度下的逐任务分轨温扫数据缺失。 |
| HaX-CoNN，论文 Table 5 及固定代码提交 | AGX Xavier 和 AGX Orin 的逐网络 GPU/DLA standalone runtime。代码记录 Xavier JetPack 4.5.1、TensorRT 7.1.3 示例和并发干扰 | Table 5 各行精度、batch、实际频率、逐层设备及回退标志未公开。示例输出与论文表单独登记。 |
| NVIDIA DLA-SW 与 TensorRT | JetPack 5.1.1 下 Orin 64GB 的双 DLA 吞吐量。TensorRT 明确允许在开启标志时将 DLA 不支持的层回退至 GPU | 双 DLA 批量吞吐的倒数不能换算为单请求时延。Xavier 的频率约束和软件能力来自既有物理证据、版本化 DLA 指南和 HaX 独立时延。 |
| EdgeEngine | 固定公开提交中三个任务的 42 个 TX2 数据文件。可使用 GPU/CPU/EMC 频率、样本时间、观测温度和多条电源轨 | TX2 有板级与分轨读数，未找到配对空闲阶段和 DLA 路径。仅将其作为跨型号响应方向证据。 |
| Archet、AxoNN、Bang for the Buck | Orin 同套实验中可由 GMAC 与 GMAC/s/W 推导模块等效能量。Xavier VGG-19 的 GPU/DLA 管线图读数是 8.5/22.6 ms 和 205/139 mJ。另有归一化 Xavier 能量比较 | Orin 的分轨口径与回退未充分说明。AxoNN 管线含 CPU 前后处理，不能分配成局部瓦数。归一化 DLA 目标可能含 GPU 回退，不能作为单 DLA 测量。 |

同一测量协议内部做异构能效判断。Archet 的 20 组可配对 AGX 32GB/64GB 网络与模式中，模块等效能量排序为 GPU 优 13 组、DLA 优 7 组。AxoNN 的同一 VGG-19 管线在所报条件下 DLA 能量较低。两组来源证明排序依赖任务、平台和口径；本轮未将这些能量附到 HaX 的时延上。

- [Kim 与 Ha，DOI 10.1109/TC.2022.3218991](https://doi.org/10.1109/TC.2022.3218991)
- [HaX-CoNN Table 5](https://stacks.cdc.gov/view/cdc/207917/cdc_207917_DS1.pdf#page=7) · [固定代码与数据入口](https://github.com/ismetdagli/HaX-CoNN/tree/87f5f25e6571ae04b577d1c38ddd241ffacab983)
- [NVIDIA DLA-SW](https://github.com/NVIDIA/Deep-Learning-Accelerator-SW#orin-dla-performance) · [TensorRT 8.6.1 DLA 指南](https://docs.nvidia.com/deeplearning/tensorrt/archives/tensorrt-861/pdf/TensorRT-Developer-Guide.pdf#page=125)
- [EdgeEngine 固定公开提交](https://github.com/DependableSystemsLab/EdgeEngine/tree/5a09503b0ebfddb2e6c995df1bdaa9630537dc63) · [Archet 作者资料](https://hal.science/hal-04186977) · [AxoNN 作者稿](https://www.jrmcclurg.com/papers/dac_2022_paper.pdf) · [Bang for the Buck 作者稿](https://www.cse.iitd.ac.in/~rijurekha/papers/acmsec_2023.pdf#page=6)

[109 条统一画像证据](public_profile_evidence.csv) · [来源定位与原始文件清单](edgeengine_sources.json) · [同源异构能效排序](source_device_orderings.csv)

## 温度是否足以改变能耗决策

以任务、batch、CPU/GPU/内存频率完全匹配为键，3,384 条 TX2 推理块汇总形成 1,692 对。每条块采用推理时长中位数和稳定段功率均值，参考能量为 `E=P_mean × t_median`。比较频率排序时固定 CPU 和 EMC，只比较两组环境共同观测的 GPU 频率。相同测量组内最省电频率在 25°C、70°C 的环境端点会变化。

| 能量口径 | CPU、EMC 和任务固定的分组 | 最省电 GPU 频率变化 | 两端相对于另一档的差均至少 1% |
| --- | ---: | ---: | ---: |
| TX2 板级 | 162 | 55 | 2 |
| TX2 GPU 电源轨 | 162 | 81 | 17 |

表中组别共享源数据点，比例不作为独立统计置信度。温度坐标分别使用环境设定值和 GPU 传感器起止均值。35、50、65、75、80°C 诊断附上每条数据实测区间。环境 75、80°C 均为条件外推，传感器轴按配对区间逐条标注。CPU 电源轨随 GPU 传感温度的变化是条件相关性，未辨识 CPU 本体的局部响应。TX2 证据不足以区分同一设备的忙态与空闲态温敏性，也无法供给 Xavier DLA 与 GPU 的温敏对照。

仿真的单任务执行能量诊断使用每档量化时长、增量参考功耗和局部温升的线性增量。GPU 的温度相关项为 `t×β×(T−35)`，DLA 和各档空闲功耗使用冻结常数；这是原模型假设。完整排程用事件积分计算固定背景、设备活动、温度反馈、CPU 前后处理、旧档空闲及切换增量。不能把任务持续时间内的设备功耗单项当作完整系统能耗。

[温度诊断数据](source_temperature_diagnostics.csv.gz) · [频率排序](source_frequency_rankings.csv.gz) · [最优频率改变](source_optimal_frequency_shifts.csv) · [每任务合成表达式](simulated_task_energy.csv) · [排序图](figures/source_rank_reversals_zh.svg)

## 冻结配置与固定服务诊断

| 画像 | A / B | GPU 参考时长（ms） | DLA 参考时长（ms） |
| --- | --- | --- | --- |
| P0 回归 | GoogleNet / ResNet50 | 1.98 / 2.88 | 3.68 / 6.01 |
| P1 | ResNet18 / CaffeNet | 1.37 / 2.26 | 2.81 / 5.51 |
| P2 | GoogleNet / ResNet101 | 1.98 / 5.34 | 3.68 / 10.60 |

P1 按排除回归任务后已报双设备结果的两项最短 GPU 时延选择。P2 采用 HaX 并发实例中的 Xavier 任务对。画像只借用同一论文表内的 standalone 时长。GPU 实际低频时间按冻结的反比公式生成，向上量化为 0.1 ms。任务前后处理及其各自独立 CPU 资源、GPU 900/1377 MHz、DLA 固定档、增量功耗、档位空闲功耗、GPU 温度反馈和切换 0.5 ms/0.375 mJ 均沿用原类标槽位。两设备可独立执行是仿真路径定义。实际 DLA 引擎需关闭 GPU fallback 编译并用 inspector 与并发追踪核验。名义并发不额外延长执行时间，压力复核对两引擎活动时间统一增加 5% 作为探索性保守代理。

使用 GPU 聚热 B 的冻结八节点热网。结区和 TTP 的 80°C 连续温限分别检查。环境 35°C，35 ms 相对期限，等比例任务，16 秒固定服务。基准 H600L、H120、Hnear 的既有温度和实际 GPU 档位全部作为入口状态记录。不同画像出于执行时长差异，按同一个时间容量松弛比率对预登记请求速率进行偶数缩放。同一工况内的请求、采样相位、精度、时限和硬件约束完全相同。

| 画像 | 轻／中／重／近边界（请求/秒） | 近边界候选安全数／时序合法数 | 近边界最低完整安全能耗（16 秒） |
| --- | --- | --- | ---: |
| P0 | 210 / 330 / 454 / 470 | 4 / 56 | 230.527 J |
| P1 | 268 / 420 / 578 / 600 | 0 / 52 | — |
| P2 | 138 / 218 / 300 / 310 | 264 / 316 | 226.384 J |

全量为 **4,517** 条时序合法排程，4,361 条连续安全、156 条确认超温。11 个有安全候选的工况，完整能耗最优候选均安全。P1-N 的共同池全超温；此结果不覆盖完整映射及顺序域。最低参考能耗、最低完整能耗、最低完整安全能耗以及最小证书峰温上界在卷中分列，最低峰温仅作解释。绝对能耗对比限定在同一工作量；不同画像之间请求或任务不同。完整域下界采用最便宜独立任务路径、固定 CPU 阶段和最低背景功耗的松弛，区别于共同池内经连续认证的精确最优。

[冻结工况及释放哈希](workloads.json) · [完整安全能耗与裕量](common_summary.csv) · [候选及证书](common_pool.json.gz) · [绝对松弛下界](relaxed_energy_bounds.csv) · [安全覆盖图](figures/common_candidate_safety_zh.svg)

## 三项机制及强基线

**A. 相同映射和频率计数下的顺序。** 复用 470 请求/秒路线，在 8 个连续 GPU 请求内枚举 256 个频率序列并冻结其余请求。共有 100 项时序合法，按 A/B 类在低频 GPU、高频 GPU、DLA 三路径的计数分组，两组同时含安全及确认超温排列。费用较低的一组包含 17 个排程，其中 16 个周期安全、1 个超温。普通完整能耗最优为 14.416927 J、周期峰温 80.005326°C。最小安全代价为 **0.000821 J/周期**，安全替代为 14.417748 J、79.911206°C。另一组的最低代价为 0.000818 J/周期。原普通排程在 Hnear 继承后的 16 秒可安全完成，早先的周期超温证据仍成立。周期初值和 16 秒继承历史是不同问题。

**B. 参考能耗与温度反馈。** 在相同映射、入口频率的 80 组对照中，参考能耗排序与完整能耗排序经同一认证均选到同一条安全排程。关闭反馈只影响消融排序口径；最终温度与能量均由完整模型复核。TX2 观察到的排序反转没有被直接迁移成这些任务的 Xavier 功耗系数。

**C. 跨场景热状态。** P2 的轻、重各 60 秒，两种顺序分别处理完全相同的 26,280 个请求，从同一 H240 入口继承温度与时钟。每种顺序枚举共同菜单中的 100 条链。轻→重为 100 条安全，重→轻为 60 条安全。逐场景与全时域连续热约束优化分别取得完全相同的安全最优，每种顺序的总评价时长均为 120 秒。两种顺序的最优能耗各为 1,287.683 J、1,289.822 J。未观察到逐场景最低安全能耗的前缀挡住后续原本可用的低能耗安全候选。

Reference 按参考能耗，Energy 按完整能耗，Repair 优先在完整能耗首选的配额和频率计数近邻（距离不大于 8）修复，再回到同一剩余域。Thermal 使用端点已确认超限的必要条件筛查后按完整能耗排序。附加强基线 Energy+endpoint_gate 享有相同的低成本筛查。使用 1、4、16、64 和全部证书计数截点对照。Energy 和 Repair 在全部 11 个可交付工况的第一份连续证书即达到共同池最优，因此 Thermal 无可核验的独立改进。空池不给虚构能耗。首份安全时间、达到质量的时间和端到端认证开销没有正式计时结果；当前指标只有证书计数、质量达到的证书位置及跨场景诊断的线程用时。共同域的最小能耗后验排序是强诊断对照。

[同计数片段](same_count_fragment.json.gz) · [固定映射消融](temperature_ablation.csv) · [跨场景](cross_summary.csv) · [强基线与安全能耗质量](baseline_diagnostics.csv)

## 物理不确定性与立项门槛

共 9 个近边界或历史安排 ×11 个登记扰动，保持请求及映射/频率顺序，采用同一观测入口温度进行反事实复核。包括执行时长和切换各 +1 tick、加速器活动功耗 ±5%、反馈 ×0.5/×1.5、并发时长 +5% 上界代理和冻结的其他 B 型局部响应。扰动幅值属于确定性探索。0.1°C 是预登记的研究裕量下限，没有统计置信度含义。

同计数最优安全替代的名义周期裕量约 **0.0888°C**。GPU 或 DLA 执行增加一刻度、切换增加一刻度即无法通过时序认证。活动功耗 +5% 时周期峰温 **81.7558°C**，温度反馈 ×1.5 时 **80.7178°C**。这两个扰动下的 16 秒回放仍安全，再次显示短时与周期结论必须分开。全部被测安排均未通过整个探索网格的共同裕量要求；此结论不否定其他尚未发现的放置或真实设备条件。

因此未启动正式 60 秒 ×3 次配对求解实验。现阶段正向证据限于 TX2 的跨温排序变化及 Xavier 条件模型中可复现的排程安全差异。若后续补证，优先匹配同一台 Xavier、同模型版本与精度、同 batch、同 GPU/DLA 工作点，在忙态和空闲态逐轨记录温度、时长、能量、切换、逐层设备放置和并发。补齐这个共同边界后，才有依据比较强基线与热感知方法的完整安全能耗与同质量求解时间。

[物理扰动账本](uncertainty_audit.csv) · [扰动图](figures/paired_schedule_sensitivity_zh.svg) · [立项与数值复核](verification_decision.json)

## 复现与资产

在本仓库根目录使用 Python、NumPy、SciPy、Numba、Matplotlib。冻结模型和旧结果在相邻研究目录中复用。所有求解入口均在新目录，原算法未改写。每次发布可用文件哈希核对。若需要从公开源重新核查提取，运行 `fetch_edgeengine.py`，它按固定 Git blob 校验并比较数值。常规复现使用已归档的汇总提取，无需联网。中文图使用 Microsoft YaHei 或 Noto Sans CJK SC，也可用 `XAVIER_CJK_FONT` 指定字体。

```text
python research/jetson_profile_driven_energy_feasibility/profile_diagnostics.py
python research/jetson_profile_driven_energy_feasibility/source_ledger.py
python research/jetson_profile_driven_energy_feasibility/common_pool.py
python research/jetson_profile_driven_energy_feasibility/mechanisms.py
python research/jetson_profile_driven_energy_feasibility/uncertainty.py
python research/jetson_profile_driven_energy_feasibility/verify.py
python research/jetson_profile_driven_energy_feasibility/figures.py
```

[预登记](REGISTRATION.json) · [画像配置](profile_bindings.json) · [归档 SHA256 校验](SHA256SUMS.txt)
