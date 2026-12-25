# MixedPrefix 新样本实验与复核

报告在 fresh50/report.html，可离线查看。下面的相对路径均从解压后的根目录起算。本包只包含本轮实验与复现所需的部分旧程序和数据。正式算法、旧结果与论文均未修改。没有在新样本上重新选择主算法或替换失败输入。平台是基于 Jetson AGX Xavier 的 X1 仿真，部分模型参数由估计得到。

## 先看什么

| 想核查的问题 | 文件 |
| --- | --- |
| 样本从哪里来 | fresh50/plan.md、fresh50/generate.py、fresh50/meta/sampling.json、fresh50/meta/prior_counts.json |
| 输入是否相同 | fresh50/study/cases.json、fresh50/meta/scale.json、fresh50/meta/heat.json、fresh50/tables/records.csv 中的 jobs |
| 每条输入的焦耳数、是否可解、相对节能率 | fresh50/tables/matched.csv、exceptions.csv、coverage.csv、comparison.csv、internal.csv |
| 五方交集与构成变化 | 同目录 balanced.csv、common_J.csv、outcomes.csv、outcome_totals.csv、outliers.csv |
| CAuWS 局部限时及复测 | attempts.csv、late.json、recheck.csv、sensitivity.csv |
| 机制贡献与计算开销 | mechanisms.csv、ablation_per_case.csv、work.csv、cpu2.csv、cpu4.csv、cpu_mechanism.csv |
| 热历史、峰温与认证上界 | thermal.csv、thermal_trace.csv、audit.csv |
| 延长到 8 个场景 | scaling.csv、witness8.json |
| 事后两种简化的交叉对照 | fresh50/postplan.md 及 tables 下的 poststats.csv、postcase.csv、postaudit.csv |
| 双场景未解原因 | tables 下的 relaxed.csv、audit.csv 及 fresh50/relax50.py |
| 逐请求排程及证书 | fresh50/results/方法名/输入编号.gz，为 gzip 压缩的 JSON。Ablation 每个文件含 7 个对照结果，Paths 每个文件含 4 项及按散列去重的排程 |
| 校验结果与设计清单 | fresh50/verify.txt、fresh50/design.sha256、SHA256SUMS |

## 读数和编号

- F2_120_19_01 依次表示两类任务、每秒 120 个请求、19 ms 截止时间、第 01 个场景比例对。新编号在两类和四类内部跨各档共享。同一个类别数下，80、120、160 个请求每秒与 19、25、35 ms 共用 120 个请求每秒且截止时间为 35 ms 的点。共有 100 个比例对，生成 500 条双场景输入。组内重复测量相关，不能按 500 独立样本估计总体不确定性。
- 排重对象是已有任务流中的相邻场景占比有序对。一个比例可以在旧任务流中出现。只对前两个场景的有序对排重。追加场景随机选自同一两类网格，保证与前一段不同。两类原 5 个百分点的 72 对已全部用过，改用 2.5 个百分点网格。四类步长仍为 10 个百分点。种子、剩余抽样框和抽中顺序都在 sampling.json 中。
- 实验一和二共用主结果。实验三重跑 22 条已有热条件。实验四用主样本的 150 条，实验五含主样本的 50 条复跑以及 Q3 至 Q8 的 300 条延伸。共 800 条不同的新输入，另有 22 个旧固定条件。机制与热实验均不用于扩大主样本。
- Both 是冻结的 MixedPrefix 实验版。每场景最多评估 8 个映射，全流组合最多检查 384 次，最多调频 4 条。沿用上一版跨场景评分、配额来源、两类特殊交织条件和认证。四档负载上限为 85%、90%、95%、100%，两类原有尾窗扩展条件仍在。每个频率对内，第一类被迫在 GPU 上执行时保留 3 项，其余分支按实际分配去重后保留 2 项。多场景取消第二遍重复筛除。Global 是包含局部调频评分和调整过的交织规则的上一实验版。Exact 是原正式版，名称是代码标识，不表示全局最优。内部计时均用相同的单次求解内温度曲线复用方式，排除首次编译。
- Zhou、Li 为按原规则重建的分场景算法，cauws 和 niknafs 是独立的 X1 适配。四种对照均按相同的物理模型认证，生成步骤不读取本文候选。本文可利用未来场景提前切频，对照的场景边界处理有所不同。five_no_advance 排除本文发生该行为的输入，不能控制所有先验差异。外部方法的墙钟时间不能用于等开销排名。
- 四种对照的失败仍保留。CAuWS 使用四套设置，每套不超过 150 秒，每个局部整数规划不超过 2 秒，求解器相对间隙为 0.002。允许使用求解时限内返回的未证最优可行局部解。只对主轮触及时限或记录了未证最优局部解的整条输入再跑一次。CArepeat 将这些条目的结果整体替换为复测值，其余保留主轮。CAcheck 是复测原记录，内部 arm 字段仍写为 cauws。对相同且无热约束的局部子问题只缓存求解器正常收敛的排程，候选仍须热检查和全流复核。复测的机器负载及命中率可有差异。此轮没有照搬旧注册协议中的全部冷启动计时条件。
- 表中 Both、Exact、Global 及四种外部方法的非空数值都是焦耳数。pair 对应两种算法都解出，five 对应同一轮所有五种方法都解出。mean 为逐条计算 100 × (1 − 方法能耗 / 参照能耗) 后取算术平均，单位为百分数，正值表示该方法节能。pooled 是两边总焦耳数之比换算的节能率。胜平负按节能率绝对值不超过 0.000001 个百分点判平。失败样本能耗空缺。balanced.csv 的 fixed_pair 或 fixed_five 还要求对应两方或五方在同一轴的三个取值全部成功。
- 调频前对照 Before 取相同全流候选初始排程的安全最低能耗。First 只调第一条时序可行路径，NoLocal 在跨场景排序时改回局部初始分数，保留相同上限。Sequential 逐场景固定能与当前前缀衔接的局部映射。OneLevel 只留 100% 基础负载档，低负载来源与原有扩展条件仍保留。主机制实验共用部分计算，只比较解与能耗。另跑 3 轮独立计时，检查获选排程散列后按输入取中位数再汇总。记录了全部失败的 CPU 时间。每个 CPU 值以秒计。
- Drop98、KeepNew 是事后对原始两种规则的交叉拆分，仅用于解释差异。主轮数字不包含额外调参、组合扩展或按输入择优。poststats.csv 的 loss 和 gain 子组根据已知结果选出，只用于诊断。没有把这两个子组当成新独立验证。

