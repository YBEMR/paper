# AGX Orin 32GB 参数、证据与计量边界

| 项目 | 数据与来源 | 使用方式 |
|---|---|---|
| 模组和 NVP | 传统 32GB。Jetson Linux R36.4.4 列明 MAXN 与原生 40 W 均为 7 TPC、8 个 CPU、2 个 DLA，EMC 最大值随烧录配置为 3199 或 3200 MHz。MAXN 的 CPU/GPU/DLA Core/Falcon 上限为 2188.8/930.75/1408/742.4 MHz，原生 40 W 为 1497.6/816/1228.8/652.8 MHz | 每个域只用 2 个固定 1113.6 MHz 的 CPU 核、1 个 GPU 执行引擎、1 个 DLA 核。EMC 采用 3200 MHz 近似。GPU 与 DLA 相交频点为候选集合，确认上下限与公开频点，实机独立频对仍须逐一核验 |
| 软件版本频档差异 | R35.1 的低功率模式 GPU 上限 420.75 MHz，而 R36.4.4 为 408 MHz。两版低功率模式均为 3 TPC，EMC 为 2133 MHz，DLA Core 为 614.4 MHz | 时延主试验用 R36.4.4 频点解释，残差表也用 R35.1 重算。高低锚点不能识别各部分贡献，32GB Super 的 1301 MHz 不入域 |
| 原生 40 W 对照 | NVP mode ID 3 限频；MAXN mode ID 0 无同名 40 W 软件模式上限 | 两者使用同一研究保守包络；mode40 使用原生上限子集。候选域不模拟 INA 或热管理的硬件限速瞬态 |
| 神经网络 | Archet 等，2023，表 III–IV。表中 32GB 列来自 Jetson AGX Orin 开发套件的硬件目标仿真，JetPack 5.1，500 次 INT8 推理。A 为 ResNet50，3×224×224，4.2 GMAC。B 为 ResNet34-SSD，3×1200×1200，216.8 GMAC | 固定 INT8 目标与服务量，保留加速器串行独占及带回退两个版本。延迟来自 TensorRT 日志，未获生产 32GB 实测 |
| DLA 部署 | TensorRT 8.6.1 §12 描述静态尺寸、受限算子及 GPUFallback；公开论文未公布这两种引擎的 layer placement、reformat 及检测后处理的设备归属 | 理想 DLA 无 GPU 服务。回退敏感性保留 DLA 时长，附加 A/B 独立 GPU 时长的 10%/20% 及 0.10 ms，进入同一 GPU FIFO。假设无额外并发带宽降速 |
| 调度开销 | 未获得本型号端到端 CPU 或调频剖面 | CPU 前/后处理 A 0.90/0.35 ms、B 2.50/1.10 ms。每个 CPU 阶段的 GPU/DLA 交接 0.10/0.20 ms。时延画像联动测试 0.70–1.50 倍 CPU 时间、0.5–2 倍交接成本。GPU/DLA 换频在首窗预留同时 0.5 ms，额外功率 0.5/0.3 W |
| 热设计 | TDG-10943-001 v1.1 §2.1、§3.1.1。均衡/集中有效热阻 0.42/1.12 K/W，TTP 上限 80°C，SoC 推荐运行温限 99°C。设计示例采用 97°C 留余量 | 仿真门槛同时检查 TTP 80°C 与各局部热点 97°C；稳态联表另报 99°C 的可行数 |
| 散热设计 | 50°C 环境、40 W、TTP ≤80°C 得 0.75 K/W；0.40 和 1.00 K/W 为预登记敏感性取点 | 25/40/50°C 全网格；接触热阻占外通路的 18% 为假设。0.75 K/W 的推导来自 TTP；均衡负载的结温约 96.8°C，集中负载仍需另查结温 |
| 热容 / 热源 | 热容采用上一轮研究总量 75 J/K 作为尺度先验，局部分配与背景旁路为合成 | CPU/GPU/DLA/内部/TTP/散热器分别为 1/1.5/1/4/17.5/50 J/K；整体 ×0.5/×1/×2。0 或 35% 背景直接进入 TTP。未获得传统 32GB 动态测温，参数待辨识 |

