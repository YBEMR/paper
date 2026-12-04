# 数据来源、版本和证据等级

## 证据定位

| 编号 | 版本与提取位置 | 证据等级 | 本研究使用 |
|---|---|---|---|
| S1 | NVIDIA Jetson Linux R36.4.4，NX 8GB NVP 表、Power Mode Controls、Tegra SoC trip points、INA3221 | NX 8GB 官方规格 | 普通版模式 ID 0–3、CPU/TPC 及 GPU/DLA/Falcon/EMC 上限、模式切换重启条件、共享测量轨 |
| S2 | NVIDIA TDG-11127-001 v1.5，2025-05-15，表 2-1、3-4 至 3-7、图 3-5、4-2、第 5 章 | NX 8GB 官方结构和设计估计 | SoC 99°C，而 105°C 为关机口径。裸片接触、TIM、PCB、客户散热器。正常 MAXN 按 20 W 热设计表。表 3-4 是 40 W Super，仅作为排除证据 |
| S3 | NVIDIA Jetson Power Estimator，官方公告 2023-04-25 确认支持 NX 8GB | 官方平均模组功耗估算器 | 公开入口与 Power Estimator 页面未能加载，未取得任何估算器导出值 |
| S4 | Archet 等，2023，HAL `hal-04186977v1`，2023-08-24，作者 PDF 镜像，表 III、IV，Section III–IV | AGX 开发套件模拟 NX/AGX 配置 | 五类任务静态尺寸及 GMAC。500 次 INT8，单 GPU / 单 DLA。TensorRT 日志时延及估计功耗。JetPack 5.1，资产移植到 R36.4.4 的时钟对应为模型假设 |
| S5 | Muhammad Ali，提交 `90b64a53df58436b853c0dea4fd1b68d93209965`，2026-09-25 记录，R36.5.0、TensorRT 10.3、普通 MAXN | 公开 NX 8GB 真机数据 | 20 个 YOLO OBB GPU 配置的处理阶段时延、60 秒并行采样、整板边界与部件温度。本文没有将 YOLO 功耗直接套给五类任务 |
| S6 | Kang，提交 `ec216de00c4f4e774bf5d71bf11685ccf7d1765b`，2026-11-16，README 与 E1/E2 | 公开同系列 NX 16GB 真机参考 | MobileNetV2 等任务受 EMC、释放率及运行时影响。不同载板与 SKU，只用于说明时间模型的缺项 |
| S7 | TX1 功耗方法 Rodrigues 等 2017，TX2 EdgeEngine 温差数据及项目归档 `25dcbf611a520057fd807c7b0f186144b5361c30` | 同系列/异代参考 | TX1 可辨不同计量边界。TX2 ResNet 的 10 个忙态中位斜率只决定曲线形状 |
| S8 | R36.4.4 NX 8GB 一份公开 devfreq 频点回显 | 同板型第三方频点报告 | 候选 GPU 306、408、510、612、714、765 MHz，按官方模式上限截断。报告的设备树附带 Super 字样，回显只佐证普通频点候选，不能替代目标刷写现场读回 |
| S9 | AGX `80c079cb06851e342c53bb4f9de8271fcf4f3d7d`、平台交叉验证 `b824e4b258894cbf63475b9848d01f2fb4ddbd5f`、三因素 `8c2803e13a1ed863cc8ed27c34bd07efd18b8b26`、原 P1 `be641ce06a4f496d2b1f233a09bdfc3776738668` | 本项目冻结参考 | AGX 名义热网及 ResNet50/SSD 安排，P1 的原始热矩阵，参考热响应与计量边界。正式第三章 `a38630d8b9e2a025e13992203e64b760b8e33870` 保持冻结 |