- 路径上限事后补测另存于 pathstats.csv、pathdelta.csv、pathrecords.csv 与 pathaudit.csv。每条任务流保留 Limit1 至 Limit4 四种独立运行。额外增耗以 4 条版为分母，节能率以相应限制版为分母，step_mean 以上一档为分母。这里每个方法每条只跑一次，和 150 条机制计时的三轮中位数分开。

## 一次未完成的求解记录

CAuWS 单进程复测完成 124 条后，F4_160_35_41 在局部求解的模式分配校验处中止，原错误为 MILP incumbent has invalid mode assignment。这次没有产生完整记录。保留已完成的 124 条，沿用相同参数与缓存继续完成剩余 21 条。异常所在输入没有被删除，主轮结果保留。详情见 fresh50/tables/interrupt.json。

## 不可行性和漏解

先区分求解时给出的证明和完成主轮后追加的验证。outcomes.csv 的 proof 与 unsolved 是主轮当时状态。对全部 250 条两类输入，用独立日历和最快执行时间分别跑两份状态递推，对照每条能否完成和第一个失败请求。所有双场景的未解输入均未通过放宽约束后的时序检查。

保留已确定的预处理就绪时间和后处理所需的 2 个时钟单位。一个单位为 0.1 ms。忽略温度、切换开销、后处理互斥，允许每个请求使用所在设备的最快档。相对时限统一，因此按发布时间先后，就绪时刻与截止时刻都单调不减。若同一设备相邻两项逆序，较早发布者在原先较晚发布者开始时已经就绪。把两者按发布顺序连续执行，较早发布者的完成时刻不晚于原来的完成时刻，较晚者也不迟于较早者的旧截止时间。故只须考虑每台设备内部与发布顺序一致的分配。

状态为 GPU、DLA 的最早空闲时刻。对下一个请求分别尝试两台设备，更新对应空闲时刻为原空闲时刻和就绪时刻的较大者再加最快执行时长。去掉超过截止时间减 2 的选择。若一个状态在两台设备上都不晚于另一个，后者不能改善任何后续可行性，可以删除。状态集为空就是原问题无解的充分证据，非空本身不足以证明原问题可解。两类验证中非空的 204 条另有真实合规排程。此检查不用于求解打分。

Q8_02 独立补查只提高组合检查范围，核对原有 384 个组合及其顺序一致。第 668 个组合时序通过，并在全流调频前通过独立热认证。这是可行性的证据，不能替代原来的失败记录。该排程和复核误差保存在 witness8.json。

## 无需求解即可复查

解压后在包根目录运行校验。以下第一部分只依赖常用 Linux 工具与 Python 3.12 标准库。脚本会按原始排程还原统计表，核对输入、散列、所有组的样本数和平均值，并检查证书与结果表的一致性。先保留解压原件，以便对照。

~~~bash
sha256sum --quiet -c SHA256SUMS
bash fresh50/restore.sh
~~~

如需独立重建所有物理证书，以下命令安装原有版本的模型依赖。版本与本次复核相同。fresh50 下的脚本使用相对位置寻找它们。

~~~bash
python3 -m pip install --target exact/.pythonlibs -r exact/pilot/requirements.txt
cd fresh50
python3 -ISB audit50.py --once
python3 -ISB postread.py
python3 -ISB paths_read.py
python3 -ISB relax50.py
python3 -ISB diagnose8.py
bash restore.sh
~~~

全量重新求解时，另外复制一份解压目录，保留输入、源码和新复制的依赖。将副本中的 fresh50/results、fresh50/tables 以及可能已生成的 fresh50/blockcache 移至副本之外，随后从副本的包根目录运行 bash fresh50/rerun.sh。存在的结果会自动跳过，未清理时不会重算。脚本按本次 Linux 环境写了 CPU 0 至 8 的亲和性，其他机器应按实际可用核号修改 taskset 参数。批处理只有依赖关系固定，启动时点与系统负载可能不同。CAuWS 的限时结果与实测 CPU 耗时可能变化。rerun.sh 复现求解和统计。报告说明与结果解读专用于此轮归档样本。

复现归档报告可在解压目录运行以下命令，需要 WeasyPrint 70.0、Poppler 与 Noto Sans CJK SC 字体。报告为离线 HTML 和同源打印版，图表为内嵌矢量图。独立 SVG 在 fresh50/charts 下。

~~~bash
python3 -m pip install --target printdeps weasyprint==70.0
bash fresh50/render.sh
~~~

inputs.json 是历史实现的来源清单，其中只有本轮求解实际需要的 exact 目录以及执行链的依赖随包提供。旧实验结果不作为本轮候选来源。design.sha256 记录了主实验设计及关键实现。SHA256SUMS 覆盖本次交付的所有文件，不包含自身。结果目录中除 Ablation 和 Paths 外每份文件代表一条方法和输入的完整记录。独立重算按输入和排程散列复用已核对的相同排程。
