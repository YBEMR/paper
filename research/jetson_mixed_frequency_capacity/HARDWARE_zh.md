# Xavier 实机可迁移性与参数证据

本轮没有接入 Xavier 实机。八节点网络及电气画像来自被冻结的条件参考模型。以下材料用于核查迁移前提。

| 项目 | 证据 | 仍需实测 |
| --- | --- | --- |
| GPU 900 和 1377 MHz | NVIDIA AGX Xavier 16/32/64 GB 的模式表列出 30 W 模式 GPU 上限 900 MHz 和 MAXN 上限 1377 MHz。两种模式的 CPU、DLA、内存等上限亦可不同 | 在同一个允许两档的 BSP、nvpmodel 和风扇配置下记录实际 OPP、瞬时频率、电压、GPU TPC 状态，并同时核对 DLA/EMC 状态 |
| 管理接口 | NVIDIA Jetson Linux R35.6.2 记载 GV11B devfreq 的 `available_frequencies`、`min_freq`、`max_freq` 与 `cur_freq`。文档描述静态频率设定及管理接口 | 有权管理 GPU 频率仍需操作系统权限和 BSP 接口确认。API 返回、频率实际生效、下一请求启动之间的延迟及可预测性需分别量测 |
| 0.5 ms、0.75 W、0.375 mJ | 沿用冻结仿真假设。统计切换时保留旧频档空闲功耗，额外能耗为时间与增量功率的乘积 | 对两个切换方向分别量测，下发和生效时间分开，报告 P50/P95/P99 与最坏观测，给出能耗积分采样带宽和置信范围 |
| GPU/DLA 并行 | HaX-CoNN 在 Xavier、Orin 等设备上实测多 DNN 并发，表明共享内存争用可改变时延和吞吐量 | GoogleNet 与 ResNet50 的同批量、同精度、同 DLA/GPU 映射路径需检查 fallback 与重叠运行时的时延尾部 |
| 分域功耗与热节流 | NVIDIA 文档覆盖 BPMP 电源域、热区、硬件热保护和监测。功率轨的聚合范围与算子级热源边界不同 | 测定 GPU、DLA/CV、CPU、整板功率及其重叠，明确 DLA 与其他 CV 设备共享轨。记录温区、风扇、环境、GPU 实际档位和热节流标志 |
| 应用与设计限温 | 条件模型使用 80°C 应用结区预算及 80°C TTP 设计温限 | TTP 参考面热电偶与 BSP 温区区分。连续认证的适用性依赖两种测量及机型对应关系 |

最小实机验证为同机、同 BSP 和同电源/散热工况下，先跑两个固定 OPP，随后对相同任务流执行每秒最多 2、4、8 次的分组切换。以硬件时钟状态和 GPU 事件共同验证频率生效和请求截止时间。在低温起步、600 秒轻载后和合法高温前缀后三种入口下重复，报告功率轨、结区和 TTP 代理、节流及漏期。逐请求调频受权限与实际延迟限制时，可优先比较公开可执行的粗分组方案。

- [NVIDIA Jetson Linux R35.6.2，Xavier 平台功耗、频率和温控](https://docs.nvidia.com/jetson/archives/r35.6.2/DeveloperGuide/SD/PlatformPowerAndPerformance/JetsonXavierNxSeriesAndJetsonAgxXavierSeries.html)
- [NVIDIA L4T 32.7.6，Xavier 访问与 nvpmodel 模式表](https://docs.nvidia.com/jetson/archives/l4t-archived/l4t-3276/Tegra%20Linux%20Driver%20Package%20Development%20Guide/power_management_jetson_xavier.html)
- [Dagli 与 Belviranli，HaX-CoNN，PPoPP 2024](https://ppopp24.sigplan.org/details/PPoPP-2024-papers/26/Shared-Memory-contention-aware-Concurrent-DNN-Execution-for-Diversely-Heterogeneous-S)
