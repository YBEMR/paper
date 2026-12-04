# 来源与复现边界

| 资产 | 冻结版本与用途 |
|---|---|
| NVIDIA Jetson Power Estimator | 官方公告确认普通 NX 8GB 支持与 SOM 平均估算和 nvpmodel 输出。实际界面本轮不可达，待采集模板不含模型仿造值 |
| NVIDIA NX 热设计指南 | TDG-11127-001 v1.5，表 3-5，普通 MAXN 采用 20 W 热设计数据。保留均匀发热与参考面条件。99°C 为工作温度口径，97°C 为统一对照，80°C 为应用预算 |
| NX 冻结研究 | `d46b89b077a11f30e6a718cce80c1216746676ef`。电气画像取 `models.py` blob `1e8ebc401be684e02b1405756debdc05b2cc3066`，逐事件与温度认证取 `study.py` blob `af3c92d2ca1d788d4560e641b0faa8833b67a59a`。旧 40A/60B 通过冻结摘要引用 |
| AGX 拓扑适配范式 | `0bf198e489354c6c75aec5ec84f92cfc306d697a`。`campaign.py` blob `f3db0c8925c83dcabcd1d7da6b5a3ff6fa853895`。沿用共同候选、四路保留、逐请求复放、普通/热感知 DP 与总预算记账原则 |
| 冻结原生调频 | `8c2803e13a1ed863cc8ed27c34bd07efd18b8b26` 的 `dp_native.py` blob `c189e344db98101b026287cadc94bbb21780d6e2`。复用三段 nopython 函数，保留递推计算和时标，禁用磁盘编译缓存以保持源目录干净 |
| 第三章正式算法 | `a38630d8b9e2a025e13992203e64b760b8e33870`。本轮只对 NX 适配器运行小规模机制比较 |

[估算器与采集方法](ESTIMATOR_zh.md) · [NVIDIA 发布说明](https://forums.developer.nvidia.com/t/support-for-jetson-orin-nx-and-jetson-orin-nano-in-the-jetson-power-estimator-tool/251264) · [官方热设计入口](https://developer.nvidia.com/embedded/downloads) · [前轮电气出处与公开原始数据](../jetson_orin_nx8_feasibility/SOURCES_zh.md)

CPU 固定前后处理各一条串行资源。DLA 频率条件延用冻结画像，设备逐任务调频权限未经证实。模式标称功率未当作瞬态硬限。新连续认证共用温限、任务期限、频率和功耗账本，前轮已完成的 72 个热阻与热容组合未复跑。旧 2.00 K/W 网络作为预登记见证，使用本轮新负载与经过证实的热历史。
