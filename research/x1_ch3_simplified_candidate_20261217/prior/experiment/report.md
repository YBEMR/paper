# 第三章逐场景适配与消融实验

本包记录 2026 年 12 月 17 日的 X1 仿真。主问题是逐场景决策、跨场景联合搜索、全流调频各能改善多少能耗和安全交付，并与四种独立文献适配比较。所有比较均使用同一版 X1 任务与硬件模型。实验没有变更正式登记、论文或第四章。

## 文件索引

- `tables/cases.csv` 按工况列出能耗、状态、节能率及比较集成员标记。第一个下标 0 表示调频前，1 表示允许调频后保留初始方案和调频结果中较优的安全方案。J1 是完整 D。能耗单位为 J，空值表示没有安全结果或不属于该组。
- `tables/contrasts.csv` 按 reference 作分母，比较 method 相对它的改善。每项先算 100 × (1 − method / reference)，再等权平均。正值表示 method 省电。两者差值的绝对值不超过 10⁻⁷ J 算平局。胜、平、负按 method 计。same_plan 单独比较完整排程哈希。
- `tables/coverage.csv` 用全部指定输入计算安全交付。formal 是 88 项正式工况。registered 为 109 项登记工况，已包含这 88 项。thermal 为 14 项临界温限，mixed_thermal 为 1 项交替热压力，prior_holdout、seven 分别为 4 项较早留出及 2 项七场景留出。此前已分析过这些留出，不作为新盲测。其余按任务种类、场景数量、负载变化模式拆分的组之间会重叠。
- `tables/records.csv` 给出 1,333 条记录的状态、能耗、排程哈希、温度上界和辅助计数。`tables/verified.csv` 为独立复算。每个版本的非安全状态都列出，no_winner 不构成不可行证明。
- `tables/decomposition.csv` 与 `tables/decomposition_summary.csv` 提供同分母的贡献拆分和交互量。`tables/first_nomination.csv` 为首个调频候选的反事实分析，使用完整 D 已有的候选证书，没有额外调用求解器。
- `tables/baseline_changes.csv` 给出新旧文献适配的逐项差异。change_pct 为新版相对旧版的节能率，正值表示新适配更省电。old_saving_pct 和 new_saving_pct 分别为 D 相对旧、新适配的节能率。旧版使用已有记录，本轮所有新版方法均重新运行。
- `tables/solver_attempts.csv` 是 CAuWS 和 Niknafs 逐组设置的尝试结果。setting_time_limit 表示单组时间耗尽，subproblem_time_limit 表示局部求解限时未给出可用解，milp_no_incumbent 表示局部模型未取得整数方案。求解器可以在局部时限内返回已有可行解，表格未统计所有这类内部时间触顶。单次尝试失败后继续其余预定设置。
- `out` 为消融及补充对照，`production` 为 CAuWS 和 Niknafs，`zl/out` 为 Zhou 和 Li。压缩回执为 UTF-8 JSON，包含工况、初始状态、获胜完整排程和证书。共享一次运行的调频前后输出分别存档。9 × 109 + 4 × 88 = 1,333 份输出，不能用作独立样本数。
- `pilot/raw` 是此前 D 的对照回执，仅用于验证重跑一致性，未计入本次样本。所有 109 项 J1 的状态和获胜排程哈希均与此前 D 一致。J0 的获胜哈希也与原回执的 seed_best 一致。各消融方法的本地候选、频率和逐请求设备分配序列按工况做 SHA-256 一致性核对。

## 主消融与补充对照

S 每次只确定一个当前场景的配置。按照与 D 相同的场景平均功耗近似和预测入口热状态，依预测能耗排序。依次尝试并固定第一个时序可行的配置，继承前缀，之后不改动已有任务。J 用既有 D 的映射优先逐层搜索，保留至多 384 个部分组合，最终至多选取 20 个初始方案。两种方法的局部候选生成、时序回放、热认证和温敏动态规划相同。两者都按离线 X1 时序规则执行。开关只影响获选范围，0 读取调频开始之前的最优安全初始解和对应阶段证书，不做二次求解。只统计总能耗，不从这些共用前缀的批次推导加速比。

S1 只有一次调频，J1 至多对四个不同映射调频。初始方案全部超温且入口合法时，S1、J1 都沿用低峰温优先的恢复规则。调频保留设备分配与同设备任务顺序，可改频率和时刻。S0 或 J0 没有安全输出时，不能把调频恢复效果换算成节能率，只计安全交付变化。

检查 S1 与 J1 差异时，用 Jsingle 表示只将联合搜索的初始最优方案调频一次，用 Jfirst 表示只执行原始 D 提名的第一项调频，二者都允许保留初始最优解。Jsingle 单独复算，Jfirst 从 J1 的完整认证记录提取，不重复保存调频后未获胜排程。Jsingle 只在有初始安全解时有意义，不执行超温恢复。按 S1 的能耗为统一分母，把 S1 到 Jsingle，Jsingle 到 Jfirst，Jfirst 到 J1 三项节能加总。给定顺序下，依次反映初始搜索变化、单一调频对象的选择变化以及增加调频名额的收益。指标属于顺序拆分，不能直接外推为无条件因果效应。

P 使逐场景版本有多条独立的路径。设定 1 到 20 的固定名次，第 k 条路径每个场景都按局部预测能耗排序并优先考虑不同映射，首先尝试第 k 名。没有相应名次或该项时序失败时，按本场景能耗顺序回退。每条路径独立向前，不做跨路径的场景拼接。所有路径合计最多检查 384 个前缀。P 和 J 共用 20 个初始方案及 4 个调频名额上限，前者的检查单位是前缀，后者是完整组合，实际方案数与耗时均可能不同。P 属于消融补充，不是文献算法。

