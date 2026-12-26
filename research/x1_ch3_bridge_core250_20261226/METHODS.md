# 250 条五方试验的输入、实现与复算

## 这批数据回答什么问题

在 [1683136](https://github.com/YBEMR/paper/commit/1683136880efb1b2a438f1fead080b4cbd31cd16) 的依赖上，按讨论稿首批五个条件，各做 50 条，比较 Bridge、Zhou、Li、CAuWS 和 Yao-GE。[运行前方案](PLAN.md)、[主顺序](sequence.json)和[锁定文件校验值](design.sha256)在求解前生成。代码与前次五方实验分目录，未替换第三章正式登记、论文和任何历史成绩。本批未执行全负载扫描、变温、消融或场景顺序实验。

### 随机样本与配对

1. 按 [core.py](core.py) 的 PCG64 子流顺序抽取两类和四类各 50 对场景。以 128 请求/s 为基准，两类第一类 39–89 个，第二类为余数。四类从每项 13–51 个且合计 128 的有序向量均匀抽取。随机对象是场景内的任务组成，执行时长、功耗与热网络参数由 X1 表给定。
2. 目标负载为 R 时，使用满足占比上下界、总数等于 R 的最小平方误差整数向量。实现从每类下界起分配，每次给边际代价最低者增加一个请求，平局从后面的类别开始加。[独立输入检查](check_inputs.py)逐一验证任意合法单次转移都不能改进误差和字典序。两类从 128 到 160 实际占比偏差上限为 0.3125 个百分点。
3. 历史检查包含 fresh50 目录中的旧计数、主输入、规模与热实验、支持数据，以及文献对照的 550 条输入。共检查 3,110 个不同的相邻场景计数对。早先 2,401 组全网格每场景 120 个请求，与这里的 128 或 160 不同。两类抽样中有 5 对与旧档重合、3 对在至少一档相同、2 对在某档重复，按输入规则跳过。四类无需跳过。检查仅针对这些来源中的有序计数对，不能排除更早资料里出现过相同成分或子序列。
4. 两类、128 请求/s 的两档期限共享全部释放时刻。160 档共享基础编号。八场景沿用前两段，再抽取六段且相邻不同。四类编号属于另一个样本层。250 个条件对应 100 个基础编号。每个条件给同样的权重，总体结果取决于这五组的构成。参见[实际输入](cases.json)、[抽样与映射](sampling.json)、[按编号列出的输入表](tables/inputs.csv)。未上机的负载档只用于检查舍入和重合。
5. 每个场景持续 1 s，同一类等间隔释放，各类相位错开。沿用 0.1 ms 时间步、0.3 ms 预处理、0.2 ms 后处理、0.5 ms 切频、40 ms 尾窗、环境 35 ℃、260 ms 周期历史及连续温度上限 80 ℃。平台为 P0-S-E0，四类用 central。三阶段时序、设备可用时刻、当前频率和温度状态跨场景延续。报告的焦耳数是整机窗口模型的积分值，CPU 秒是离线求解开销。

### 五方的实际入口

| 方法 | 本轮调用与控制 |
|---|---|
| Bridge | [独立子进程入口](bridge.py)只扩充输入字典，调用原 [candidate.py](../x1_ch3_bridge_vs_exact_20261225/candidate.py) 和 [joiner.solve](../x1_ch3_boundary_20261225/joiner.py) 的 Guard 分支。保留前端热评分、先调两条并按需补到四条、空菜单补查和双场景两类交界调整，时序检验上限 384。 |
| Zhou（2018） | [虚拟核适配](../x1_ch3_four_literature_20261225/zl_run.py)，每个设备和频点组成一个虚拟核，枚举 24 个余量参数。 |
| Li（2019） | [热负载与时间余量适配](../x1_ch3_four_literature_20261225/zl_run.py)，12 档余量分别启用或关闭反向降频。两种文献方法的八场景入口均先用独立的旧双场景样本作一致性检查。 |
| CAuWS（2024） | [分块 MILP](../x1_ch3_four_literature_20261225/cauws.py) 块宽 4 或 8、推进惩罚 0 或 4。单次局部上限 2 s，目标间隙 0.002，每配置 150 s，不跨输入复用块。保留达到限制前已获得的合法候选。 |
| Yao-GE（2025） | [适配版 GE](../x1_ch3_yao_fair_20261225/factorial.py)，设备与频率联合编码，种群 100、100 代，二元锦标赛、两点交叉概率 0.9、单基因变异概率 1/N。至多替入一个最早完成时间贪心解，每代至多保留一个可行精英，取末代最优。两项增强为项目适配。 |

对照实现的文献依据和平台差异参见[适配说明](../x1_ch3_four_literature_20261225/METHODS.md)及 [Yao-GE 消融](../x1_ch3_yao_fair_20261225/)。所有方法独立产生候选，未把 Bridge 的搜索或调频追加给对照。论文名称只标识来源，结果只适用于这些 X1 实现和预算。

### 运行、复核与统计

- Linux x86-64，AMD EPYC 9V74，9 个逻辑 CPU，限制数值库线程。起始分配为两类 8 个工作进程、四类 1 个，四类完成后空出的处理器重新预热并参与两类。每条输入的所有调用在同一逻辑 CPU 上串行执行。采用组内平衡顺序，每种方法在五个主位置各出现 10 次。CPU 与墙钟时间从输入准备起至获得最终状态止，含预检、搜索和末次验收，不含预热、进程间通信、写盘与事后审计。单例 600 s 作为总验收上限，复核实耗。各方法内部另有各自的预算和提前判定。
- 主表取每个输入前五次调用，包括 GE 第 0 轮。第 1–4 轮只检验随机性。每组编号 01–10 的五方再按主顺序、同一随机种子重复两次，记录同输入三次耗时中位数。CAuWS 即使条件相同也可能因限时改变结果。重复实验不替换初次记录。
- [归档器](bundle.py)核对工作进程日志、位置和分卷内容。[独立复核](audit250.py)沿用[五方核验函数](../x1_ch3_five_way_20261226/verify5.py)，仅换入本批次的编号、类别及调用顺序。核验过程不调用调度求解器。按输入和排程指纹去重后，重建资源占用、功率事件和历史状态，用矩阵指数积分能耗并检验连续温度上界。复核 GE 初始种群、贪心注入、精英与末代，检查 CAuWS 拒绝的非法排程。两类另用放宽热、切频和后处理冲突后的时序必要条件检查不可行证据。任何有合格排程的输入标为已证可行，仅有失败不足以判不可行。补充调用若单独提供证据，仅计入可行性核对。
- [统计脚本](report.py)和[第二套标准库复算](crosscheck.py)分别从分卷计算。求解率及时间以所有输入为分母。P95 取从小到大第 ⌈0.95n⌉ 个值。仅在同一输入上均成功时比较能耗，正节能率表示 Bridge 更省，绝对差不超过 0.000001 个百分点计平。逐对平均节能率为逐输入计算百分比后等权平均，可能与均值比的降幅不同。共同成功为空时能耗留空。汇总整机焦耳数受到长流长度影响，另报每条流的毫焦/请求均值。
- [区间表](tables/intervals.csv)按任务类别数分层，用基础编号配对重采样 10,000 次，同一编号的同类工况一并抽取。使用百分位 95% 区间。求解差为 Bridge 减对照的百分点，CPU 差为 Bridge 减对照的秒数。能耗在每次重采样的非空交集上计算，defined 给出有效次数。全胜或全败出现退化区间只说明本批无变异。各档同时比较多项指标，区间用于描述不确定性。
- 观察到四类短期限结果后增加[独立失败回放](tight.py)。按独立日历和温度积分重建每个参数尝试中最早无法按期执行的请求下标，同时验证贪心初解能否完成，并读取首轮 GE 的代际记录。比较本批与旧 N4 的最短连续三请求释放跨度只用于诊断。未改变样本、调用和任何主结果。

### 数据文件

| 文件 | 内容 |
|---|---|
| [paired.csv](tables/paired.csv) · [feasibility.csv](tables/feasibility.csv) | 每条输入的求解状态、能耗、CPU 时间、墙钟、温度上界、执行顺序、日历指纹和证据类别。 |
| [comparison.csv](tables/comparison.csv) · [intersection.csv](tables/intersection.csv) · [same_work.csv](tables/same_work.csv) | 逐对比较、固定五方成功集、每请求能耗。分组为总体、三类结构、五个实验条件。 |
| [timing.csv](tables/timing.csv) · [repeats.csv](tables/repeats.csv) · [repeat_summary.csv](tables/repeat_summary.csv) | 含失败时间及不同成功子集，另外列出三轮计时稳定性。 |
| [coverage.csv](tables/coverage.csv) · [seeds.csv](tables/seeds.csv) | 成功集合的组合与 GE 五个种子的结果。 |
| [work.csv](tables/work.csv) · [parameters.csv](tables/parameters.csv) · [cauws_sensitivity.csv](tables/cauws_sensitivity.csv) · [bridge.csv](tables/bridge.csv) | 搜索量、配置尝试、局部及配置时间限制、Bridge 触发和选解信息。 |
| [tight_replay.csv](tables/tight_replay.csv) · [old_tight_calendar.csv](tables/old_tight_calendar.csv) | 紧期限下的失败下标从 0 开始，−1 为完成。旧日历只计算了请求间隔。 |
| [分卷](raw/) · [调用表](tables/calls.csv.xz) · [验收表](tables/certificates.csv.xz) | 每行一个输入，含五方候选、证书、拒绝理由、GE 轨迹与计时。调用表中 main=1 为主样本，repeat=1 或 2 表示计时复测，trial 为遗传种子轮次。 |

## 在完整仓库中复算

在本目录执行。使用 Python 3.12，原运行版本为 3.12.16。核验和重建在临时目录中进行，不重新求解。

```bash
export X1_LIBS="$(mktemp -d)"
python -m pip install --target "$X1_LIBS" numpy==1.26.4 scipy==1.13.1 numba==0.61.2 llvmlite==0.44.0
bash verify.sh
```

从头求解需 Linux、至少 9 个可绑核的逻辑 CPU、完整历史和静态核对所需的 Exact 工作树。以下命令另建临时目录。机器与并发负载可能影响 CPU 时间和限时结果。

```bash
export REG_ROOT="$(realpath ../..)"
temp="$(mktemp -d)"
export EXACT_ROOT="$temp/exact"
git -C "$REG_ROOT" worktree add --detach "$EXACT_ROOT" 918a0f0c99a3547c71da99d31889cee1aacfe87c
python -B "$EXACT_ROOT/research/x1_ch3_simplified_candidate_20261217/pilot/prepare.py" "$REG_ROOT"
bash run.sh
```

图形脚本 [plot.py](plot.py) 使用 Matplotlib 3.10.8、Liberation Serif 和 Noto Serif CJK，运行 `python plot.py` 可由复核后的汇总表绘图。
