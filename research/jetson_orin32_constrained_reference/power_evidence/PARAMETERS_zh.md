# Orin 32GB 功耗补证与来源

| 数据 | 数值或范围 | 口径与用途 |
|---|---|---|
| CPU 模块估算 | 低/中/高 11.4/11.6/11.8 W | 取 11.4 W 为本轮有效公共背景，对满负载相对增量 0.4 W 平均分给现有两个 CPU 核，每核忙态增量 0.2 W。低档背景含未分解的 CPU 基线以及采集时其它维持功耗 |
| GPU 模块估算 | 408、612、816、**918** MHz 的低/高估算 | 分别扣除同一个 11.4 W 背景，假定逐点其余设置相同。用低/高成对约束开启空闲与活动增量。[原始登记](evidence.json) |
| DLA 模块估算 | 614.4、1228.8、1369.6、1408 MHz 的低/高估算 | 同 GPU 记账，映射仅用一个 DLA 执行单元。单点的实际活跃比例和其它组件状态缺采集元数据 |
| 联合估算 | 中频中负载 22.6 W；最高采集频率高负载 33.8 W；原生 40 W 高负载 29.5 W | 三项均留出。输入未给中档精确频点和占用，预先登记两种 DLA 中档条件和三种插值位置，并全量报告 |
| PowerEstimator 发布与型号 | NVIDIA 公告确认支持 Jetson AGX Orin 32GB，工具输出平均 SOM 功耗。此次数据为研究者提供的表值 | 工具构建号、采集日期、板号、导出文件及 GPU TPC/EMC 元数据未提供，登记为未知。公告发布日期不能推断采集版本。即使顶频为 918 MHz，也无法单凭一个频点确定该批次所选模式 |
| 传统型号频表 | NVIDIA R36.4.4 的传统型号 GPU MAXN 上限 930.75 MHz，原生 40 W 上限 816 MHz；DLA 对应 1408 和 1228.8 MHz | 更新集只选已有 PowerEstimator 锚点：MAXN 用 GPU 408/612/816/918 与四个 DLA 锚点，原生 40 W 用 GPU 408/612/816 和 DLA 614.4/1228.8。R39.2 的表里 918 MHz 也出现在 Super 的 50 W 上限栏，不能据此重标这批数据。930.75 MHz 仍是冻结时延模型的文献锚点，复验没有给它生成估算器功率 |
| Archet 表 III、IV | ResNet50、ResNet34-SSD 的 32GB emulation 部分 | 本轮只使用 MAXN 两任务的相对功耗特征。默认按论文 GMAC、时延和 GMAC/s/W 换算等效 W。公开的 15 W 点涉及 TPC/EMC 及多时钟联动，作为不配对证据另列 |
| 冻结项 | 截止期、时延模型、温限、温度反馈、散热、热网络不变 | 直接继承父提交和原有整数配额、阶段功耗账本与连续事件认证逻辑。研究门槛维持同时检查 97°C 热点、80°C TTP 和 40 W 条件模型包络 |

来源：[NVIDIA PowerEstimator 官方公告](https://forums.developer.nvidia.com/t/support-for-jetson-orin-nx-and-jetson-orin-nano-in-the-jetson-power-estimator-tool/251264) · [Jetson Linux R36.4.4](https://docs.nvidia.com/jetson/archives/r36.4.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonOrinNanoSeriesJetsonOrinNxSeriesAndJetsonAgxOrinSeries.html) · [R39.2 传统/Super 对照](https://docs.nvidia.com/jetson/archives/r39.2/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonOrinNanoSeriesJetsonOrinNxSeriesAndJetsonAgxOrinSeries.html) · [Archet 等 2023](https://pro.orieux.fr/assets/pdf/Archet%20et%20al_2023_Embedded%20AI%20performances%20of%20Nvidia%27s%20Jetson%20Orin%20SoC%20series.pdf#page=3) · [父提交参数](../PARAMETERS_zh.md)

## 从模块估算到调度账本

在每个采集频点使用 `P(u) = 11.4 + I + uQ`。`I` 是引擎开启空闲增量，`Q` 是等活跃时间 A/B 混合的满占用增量。本轮只约束捕获频点，不把低负载直接设为空闲。两档占用的登记假设如下。

| 对应上一轮功耗标签 | 低档占用 | 高档占用 | 额外温度项 |
|---|---:|---:|---|
| lower | 0.10 | 1.00 | 无 |
| nominal | 0.25 | 0.85 | 无 |
| upper | 0.35 | 0.75 | 无 |
| feedback | 0.25 | 0.85 | 继承 70°C 参考、0.002 K⁻¹，逐注入节点计算 |

由高低估算之差除以占用差得到 `Q`，再由低档回推 `I`。三种分解在所有锚点均非负。占用系数是离散敏感性假设，表值无法唯一识别活动增量或瞬时上界。所有算例只加一次公共背景。设备空闲功耗只在已开启 GPU/DLA 上各记一次。联合高负载的 *0.3 W* 残差保留；不返调空闲、功耗或热导来消除。

- **设备统一代理** `uniform` 令 A、B 活动瓦数相同。
- **任务条件画像** `archet_total` 以各引擎 Archet MAXN 等效模块瓦数给 A/B 加相对权重。再用假设公共背景为 11.4 W 的超额瓦数构造 `archet_excess`。两者都在等活跃时间下归一到平均倍率 1，满足相同的 PowerEstimator 低/高锚点。参考背景从文献值中减去的操作仅用来构造敏感性权重；文献未确认可以直接扣除此背景。
- **仅换频点对照** `frequency_only` 仍用上一轮的功耗公式，仅把最高研究频点从 930.75 换为 918 MHz。这一行用于拆分频点和电气模型共同变化的影响；其 918 MHz 旧模型预测不计入本轮官方约束结论。

[单源拟合残差](results/single_fit.csv) · [联合留出残差](results/joint_holdout.csv) · [与 Archet 不相容诊断](results/archet_compatibility.csv) · [各时延、任务与频对能效](results/task_energy.csv.gz)