F 保留 D 的联合搜索及全部名额，仅在预测累计能耗时，将每一段的入口温度设为全流入口温度。排序时每段预测能耗由该段局部配置和已知初温决定，路径得分可直接相加。为隔离评分效果，试验代码仍保留原矩阵运算，没有测量精简实现的速度。最终时序与连续电热复核始终使用真实连续轨迹。该结果不能说明可以重置真实温度，也不能推出第四章时限结果不变。

交互项定义为 100 × (S1 + J0 − J1 − S0) / S0，符号表示联合使用时节能率超过或低于单独使用两项节能率之和。式中变量代表同一工况的能耗。只在有明确分母的共同安全输入上计算。两类与四类任务的差异、重复负载和时间窗变化属于描述性结果，未经随机抽样或显著性检验。

## 文献适配的范围

Zhou 和 Li 的分派与局部降频沿用既有 X1 适配参考。Zhou 使用静态模式分数，未恢复原文每次试放的完整热筛查。Li 使用温度与热阻修正分派、场景内逆序局部降频，结束时刻锚定。场景间传递末次频率、设备可用时间、CPU 后处理预约和按实际功率事件递推得到的边界温升。每条路径固定 ρ 和模式，完整排程最终择优。更具体的规则见 `zl/README.md`。

CAuWS 的局部整数规划在第 4 或第 8 个请求、场景末尾两者中较早处截断。保留原有局部前缀固定、热筛查和缓存策略。目标中的活动能耗代理沿用完整任务流初温，候选筛查按块平均近似推进温度。该代理不会逐事件再现边界尾部的热效应，完整排程统一连续认证。每组设置最多 150 秒，每个局部模型最多 2 秒，有可行解时允许接收。Niknafs 按到达滚动重规划，保留原有的 1 或 4 个请求预测窗口，允许跨界。两者各固定四套设置，每条设置独立运行，不拼接不同设置的场景。

Zhou、Li、CAuWS 不允许将新场景的切频倒排到上一场景。S、J、P、F 为离线配置决策，按既有回放和调频规则，允许已知下一请求时在场景开始前切频。Niknafs 有限预测亦可跨界。详细计数见 records 的 early_switches 及 max_advance_ticks，每 tick 为 0.1 ms。common_new_no_advance 专门排除 D 发生提前切频的输入，属于敏感性检查。单一任务流上有多参数离线终选，各基线拥有的未来信息与时间限制不完全相等。上述方法均未借用 D 的配额、组合搜索、候选提名或全流调频。运行记录不支持严格等时或原论文算法优劣排序。

旧版 CAuWS 与 Niknafs 使用上一次独立适配记录，不使用共享候选的旧增强版。common_old、common_new、common_both 分别为 D 和四条旧适配共同安全、D 和四条新适配共同安全、D 和新旧全部适配共同安全的工况。涉及交付集合变化时应优先用 common_both 比较改动。Niknafs 的设定未改，重新执行是为了确认可复现性。每种方法分别在自己的预设设置中选能耗最低的安全排程。

## 数据复核与重跑

仅复核文件完整性、汇总和配对均值，用标准库即可。在解压目录执行以下命令，保留 Python 断言。

```bash
python -B experiment/check_records.py
```

若要从输入重新求解，须有包含原始提交对象的 YBEMR/paper 本地仓库。实验包不复制上游仓库文件。恢复程序通过 git show 只读两个提交，逐文件检查指纹，不切换分支。核心模型和旧表来自 [Core 研究实现](https://github.com/YBEMR/paper/tree/1e9231485906af8860b72158d0994e4cb42b14a8/research/x1_ch3_core_candidate_20261214)，独立对照源自[独立适配档案](https://github.com/YBEMR/paper/tree/552d6c7010bcc61d7cb65f245b76e1e6aacaa23e/research/x1_ch3_baseline_independence_20261210)。Zhou 和 Li 分派来源见 zl 目录。建议在第二份解压副本中使用 CPython 3.12，复核前保留原始数据。

```bash
python -m pip install --target .pythonlibs -r pilot/requirements.txt
python experiment/restore.py /path/to/paper
python -B experiment/audit/audit.py experiment/out experiment/production experiment/zl/out -o experiment/rechecked.csv
python -B experiment/src/analyze.py
```

以下为重新求解命令。请只在用于重跑的副本中执行，以免覆盖原始证据。batch 会跳过已有同名结果，因此先把输入包自带的结果目录更名。四种消融方法按单独进程运行，工作进程按任务维度、电气画像和温限分组。原始运行按主消融、补充验证和敏感性检查分批执行，分批边界不用于比较时间。新机器的墙钟限时可能改变 MILP 的个别输出。

```bash
mv experiment/out experiment/archived_ablation
mv experiment/production experiment/archived_native
mv experiment/zl/out experiment/zl/archived_scene
python -I -S -B experiment/zl/run.py --formal
RESULT_PATH=production BLOCK=5 python -B experiment/src/batch.py 6 cauws,niknafs
BLOCK=16 python -B experiment/src/batch.py 3 seq,joint,pool,fixed
BLOCK=12 python -B experiment/src/batch.py 3 seq,joint,pool,fixed $(cat experiment/others.txt)
python -B experiment/audit/audit.py experiment/out experiment/production experiment/zl/out -o experiment/tables/verified.csv
python -B experiment/src/analyze.py
```

报告使用当前实测数据和相应的文字解读。若重跑的结果有变化，应同步更新解读。独立积分程序重新生成请求和功率事件，核对设备占用、切换间隔、后处理和期限，复算总能耗与连续温度上界。相同的物理输入、初态、温限和排程共用复算。它共享 X1 参数模型，不构成硬件实测。非安全结论保持原分类，不由预算内失败推导不可行性。
