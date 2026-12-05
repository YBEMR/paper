# 相关工作与可查证范围

检索截至 2026-12-05。围绕共享散热余量、持续实时服务、计算与热可行域、Jetson GPU/DLA 并行推理展开定向核查。关键词包括 `Jetson GPU DLA thermal scheduling deadline`、`thermal schedulability sporadic real time multicore`、`predictive thermal headroom sustained edge inference`，并按论文题名和 DOI 回查。以下结论以可取得的论文正文、出版页和公开基准说明为依据。检索范围有限，遗漏不能用来证明新颖性。

| 工作 | 对象、任务与平台 | 热模型和预测 | 目标与方法 | 安全保证或已验证范围 |
| --- | --- | --- | --- | --- |
| CAuWS，McGowen 等，ICS 2024 | CPS 异构任务、SLAM 和视觉网络。Xavier AGX/NX 实测画像，飞行路径和物理扰动构成仿真场景 | 共享集总热状态，设备功耗拟合，沿环境轨迹评估热量与外部条件 | 有色 Petri 网、MILP、多套排程，优化物理任务目标，满足时间、温度等约束 | 其任务和热约束由求解器检查，并有 AGX 回放。论文已覆盖异构映射、未来场景与物理热约束的组合。本文候选域中的逐事件分域 80°C 证书与持续吞吐量界限是另外要核查的问题 |
| Speed Scaling to Manage Energy and Temperature，Bansal、Kimbrel、Pruhs，JACM 2007 | 理论单处理器，带释放时间、处理量和期限的作业 | 温度随处理器功率变化，按牛顿冷却，速度决定功率 | 分析在线速度缩放，建立能源、最高温度等目标及竞争界 | 给定形式模型下的最坏情形保证。已经解释能耗最小化与峰温优化之间可以分离 |
| ThermE，Lu、Wang、Liu，arXiv:2610.00267，2026 预印本 | Jetson AGX Orin，vLLM，CPU/GPU/RAM，持续 LLM prefill 和 decode | 按请求与控制动作预测分域热输入，PDE 约束的 ThermPINN 离线辨识，降阶预测与不确定性校准用于在线控制 | 联合共享热余量与服务质量，选择控制动作，测量 TTFT、TPOT、SLO 及节流 | §5 的实验及温度预测覆盖率属于经验验证。本项目的 CNN 双类严格期限、GPU/DLA 路径和连续温限属于另一套服务合同。共享冷却、历史余热、未来服务与预测型调度本身已有直接先例 |
| Fisher、Chen、Wang、Thiele，RTAS 2009 | 多核、sporadic 实时任务，EDF/DM 全局调度及速度分配 | 耦合热模型，推导最坏峰温或上界 | 在满足期限的条件下优化峰温，利用速度分配及近似算法 | 按明示任务及多核模型提供可调度性和温度界。建立解析可行域的思想已有直接先例 |
| Ahmed、Ramanathan、Saluja，ECRTS 2014/TECS 2016 | 周期实时任务，单核流体速度分配并扩展部分多核结论 | 处理器热耦合，利用稳态或平均量约束 | 同时判定任务时序与热可调度性 | 在流体假设下给出必要及充分条件。CPU/GPU/DLA 的非抢占路径、离散频档、排空以及逐事件峰温，需要单独证明 |
| HaX-CoNN，Dagli、Belviranli，PPoPP 2024 | Xavier AGX、Orin、Snapdragon 865，多个并发 DNN，涉及 GPU 和 DLA | 内存争用与设备剖析用于时延和吞吐预测 | 设备/层组映射、降低争用，测量时延、吞吐和并发影响 | 支持持续异构推理的应用背景，也表明冻结电气画像简化了资源争用。没有作为本研究的热安全证书 |
| NVIDIA DeepStream 与 Open Navigation Robotics Workload Benchmark | DeepStream 的多流视频分析与 Jetson 基准。Open Navigation 的 Nav2 + VLM 仓库场景含 AGX Orin、900 s、1 Hz 采样 | 平台与测试工况提供长期执行依据 | 观察持续吞吐或应用响应、功率和运行行为 | 可支持采实机 trace 的方向。没有提供本研究 GoogleNet/ResNet50 等比例 210–520 请求/s 与 35 ms 期限的共同来源 |

## 可继续核查的技术问题

与 CAuWS 和 ThermE 的重合已足以排除将“共享热余量”或“跨场景预测”单独当作创新。较具体的问题是能否在可复现实机 trace 上，针对硬期限、离散 GPU/DLA 设备分配和频率状态，形成可计算的服务上界以及与之配对的逐事件安全排程下界，并用共同信息和紧致的上下界证明跨场景决策有增量。该方向仍须与多核热可行性理论逐项核查。本文没有将设备或网络名称不同作为立项依据。

## 来源

- CAuWS，§4–7 和附录热约束。[论文正文](https://ismetdagli.github.io/files/ics24.pdf) · [DOI](https://doi.org/10.1145/3650200.3656625)
- Bansal、Kimbrel、Pruhs，JACM 54(1)。[DOI](https://doi.org/10.1145/1206035.1206038)
- ThermE，§2–5，v1。[论文正文](https://arxiv.org/pdf/2610.00267)
- Fisher、Chen、Wang、Thiele，RTAS 2009。[论文正文](https://www-personal.umd.umich.edu/~shqwang/papers/RTAS09-multicore.pdf)
- Ahmed、Ramanathan、Saluja，ECRTS 2014/TECS 2016。[书目信息](https://dblp.org/rec/conf/ecrts/AhmedRS14.html) · [ECRTS DOI](https://doi.org/10.1109/ECRTS.2014.15) · [TECS DOI](https://doi.org/10.1145/2883612)
- HaX-CoNN，§4–5。[PPoPP 程序](https://ppopp24.sigplan.org/details/PPoPP-2024-papers/26/Shared-Memory-contention-aware-Concurrent-DNN-Execution-for-Diversely-Heterogeneous-S) · [论文正文](https://arxiv.org/abs/2308.05869)
- [DeepStream 性能条件](https://docs.nvidia.com/metropolis/deepstream/dev-guide/text/DS_Performance.html) · [Open Navigation 测试配置](https://open-navigation.github.io/opennav_robotics_workload_benchmark/platforms/) · [应用结果](https://open-navigation.github.io/opennav_robotics_workload_benchmark/results/)
