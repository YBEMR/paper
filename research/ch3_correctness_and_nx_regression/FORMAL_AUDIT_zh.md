# P1 正式算法实现审查

## 冻结对象和执行链

- 第三章使用 `a38630d8b9e2a025e13992203e64b760b8e33870`。正式评估的冷启动入口绑定 `simplified.expand`。A、B 两个历史调频分支共用此映射入口。
- 第四章使用 `a4281f66568b7d887b3916faa6c165c74d3e9407`。环境温度和任务构成正式实验的附录均登记该版本。十二流提前调频入口经 `route.solve → transfer.main → cold_cell` 复用第三章的状态构造。第四章的等预算配额分支选择原有候选集合，继续执行同一套 FIFO、温度更新和命名字段绑定。
- 第三章正式运行入口的上游锁定为 NT `b95570f9ae5b0cdb26abcdf78701e12f1c644f40`、通用运行器 `85969e8ed78cbab4d693122819ebe866e0721bb7` 和调频实现 `5b6c92468be980da4c679b123565698174eabdfb`。第四章保留经同一接口装载的共享 P1 构造与认证链，并在 `transfer`、`route` 层接入配额替换、20 秒调度和提前调频。

[第三章冷启动入口](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_direct_thermal_final/cold_cell.py#L49) · [第四章正式温度实验冻结记录](https://github.com/YBEMR/paper/blob/b6b7171a6/research/ch4_formal_ambient_evaluation/APPENDIX_zh.md) · [第四章十二流入口](https://github.com/YBEMR/paper/blob/a4281f66568b7d887b3916faa6c165c74d3e9407/research/ch4_twelve_early_direct/run.py)

## 逐项追踪

| 项目 | 赋值、传递及使用 | 审查结论和位置 |
| --- | --- | --- |
| 状态结构与字段绑定 | FIFO 时序账本产生加工完成时点、档位和 CPU 后处理相关时点。扩展函数显式写入 `f`、`k`、`temperature`、`peak`、`risk`、`energy`、`drain` 和 `slack`。能耗用完整已有配置的账本值，终窗加固定基底积分。 | P1 三、四章均未发现 NX 式互换。第三章 [simplified.py 第 42–68 行](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_center_only/simplified.py#L42-L68)；第四章 [transfer.py 第 26–37 行](https://github.com/YBEMR/paper/blob/a4281f66568b7d887b3916faa6c165c74d3e9407/research/ch4_quota_transfer/transfer.py#L26-L37)。 |
| 跨窗口温度 | 从父状态保留全节点温度及历史峰温，用当前窗口的分段功耗和时长推进。终窗延长到包含尾部的全局时域；非终窗风险额外考察下一秒预测。 | 两窗口测试分别达到 51°C 和 53.602°C。共享 [传播方程](https://github.com/YBEMR/paper/blob/b95570f9ae5b0cdb26abcdf78701e12f1c644f40/research/m1_transient_thermal_quota_20261126/mechanism.py#L60-L65) 与 [扩展循环](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_center_only/simplified.py#L53-L64)。 |
| 多路径及排序方向 | 最低参考能耗、最早排空、最小热风险和三指标名次折中分别从候选中选取。温度预算内的终端在预测超温项为零时按能耗排。已超温候选先按超量升序。 | 输入分离的单元拟例验证了四类排序和终端方向。共享 [diverse](https://github.com/YBEMR/paper/blob/b95570f9ae5b0cdb26abcdf78701e12f1c644f40/research/m1_transient_thermal_quota_20261126/search.py#L13-L31)、[终端排序](https://github.com/YBEMR/paper/blob/b95570f9ae5b0cdb26abcdf78701e12f1c644f40/research/m1d_thermal_safe_energy_selection/study.py#L35-L43)。 |
| 动态扩束 | P1 从宽度 4 启动。当新增已评估终端达到两倍束宽且剩余时间足够时，可提前重建更宽一轮。当前宽度的候选耗尽且预算有余也可增长。P1 的逻辑不使用 NX 的 `drain >= .8` 饱和度。 | 受控时钟下 8 次认证后由 4 扩到 8。第四章在认证完成处插入让渡，保留原来的扩束判据。共享 [runner.py 第 9–42 行](https://github.com/YBEMR/paper/blob/85969e8ed78cbab4d693122819ebe866e0721bb7/research/m1i_generalization/runner.py#L9-L42)、第四章 [route.py 第 85–97 行](https://github.com/YBEMR/paper/blob/a4281f66568b7d887b3916faa6c165c74d3e9407/research/ch4_early_direct_confirm/route.py#L85-L97)。 |
| 配额与容量 | 频档按合法设备对枚举，整型配额以两类到达数作为边界。第三章通过负载平面整数区间生成补充候选，第四章保留已有候选集合；两者均进入相同的因果 FIFO 账本并排除时序违例。 | 受控候选验证了整数边界及容量，第四章回放过滤了构造的超时行。共享 [mechanism.py 第 57–98 行](https://github.com/YBEMR/paper/blob/b95570f9ae5b0cdb26abcdf78701e12f1c644f40/research/m1_transient_thermal_quota_20261126/mechanism.py#L57-L98)、[sampler.py](https://github.com/YBEMR/paper/blob/b95570f9ae5b0cdb26abcdf78701e12f1c644f40/research/m1e_thermal_quota_ablation/sampler.py)。 |
| 去重与热状态 | 扩展去重键取完整前缀的映射与频率编码摘要，温度由同一场景、初态和完整前缀唯一重建。全局调频提名按映射去重发生在已认证的终端集合，选择代表轨迹会限制搜索域。 | 复现首尾窗口的真重复去除，代码没有按末端温度、配额或设备负载合并不同完整前缀。参见 [扩展去重](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_center_only/simplified.py#L39-L52) 和 [映射代表选择](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_integrated_quality_v2/trial.py#L16-L41)。 |
| 调频提名及安全解保留 | 首先保留安全 incumbent，再选不同设备映射的可调候选，另有机会性超温提名。直接调频后复查映射、期限和连续证书。安全初解仅被能耗认证区间严格更优的安全解替换。第四章提前调频用过的映射不重提，剩余名额保留给其他映射。 | 受控事件验证同映射去重、能耗区间重叠时保留原解，以及热违规和过时结果不覆盖 incumbent。参见 [第三章 direct](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_direct_thermal_final/cold_cell.py#L13-L44)、[DP 再认证](https://github.com/YBEMR/paper/blob/5b6c92468be980da4c679b123565698174eabdfb/research/m6a_global_frequency_mapping/experiment.py#L113-L131)、[第四章 reserve](https://github.com/YBEMR/paper/blob/a4281f66568b7d887b3916faa6c165c74d3e9407/research/ch4_early_direct_confirm/route.py#L13-L21)。 |
| 时间预算及交付 | 正式入口共同使用绝对截止，经子进程监督。映射阶段与调频共享认证事件时钟，最终依据截止内、完整写入的 SAFE 证书。第四章首次安全解在 14 秒内才触发提前调频，最长占用 3 秒且不跨过 17 秒搜索线。 | 源码与截止模拟一致。参见 [strict／best](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_integrated_quality_v1/trial.py#L36-L44)、[绝对截止及监督](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_integrated_quality_v1/trial.py#L55-L94)、[第四章提前调频](https://github.com/YBEMR/paper/blob/a4281f66568b7d887b3916faa6c165c74d3e9407/research/ch4_early_direct_confirm/route.py#L53-L83)。 |

## 回归测试和解释边界

测试直接读取冻结对象中的函数，替换输入夹具和时钟，调用正式状态扩展、调频映射选择、候选窗口和宽度逻辑。P1 夹具使用明显分离的温度、完成时点、能耗及期限字段。第四章通过冻结的 `make` 包装实际扩展函数。原 P1 标准流及已登记混合比例均同时包含 A、B 两类。对从未登记的单类窗口，历史采样器的距离归一化可能出现零除，正式混合比例的结论不延伸到该输入域。

P1 结论以源码追踪及独立函数级测试为依据。正式整机实验及其认证档案继续有效，审查无需重复运行 P1 研究。NX 的候选池物理复放和论文 P1 使用独立状态结构。旧 NX 窗口搜索及其消融组共享错误字段，所以旧组间数值仅保留为历史记录。

[测试源码](formal_audit.py) · [实际观测与各源码 SHA-256](results/formal_unit_evidence.json)