[S1](https://docs.nvidia.com/jetson/archives/r36.4.4/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonOrinNanoSeriesJetsonOrinNxSeriesAndJetsonAgxOrinSeries.html) · [S2 热设计指南入口](https://developer.nvidia.com/embedded/downloads) · [S2 PDF 文件路径](https://developer.download.nvidia.com/assets/embedded/secure/jetson/orin_nx/docs/Jetson-Orin-NX-Nano-Thermal-AppNote_TDG-11127-001v1.5.pdf) · [S3 工具](https://jetson-tools.nvidia.com/powerestimator/) · [S3 支持公告](https://forums.developer.nvidia.com/t/support-for-jetson-orin-nx-and-jetson-orin-nano-in-the-jetson-power-estimator-tool/251264) · [S4 HAL](https://hal.science/hal-04186977) · [S4 作者镜像](https://pro.orieux.fr/assets/pdf/Archet%20et%20al_2023_Embedded%20AI%20performances%20of%20Nvidia%27s%20Jetson%20Orin%20SoC%20series.pdf) · [S5](https://github.com/Muhammad-Ali-007/yolo-tensorrt-benchmark/tree/90b64a53df58436b853c0dea4fd1b68d93209965/results) · [S6](https://github.com/dankang21/jetson-latency-lab/tree/ec216de00c4f4e774bf5d71bf11685ccf7d1765b) · [S7 TX1](https://pure.manchester.ac.uk/ws/files/64241320/iiswc2017_final56.pdf) · [S7 TX2](https://github.com/DependableSystemsLab/EdgeEngine/tree/5a09503b0ebfddb2e6c995df1bdaa9630537dc63) · [S8](https://forums.developer.nvidia.com/t/orin-nx-8g-jetpack-36-4-4-gpu-max-clock-only-765000000/347518)

## 原始文件与换算口径

- Archet 的任务大小、GMAC、NX 8GB MAXN/10 W 与 AGX 32GB MAXN 列转录至 [锚点](inputs/archet_anchors.csv)。功耗方法在 AGX 64GB 上的误差说明不能用于给 NX 数据定义误差带。按 `E=GMAC/效率` 换算 J/次，按 `P=E/时延` 换算 W。表 IV 未给出分母电源轨、空闲扣除、测速窗口及 GPU 回退的完整定义。
- S5 原始 CSV 内容镜像为 [功耗原表](inputs/yolo_power.csv) 和 [时延原表](inputs/yolo_benchmark.csv)，Git blob 分别为 `658493d10a002f26d5b568f91baca070a036eded`、`55caa3de70719cc6b997aeec6f8837d848e183b6`。源仓 [environment.md](https://github.com/Muhammad-Ali-007/yolo-tensorrt-benchmark/blob/90b64a53df58436b853c0dea4fd1b68d93209965/results/environment.md) 为 `ba47ff3fe36e2178e9a098c2de259ef0eeed94d6)，[stage6_notes.md](https://github.com/Muhammad-Ali-007/yolo-tensorrt-benchmark/blob/90b64a53df58436b853c0dea4fd1b68d93209965/results/stage6_notes.md) 为 `35dce2698ba6b83d361c31968fa945aff5200d09`，许可见 [原许可证](inputs/yolo_LICENSE.txt)。时延及功耗使用不同试验窗口，原作者的 `W over idle / fps_p50` 是派生量。整板输入有 8.405 W 测得空闲，忙态平均 14.568–19.008 W、最高采样值 19.250 W，GPU 在该批次均读到 765 MHz，GPU/结温最高 77.3°C。环境温度未控制，无法由这些数据单独辨识局部热阻、热容或 GPU 斜率。
- 模式上限之外的可写频点、DLA/Falcon 联动和切换时延仍缺实机读回。NVIDIA 的 BPMP `debugfs` 文档描述调试覆盖，生产逐任务 DLA 调频权限未被证实。NVP 跨 TPC 变化在 golden context 初始化后可要求重启。本轮所称联合自由调频指模型中的固定模式频率候选，对照另提供仅 GPU 自由、DLA 取该模式上限。CPU 固定在 1113.6 MHz 的假设设置一个前处理核和一个后处理核，AGX 时间作为先验。切换 0.5 ms 与附加 0.5/0.3 W 继承已有探索值。
- 功率分项的条件解释是假设 Archet 的换算值可作为单引擎模组总功率。扣除共享背景和该引擎开启空闲得到活动增量，在整机账本中只计一次背景，并明确加入两个被配置引擎的开启空闲和 CPU 增量。两套背景分配都复现同一公开单引擎锚点。15 W、20 W 以及频档中间点使用模型推导，并行非加性、背景与内存功耗分解为未辨识。标称功耗未用作瞬时上限。
- 温度以 70°C 锚定，GPU 启用时的增量为 `β(f)(T_GPU−70°C)`，包括活动、空闲及切换期。空闲与活动的给定覆盖同一个锚。统一与频档相关曲线在候选 GPU 域均值同取 0.008 W/K，无实机 NX 标定。
- 封装阻抗为均匀热载荷和指定参考面下的设计值。热网络的电容、局部分支、CPU 画像、热注入份额、散热器及 PCB 对环境热阻均为模型推导或探索假设。0.6/1.4 K/W 环境路径跨敏感性扫描独立于局部热源响应。扩展网络的 85°C 是 LPDDR5 额定壳温启发的 PCB 集总代理，不能覆盖元件接触温度。AGX 对照保持原 TTP 80°C 门槛。

| 模式参考 | SoC 设计耗散（W） | 均匀结至壳（K/W） | 均匀结至板（K/W） |
|---|---:|---:|---:|
| 普通 MAXN / 20 W | 15.90 | 0.165 | 1.543 |
| 15 W | 11.80 | 0.147 | 1.529 |
| 10 W | 7.20 | 0.210 | 1.720 |
| 40 W Super，仅核查 | 31.30 | 0.280 | 1.570 |

软件降频口径为 99°C，普通 BSP 的硬件降频为 103°C、软件关机为 104.5°C、硬件关机为 105°C。S5 样机另有实际 trip 读回，包含板级配置差别。S2 第 5 章描述 Quiet/Cool 阶梯 PWM 与滞回，因试验无受控风扇轨迹，本轮外部阻抗按定值敏感性呈现。
