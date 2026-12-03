# 数值附录与完整复现

Python 3.11 下，从本目录运行以下命令。安装项使用仓库相邻目录 [冻结依赖](../jetson_orin_reference_mvp/requirements.txt)。绘图使用宋体或 Noto Serif CJK SC，英文优先 Times New Roman。不需要网络、原论文求解器、GPU 或 Android/Jetson 设备。

~~~bash
python -m pip install -r ../jetson_orin_reference_mvp/requirements.txt
python -B study.py
python -B event_attribution.py
python -B audit.py
python -B plot_results.py
~~~

study.py 与 event_attribution.py 接受 --out，audit.py 接受 --results，plot_results.py 接受 --results 和 --out，可将独立复算放到临时目录。图件生成 PDF、SVG 及 300 dpi PNG，Git 按研究仓库已有忽略规则归档 SVG 和 PNG。CSV.GZ 可用 Python 标准库 gzip 或 7-Zip 无损解压后查看。空字段表示给定域内没有对应候选。

| 文件 | 内容 |
| --- | --- |
| [native.csv](results/native.csv) | 132 行。平台原生或外部散热对照、负载、环境和固定/全频域。保存最低能耗、最低峰温、安全最低能耗三组的频率、配额、能耗、峰温和温度余量。计数是 OPP 组 × 配额。未启用设备的频率标签在全域中仍保留。 |
| [pareto.csv.gz](results/pareto.csv.gz) · [scatter.csv.gz](results/scatter.csv.gz) | 原生各情景完整非支配目标点及 35°C 散点图样本。同目标坐标合并为一个代表点。散点抽样不参与求最优与 Pareto 筛选。 |
| [normalization.csv](results/normalization.csv) | 单任务活动能量、GPU/NPU 或 GPU/DLA 比、相对能效缩放、参考能量守恒、热响应形状指标和参考温升。 |
| [one_factor.csv.gz](results/one_factor.csv.gz) | 660 行。按同平台、负载、环境、固定/全频域比较每个因素。matched_native_gap_c 为该因素共同域的基线，delta_gap_c 为变体减基线。共同域的原生最优不一定等于全部原生可行候选的最优。 |
| [crossed.csv.gz](results/crossed.csv.gz) | 240 行四臂记录。00 为双原始，01 只改热结构，10 只改相对能效，11 同时替换。Orin 进行反向替换。interaction_gap_c 是 11−10−01+00。 |
| [event_comparison.csv](results/event_comparison.csv) · [event_metrics.csv.gz](results/event_metrics.csv.gz) | 每个冻结排程与网络、执行顺序、继承条件的峰温上下界和实际仿射功耗积分。比较表按归档排程或加入合法交换后的有限域求最低能耗、最低峰温及安全最优。超出 20–100°C 或未决记录仅留在诊断明细内。 |
| [event_mappings.csv](results/event_mappings.csv) · [event_swaps.csv](results/event_swaps.csv) | 按冻结场景的 A/B 映射计数，以及同频同设备的预处理、后处理不动的主操作互换。详细的原始时间表在 [冻结排程](legacy/plans.json.gz)。 |
| [event_thermal_time.csv](results/event_thermal_time.csv) · [event_traces.csv.gz](results/event_traces.csv.gz) | 热容、最慢时间常数，及 D2/D3 的原生最低能耗、最大边界重置温差两个代表排程的完整事件端点轨迹。重置瞬间保留跳点表示反事实。 |
| [audit.json](results/audit.json) | 冻结文件 Git blob 和 SHA‑256，原生 Orin 与上轮 27 行的能耗、峰温及安全计数一致性，以及归档回放和行数检查。 |

## 稳态口径和温度优化空间

首先使用容量与原生功耗包络筛选固定频档的整数配额。按每种类型和设备的持续时间记忙占用，用忙态减同档空闲功率乘持续时间构造增量活动。恒定热源与线性功耗反馈下，计算

$$
T-T_a = R\{p+\beta\odot(T-T_{ref})\}.
$$

各温度、参考功率和活动账本保持平台原单位。稳态输出中的 1 s 能耗等于系统稳态功率的数值。能耗选择先按能耗、再按温度处理并列。Pareto 前沿来自能耗从低到高的记录性最低温度。安全比例的分母为对应表里报告的有效模型域。P1 的 20–100°C 功耗有效区间适用于稳态和事件回放，控制比较只使用所涉变体共同有效的候选。Orin 变体主列在原生 60 W 包络域比较，同时按变体重算联合高态计数并给出重筛后的 ΔT。

## 连续事件认证

[冻结 P1 独立扫线](legacy/model.py) 用整数 tick 检查释放、前后处理依赖、单元互斥、共享 CPU OPP、DVFS 切换间隔及期限，再按任务、交接、切换的每个事件构造参考功率和温度斜率。每个状态固定的事件段按容量加权对称谱分解解析推进温度，同时解析积分温度相关能量。热导减去功耗斜率后的有效矩阵在所有实际访问的状态上检查稳定。每段的速度在热容加权 Euclidean 范数中不放大。用谱范数上界与左端速度给出节点曲率界，单调段由端点包络，其余用 $M\Delta t^2/8$ 补偿端点内插误差。必要时细分，并在最终温度界加 $10^{-7}$ K 数值余量。没有以窗末温度替代事件间上界。

24 个原生连续归档计划的系统能耗复算与 P1 证书相差小于 $10^{-6}$ J，峰温区间与原证书相交，安全判定一致。对照固定相同的电气模型和输入计划。边界重置仅诊断温度记忆，正常模拟继承全部状态。合法执行顺序互换保持每个任务的核、频率及其他阶段时间，释放、期限、切换时刻与参考功率积分重新复核。用同一证书比较各摩擦因素下的有限归档域。

[freeze_legacy.py](freeze_legacy.py) 可在有原 P1 Git 对象的本地仓库重新抽取源文件。当前研究目录自带可复算快照，具体源对象和文件哈希见 [source_hashes.json](legacy/source_hashes.json)。