资料链接：[NVIDIA R36.4.4 功耗性能指南](https://docs.nvidia.com/jetson/archives/r36.4.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonOrinNanoSeriesJetsonOrinNxSeriesAndJetsonAgxOrinSeries.html) · [NVIDIA R35.1](https://docs.nvidia.com/jetson/archives/r35.1/DeveloperGuide/text/SD/PlatformPowerAndPerformance/JetsonOrinNxSeriesAndJetsonAgxOrinSeries.html) · [区分传统与 Super 的 NVIDIA 表](https://docs.nvidia.com/jetson/archives/r39.2/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonOrinNanoSeriesJetsonOrinNxSeriesAndJetsonAgxOrinSeries.html) · [Archet 论文作者镜像](https://pro.orieux.fr/assets/pdf/Archet%20et%20al_2023_Embedded%20AI%20performances%20of%20Nvidia%27s%20Jetson%20Orin%20SoC%20series.pdf) · [TensorRT 8.6.1](https://docs.nvidia.com/deeplearning/tensorrt/archives/tensorrt-861/pdf/TensorRT-Developer-Guide.pdf) · [NVIDIA 热设计指南](https://www.mouser.com/pdfDocs/Jetson_AGX_Orin_Series_TDG-10943-001_v11.pdf)

## 时延锚点与条件电气画像

| 网络 | GPU MAXN / 15 W（ms） | DLA MAXN / 15 W（ms） | GPU MAXN / 15 W（GMAC/s/W） | DLA MAXN / 15 W（GMAC/s/W） |
|---|---:|---:|---:|---:|
| ResNet50 | 1.19 / 3.58 | 1.69 / 2.11 | 144 / 99.2 | 141 / 162 |
| ResNet34-SSD | 12.70 / 59.50 | 37.60 / 69.80 | 508 / 302 | 316 / 280 |

延迟 = 固定时延下限 + 可变时延 ×时钟倍率^a ×TPC 倍率^b ×EMC 倍率^c。DLA 的 TPC 倍率为 1。针对任务及设备固定下限、b、c 的三套假设后，用两个模式点求 a，且两版时钟解释分别重算。两点零残差反映方程构造，无法检验独立频点外推。A GPU 的快速执行、B DLA 的长服务占用及低频时对加速器容量的争用，由同一组两点锚定近似得出。

表 IV 的效率单位允许换算等效功率 `1000×GMAC/(毫秒×效率)` 和等效每次能量 `GMAC/效率`。论文写明功耗采用参考文献 [4] 方法并在开发套件上仿真，但没有在表 IV 交代用于分母的电源轨组合、空闲扣除、量测窗口或换算用吞吐是否严格为单次时延的倒数。[4] 在 TX1 同时展示系统级、CPU 和 GPU 级计量，因此不能从方法引用反推表 IV 的电气边界。若公开值代表其他边界，下面的拆分不会成立。论文给出的功耗方法误差也只针对 64GB 条件，不能当作 32GB 误差界。[Rodrigues 等，2017，方法说明](https://pure.manchester.ac.uk/ws/files/64241320/iiswc2017_final56.pdf)

名义条件假定等效功率为单引擎运行时的模块总功率。推导一次活动增量时扣除模块背景和该引擎开启空闲；完整账本仅加回一次公共背景及两个被配置引擎的开启空闲。高低端的正活动功率作幂律插值，15 W 端受到 TPC、时钟、EMC 联动，因此其作为频率曲线端点是单独声明的合成先验。低/高功耗画像允许等效功率统一乘 0.9/1.1，形成相对原始代理的**非零**残差。温度修正采用注入节点自身温度，乘 1+α(T−70°C)，α=0 或 0.002 K⁻¹。候选数据详见下表及 [残差](results/anchor_residuals.csv)。

| 电气画像 | MAXN 参考背景（W） | GPU / DLA 顶频开启空闲（W） | 单 CPU 核忙态增量（W） | 代理倍率 / α（K⁻¹） |
|---|---:|---:|---:|---:|
| nominal | 8 | 1.6 / 0.6 | 0.90 | 1 / 0 |
| lower | 6 | 1.2 / 0.4 | 0.65 | 0.9 / 0 |
| upper | 10 | 2.0 / 0.8 | 1.15 | 1.1 / 0 |
| feedback | 8 | 1.6 / 0.6 | 0.90 | 1 / 0.002 |

低模式用于拆分的背景取该画像高模式的 65%。开启空闲按顶频值 ×(0.45+0.55 f/f_max)。完整候选模型始终开启已配置 GPU、DLA，保留背景功率上界及两 CPU 同时忙态。主稳态 40 W 屏蔽按场景实际使用的引擎估计瞬时忙态上界，在反馈画像用 99°C 限位校核；逐事件另验切换期和并发时的功率。所有取值定义见 [登记文件](registration.json)。

## 六节点热网

```mermaid
flowchart TD
    CPU[CPU 热点] --- I[公共内部节点]
    GPU[GPU 热点] --- I
    DLA[DLA 热点] --- I
    I --- T[导热板 TTP]
    T --- H[散热器]
    H --- A[环境]
```

三组局部支路按 CPU/GPU/DLA 排列，分别为 (0.96,0.96,0.96)、(0.78,0.96,0.82)、(0.78,0.82,0.96) K/W，公共内部电阻均为 0.16 K/W。局部集中发热的最大参考值为 0.16+0.96=1.12 K/W；各对照的其余单点集中热阻为支路加 0.16。对称与非对称模型使用各自声明的均衡参考权重，任选局部 i 时分得 (0.42−0.16)/R_i 份额，余热入公共内部节点，三热点相同并复现 0.42 K/W。均衡与集中参考只约束等效响应；同一案件采用相同功率分配规则，背景旁路仍为敏感性参数。[热阻复算与时间常数](results/thermal_reference_checks.csv)
