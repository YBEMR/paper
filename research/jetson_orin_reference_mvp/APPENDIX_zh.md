# 可复算数值附录

使用 Python 3.11，在本目录依次运行以下命令。数值只调用整数枚举、线性代数和确定性 FIFO 复放。绘图使用中文宋体或 Noto Serif CJK SC，英文优先 Times New Roman。

~~~bash
python -m pip install -r requirements.txt
python -B validate.py
python -B plot.py
~~~

复算可用 --out、--results 和 --figures 指向临时目录。以下 CSV 可离线计算。空白表示无对应可行方案或观测；计数为**频率对 × 整数配额**，某引擎关闭后其频率标签仍枚举，不能将计数当成独立硬件工况数。

| 数值文件 | 复算内容 |
| --- | --- |
| [checks.json](results/checks.json) | 模块功率加法、场景/表格规模。脚本还断言非负功率、频档插值、时延锚点、热网稳定性、平衡残差及四/五节点同稳态。 |
| [power_curves.csv](results/power_curves.csv) · [single_job.csv](results/single_job.csv) | 10 GPU + 3 DLA 档功耗、高低端点与基准；A/B/M 的主处理、端到端、串行服务率和活动增量能耗，附由公开 GMAC/J 推导的每次推理能耗。 |
| [capacity.csv](results/capacity.csv) · [frequency_pairs.csv](results/frequency_pairs.csv) | 三种负载、三种映射、全频档与最高频对，按容量及功率筛选，并对每一频率对给出整数配额数。M/B 对照收入容量表。 |
| [held_quota_pairs.csv](results/held_quota_pairs.csv) | 各负载固定其最低功耗配额，再对所有频对重算。超容量行在计算形式功耗时对利用率截至 1，不能视为可交付能耗。 |
| [fifo_witness.csv](results/fifo_witness.csv) | 按映射保留标称最低功耗方案，均匀到达 20 窗，给出延迟、最终排空时刻和窗口边界待完成请求。 |
| [sensitivity.csv](results/sensitivity.csv) | 单因素及联合压力 × 三种负载 × 两种网络 × 三个环境。power_* 是按 70°C 功耗排序且暂未加温限的方案；steady_* 是加温限后按实际稳态功率最小方案。 |
| [thermal_summary.csv](results/thermal_summary.csv) · [thermal_trace.csv](results/thermal_trace.csv) | 持续和轻→重→轻各段精确稳态、1 s 网格峰值、尾温、最慢时间常数和首个超限样本。轨迹持续段每 30 s、负载变化每 5 s 导出，并保留段端。 |
| [thermal_horizon.csv](results/thermal_horizon.csv) | 45°C、B=100 的两种初温和多种重载时长。feasible 指可给出连续温度上界证书；endpoint_feasible_candidates=0 表示所有候选在末端即超限。 |
| [external_thermal_check.csv](results/external_thermal_check.csv) | 公开温度时序摘要、箱体热事件，以及按观测功耗量级在候选热网得到的端点对照。 |

## 容量与功率

- 设一个窗口内某类任务有 $n_i$ 个，交给 DLA 的整数为 $x_i$。GPU 占用 $\sum(n_i-x_i)(t_{G,i}+h_i)$；DLA 占用 $\sum x_i(t_{D,i}+h_i)$。毫秒总数除以 1000 得秒。fallback 情景给 GPU 再加 $\sum x_i\phi t_{G,i}$，DLA 仍保留来源时延。并发压力情景放大两加速器的占用。CPU 前、后核分别累加 $\sum n_i c_i$。任一阶段占用大于 1 s 即容量超限。
- GPU 时延 $t_{G,0}[1+s_G((f_0/f)^p(8/k)^q-1)]$，按 MAXN 和 15W 两模式数据，在 $p=q=1$ 的假设下确定 $s_G$。DLA 时延 $t_{D,0}[1+s_D((1600/f)^p-1)]$，每个指数都重新拴定两端。模式端点并不识别独立频率、TPC、EMC、Falcon 与软件栈影响。
- 启动基准 $P_{\mathrm{on}}=\eta P_\mathrm{low}$；启用引擎平均增量为 $P_{\mathrm{on}}+u(P_\mathrm{high}-P_{\mathrm{on}})$。名义 $\eta=0.5$。GPU 816 MHz 与 DLA 1369.6 MHz 中档分别反推出等效利用率 0.833 和 0.680，工具占用未给出。CPU 平均增量为 $0.4(u_\mathrm{pre}+u_\mathrm{post})/2$ W。联合高负载复算 $11.4+0.4+17.2+3.6=32.6$ W，较 32.5 W 高 0.1 W（0.31%）。
- 切换等待占用对应引擎；附加能耗按每窗 $E_\mathrm{sw}/1\mathrm{s}$ 积入平均功率。预算约束把 $E_\mathrm{sw}/\Delta t_\mathrm{sw}$ 同时叠到双方均达高态的上界，再乘 $1+\alpha(80-70)$ 并加 0.1 W。该温度修正以模型节点均不超过 80°C 为前提。固定 1 s 的平均 W 与 J 数值相等；公开单次能耗用 GMAC/次除以 GMAC/J 后乘 1000 得 mJ。

## 热网络与连续约束

四节点为 CPU/GPU/DLA 各通过局部 $R_{jp}$ 连到公共 TTP，TTP 经 $R_{pa}$ 接环境。五节点在 TTP 和环境之间增加热容，并把原 $R_{pa}$ 串联分为 20% 和 80%。同热源下两网的结点和 TTP 稳态相同。TTP 稳态温升为 $P_{\rm module}R_{pa}$，局部结点再增加 $p_iR_{jp}$。

设温升 $\theta=T-T_a$、热容矩阵 $C$、接地热导矩阵 $G$、热源 $p$，固定功耗下 $C\dot\theta=p-G\theta$。非零功耗斜率 $\alpha$ 下，有效热导为 $G-\alpha\operatorname{diag}(p)$，恒定源为 $p[1+\alpha(T_a-70)]$。逐节点最大功率构成的热导下界通过正定检查，覆盖对应情景的全部容量且功率通过候选。矩阵指数推进，每次切换传递整个状态向量。

固定功耗的重载时长另给连续上界。矩阵 $-C^{-1}G$ 的非对角项非负、行和不大于零，故传播矩阵非负且无穷范数不超过 1。在任意小区间内，用左端 $\|\dot T\|_\infty$ 作全段斜率上界。该区间的温度至多为两端点的较高值加上斜率上界乘半个步长。前 20 s 取 0.05 s，此后取 0.25 s。证书只覆盖阶段平均功率模型，尚未纳入瞬时功耗脉冲、在板风扇控制和硬件限频。

FIFO 见证复放 20 个 1 s 窗口，用整数比例逐步分配到达任务并跨窗保留队列。求解所需的逐请求期限、真实到达抖动、传输队列与 fallback 依赖应在后续适配中显式提供。
