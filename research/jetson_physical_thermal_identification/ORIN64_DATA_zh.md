# AGX Orin 64GB 公开轨迹与跨型号检验

## 原始数据

| 字段 | 来源或处理 |
| --- | --- |
| 采集项目 | Open Navigation Robotics Workload Benchmark，Max Power / Jetson AGX Orin |
| 设备 | 64GB，12 核。站点明确标为 64 GB，原始日志总内存 62,828.1 MiB，配置页标为 65 W。具体载板、散热器、风扇控制、进风温度、测量不确定度及采集系统版本在本数据条目中未确认。 |
| 原始文件 | 上游提交 991b41bad4eafab0b28c80b2b7b8fc9258ca2f26，原始 Git blob b35c894a987a29e1de0f555f0a02dcf35b350b47，SHA-256 6756968c232f9ebfd5fb16c26c9d28c98037cac71016098ac1dc60fae3851f4a。 |
| 归档 | 取固定提交的原始 JSON，解码传输层 Base64，保留原始字节并核对上游 Git blob。该 JSON 为 898 行采样记录，内部还保留了电源轨。站点另行生成的 CSV 仅作出处对照。 |
| 功率边界 | CPU/CV、GPU/SOC、VIN_SYS_5V0、VDDQ/VDD2/1V8AO 按 mW 读取。board power 与四轨之和在全段相差不超过 0.005 W。它是报告中的四轨合计，外部输入功率及转换损耗未独立测量。 |
| 时间轴 | 秒级 Unix 时间减 start_time。900 s 网格中第 193、637 秒缺原始样本。功率缺点以最近已知值零阶保持，温度缺点保持缺失。原始秒级标签不足以确认传感积分窗和通道延迟。 |
| 温度缺失 | CPU 温度 898/898。GPU 温度 192/898。GPU 利用率非零时有温度 146/150，利用率为零时有温度 46/748。GPU 误差因此主要反映 GPU 活跃时的读数；休眠与冷却精度无法凭该记录评估。 |
| 负载边界 | Nav2 与 VLM 混合运行。缺 DLA 单独激励、独立冷却和换源试验，也无 CV/TTP/散热器同步数据。 |

[平台与工况](https://open-navigation.github.io/opennav_robotics_workload_benchmark/platforms/jetson-orin/) · [固定提交原始记录](https://github.com/open-navigation/opennav_robotics_workload_benchmark/blob/991b41bad4eafab0b28c80b2b7b8fc9258ca2f26/opennav_benchmark_logs/max_power/jetson_orin/system_metrics.json) · [上游导出 CSV](https://github.com/open-navigation/opennav_robotics_workload_benchmark/blob/991b41bad4eafab0b28c80b2b7b8fc9258ca2f26/site/public/data/csv/max_power__jetson_orin.csv) · [本地原始记录](data/opennav_orin64_system_metrics.json) · [上游许可](data/LICENSE-opennav.txt)

## 辨识和留出

- 拟合段为 0–599 s。第 1 秒首次同时有 CPU/GPU 温度，用于初始化。留出段为 600–899 s，第 623 秒首次同时有两路读数，用于一次初始化。第 624–899 秒连续传播，评分点为 CPU 275、GPU 52 个。输入为已记录的功率，温度不逐秒回填。按同一次运行分段，只检验时间外推。
- 单节点用四轨合计，状态是共享温度变化，测量方程用一对大小相同、符号相反的常偏移区分 CPU/GPU。双节点用 CPU/CV 与 GPU/SOC 电轨变化分别作为两个状态的代理输入。每条轨向对应状态注入热量的假设只用于筛查，剩余平均背景与边界通过参考平衡温度吸收，剩余变化视为模型误差。双节点的训练输入相关系数约 −0.78。
- 每个参数用正热容、正热导约束，多初值最小二乘，按通道实际有值的采样点计算残差。主分析把第 k 秒的功率用于第 k 到 k+1 秒。另按相反的一秒对齐重新拟合，作为传感时序不确定性检验。两种模式的参数均只用拟合段。
- 能量核查以增量模型为边界，对每条热边内流相抵、对环境热通量积分及节点储热求差。两组模型数值守恒残差低于 1e-9 J，满足热阻、热容为正、互易、耗散和渐近稳定条件。此检查验证方程和实现。

## 拟合和预测结果

| 模型 | 拟合 MAE CPU/GPU（°C） | 留出 MAE CPU/GPU（°C） | 留出 RMSE CPU/GPU（°C） | 留出峰值低估 CPU/GPU（°C） | 留出最大逐点低估 CPU/GPU（°C） |
| --- | --- | --- | --- | --- | --- |
| 初值保持 | — | 1.27 / 2.64 | 1.33 / 2.77 | 2.90 / 3.10 | 2.90 / 3.10 |
| 单节点，四轨合计 | 0.59 / 2.61 | 0.63 / 2.64 | 0.74 / 3.15 | 1.13 / 4.36 | 2.14 / 5.46 |
| 双节点，两个复合电轨 | 0.47 / 2.23 | 0.90 / 2.44 | 0.99 / 3.06 | 2.37 / 3.57 | 2.49 / 5.72 |

单节点的表观热阻为 0.253 K/W，表观热容 362.7 J/K，慢时间常数约 91.7 s。热阻的分母是四轨功率代理量，与 TDG 结到 TTP 的传热边界不同。双节点给出约 123 s 的慢项。GPU 热容拟合触及 0.03 J/K 的下界，约 2.8 ms 的快极点对应 1 s 数据难以感知的离散响应。换一秒对齐后 GPU MAE 由 2.44°C 变为约 1.17°C。该变化显示对齐误差可显著影响 GPU 结论，不能据此冻结快模态。

单节点可用来描述该工况的 CPU 慢趋势。双节点未同时改善两个通道的主口径留出 MAE，GPU 最坏瞬时低估仍达 5.72°C。对应拓扑差异和观测输入差异一起变化，不能把误差差异归给某一条热边。留出末 60 秒的均值偏差只描述长段漂移，稳态、开关响应、交叉传递及高温区误差需要专门试验。

在 64GB 板自身的同次记录上，拟合参数属于 C 级公开研究推导，作为本研究三个目标 SKU 的参考均为 D 级。 [数值与参数](orin64_cross_sku_results.json) · [复现脚本](fit_orin64.py)

进入本目录执行 python -B fit_orin64.py，需要 NumPy 和 SciPy。
