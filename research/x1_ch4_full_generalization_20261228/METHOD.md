# 新样本设计、核查和复现

## 先锁定方法与输入

以 [d6614ef](https://github.com/YBEMR/paper/commit/d6614ef16276e50e80972f3ad896559f75c4d33e) 的 [频率范围对照](../x1_ch4_radius_20261228/METHOD.md) 为起点。使用其中的 QLDP 和 Full 两个版本。Full 是本研究的 P-Full，尚未替代登记的 F-QLDP。先固定[比较方案](plan.json)、输入及程序的[校验清单](design.sha256)，两次运行均校验，不随求解结果换种子或改参数。

- QLDP 采用 D285 第二批 Lean 的登记配置。保留至多 4 个时序可行的不同设备映射，全频率调频，调频前后都作完整电热评价。
- P-Full 仍生成至多 4 个映射。多于 2 个时采用[原 P 评分](../x1_ch4_potential_20261228/METHOD.md)，按 0.5 ms 和上下 2 档估计 GPU、NPU 的可调能耗，取和最小的两个。只在入选映射上执行与 QLDP 一致的全频率调频，验收调频后的排程。失败不补查。粗粒度评分保留原邻域，正式调频不限制档数。
- 两种方法使用相同的入口温度、时间网格 0.1 ms、80 ℃ 连续温度上限、层宽和完整组合检验上限 384、600 s 搜索保护时限。各自独立构造候选和实际求解。驱动程序按 SHA-256 绑定上轮的运行入口，复用其完整的计时函数。运行时对齐请求哈希、候选映射次序、调频排程哈希和验收证书，不将 QLDP 的输出传给 P-Full。

## 如何生成输入

[生成器](generate.py) 沿用[上轮独立批](../x1_ch4_lean_holdout_20261227/generate.py)的设计，扩展了历史排重范围。常规批使用种子 2026122881，NumPy 1.26.4 的 SeedSequence 派生 3 条 PCG64 子流，用于两类任务、四类任务和多场景后续配比。在 128 请求/s 的基准上，两类任务的各类占比在 30%～70% 之间，四类任务在 10%～40% 之间。从满足限制且总数为 128 的整数向量中均匀抽取，再按原有整数投影规则换算到各个负载档。每类场景组合分别抽取 50 对任务配比。两类任务顺次延伸至 8 个场景，禁止相邻场景配比相同。

| 常规实验面板 | 固定条件 | 改变的档位 | 包含工况 |
|---|---|---|---:|
| 负载 | 2 个场景，35 ms，35 ℃ | 80、96、112、128、144、160 请求/s，2 类及 4 类任务 | 600 |
| 截止时间 | 2 个场景，128 请求/s，35 ℃ | 19、21、23、25、30、35 ms，2 类及 4 类任务 | 600 |
| 场景数 | 128 请求/s，35 ms，35 ℃，2 类任务 | 2～8 个场景 | 350 |
| 环境温度 | 2 个场景，35 ms，2 类任务 | 128、144、160 请求/s 与 25、30、35、40 ℃ 交叉 | 600 |

原始面板有交叉。前三个面板共 1,400 个唯一输入，温度面板再加入 450 个，共 1,850 个。同一配比在不同档位下配对使用。汇总只计每个完整输入一次。

[高温负载设计](../x1_ch4_fixed2_20261228/design.py)延续相同的整数投影及边界处理。使用 Python Random 的独立种子 2026122882，另抽 50 对两类任务配比。每对交叉运行 144、152、160 请求/s 和 39、39.5、40、40.5、41 ℃，合计 750 组，固定 2 个场景、每场景 1 s、35 ms 期限。平台均为 P0-S-E0，入口热历史等沿用原清单。

排重只读历史输入。对比上轮 4,450 组及历史生成器原来排除的其他材料，按去掉 ID 的输入内容共计 5,994 个历史键。新批内部与历史输入均无重复的完整工况。每个配比前两个场景投影到各负载后的有序向量对需避开历史相邻场景对，也排除上一批高温配比的 128 请求/s 基准对。新高温批的首对还避开常规批中的相邻场景对。后续单个场景允许与历史场景采用相同配比。多场景实验沿用前缀以保持可比性。[独立检查](check.py)按配比编号逐格核对输入结构与旧版一致，旧数据中的求解结果只用于出表时的历史对照。

常规批两类任务拒绝历史重复 72 对、无变化 5 对、批内重复 2 对。四类任务一次抽足。高温批拒绝历史重复 81 对、批内或常规批重复 10 对、无变化 2 对。每次均继续同一随机流，保留全部满足输入条件的样本，包含后来求解失败的样本。

## 统计和验证

每组同机同核完整求解两轮。第一轮按工况 ID 确定随机先后，第二轮在同一逻辑核内反转工况和算法顺序。每次调用清空局部配置缓存，排除首次编译、预热、数据归档、独立复核的时间。Linux x86-64，AMD EPYC 9V74，Python 3.12.16。9 个单线程工作进程绑定逻辑核 0～8，其中 6 个用于两类任务，3 个用于四类任务。求解时间为入口至返回的进程 CPU 时间，包含失败和预估筛选。每个输入先平均两次，再对全部输入平均。用时降幅按两种方法的平均时间计算。经过时间及各阶段用时另列，不能与 CPU 时间相加。

能耗在两方共同成功集上统计，不给失败工况赋零能耗。gap_pct 为逐工况相对 QLDP 的能耗增幅再平均，ratio_means_pct 则先对焦耳数取平均再计算比例。判平容差为 10⁻⁹ J。候选能耗是仿真系统运行任务时的能耗，不含求解器运行能耗。每个求解器的结果先比对两轮非计时字段和排程，再用独立程序重建请求日历、时序与资源约束，重新积分能耗和温度。相同输入的相同获选排程只积分一次。

分层重抽样使用种子 2026122884，按常规两类、常规四类、高温两类分层，各层从 50 个基础配比编号中有放回地抽取 50 个，保留整组档位和两种方法。5,000 次抽样的 2.5% 和 97.5% 分位点反映样本构成波动。工况并非 2,600 次独立随机抽样。区间不衡量跨硬件波动，若样本差异全为零，重抽样区间为零不能证明新输入也一定相同。

## 如何复核

从完整仓库的本实验目录执行，使用标准库便可重建统计表。保留相邻实验目录。绘图另需 Matplotlib、NumPy、fontTools 和 Noto Serif CJK、Liberation Serif 字体。

~~~bash
set -euo pipefail
sha256sum --quiet -c SHA256SUMS
tmp=$(mktemp -d)
export TABLES="$tmp/tables" IMAGES="$tmp"
unset ARCHIVE
python -I -S -B check.py
python -I -S -B analyze.py
python -I -S -B mix.py
for f in "$TABLES"/*.csv;do cmp "$f" "tables/$(basename "$f")";done
python -B figures.py
~~~

完整重跑时从含本研究的仓库根目录执行，使用固定的历史工作区、启用断言并确保逻辑核 0～8 可用。生成器将从头生成并逐字节核对解压后的输入清单。跨机器、运行负荷及软件版本可能影响计时。

~~~bash
set -euo pipefail
D="$PWD/research/x1_ch4_full_generalization_20261228"
W=$(mktemp -d)
export LEAN_ROOT="$W/lean" EXACT_ROOT="$W/exact" FAST_ROOT="$W/fast"
export X1_LIBS="$W/libs" WORK="$W/results"
git worktree add --detach "$LEAN_ROOT" 5834d548f6ab77ade305da44067fe69b0403908a
git worktree add --detach "$EXACT_ROOT" 918a0f0c99a3547c71da99d31889cee1aacfe87c
git worktree add --detach "$FAST_ROOT" 9ee5957c022bcd8d448555881eef76129cd73935
python -I -S -B "$EXACT_ROOT/research/x1_ch3_simplified_candidate_20261217/pilot/prepare.py" "$EXACT_ROOT"
python -m pip install --no-deps --only-binary :all: --target "$X1_LIBS" numpy==1.26.4 scipy==1.13.1 numba==0.61.2 llvmlite==0.44.0
bash "$D/reproduce.sh"
~~~

只做电热复核时，准备好上述工作区和依赖，跳过最后一行完整重跑，执行如下命令。

~~~bash
export TABLES="$W/review" OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
unset ARCHIVE
python -I -S -B "$D/verify.py"
cmp "$TABLES/verification.csv" "$D/tables/verification.csv"
~~~

## 数据字典

- manifest.json.xz 的 cases 为输入，meta 记录配比编号和所属面板，blocks 与 hot_base 为原始配比。observations 共有 26 个压缩分块，解压后每行是工况标识及其记录。arms 保存首轮决策与计时，repeat 保存反序计时。打包时要求两轮非计时字段和获选排程逐项相同，另保留第二轮非计时字段摘要 repeat_signature。
- pairs 为初始和调频后排程的哈希对。cert 按顺序存放验收标志、仿真能耗、峰温、连续温度上界与设备映射哈希。plans 保存获选排程的频率编号、开始时间和完成时间三行，时刻单位为 0.1 ms。rank 的 ids 从 0 开始，表格中映射序号从 1 开始。
- paired 为两方逐条结果，summary 包含主批、子集及各面板分档。timing 列出两轮平均后的阶段时间和单轮工作量，passes 保留两轮 CPU 数值和平均经过时间。原始时间字段 cpu、score_s 分别记录总 CPU 与评分 CPU 秒数，wall、cand、dp、ct 是总经过时间、候选生成、精细调频及完整验收的秒数。
- discordant 记录求解状态不一致的输入，若没有则只保留表头。gaps 按能耗增幅降序列出额外能耗工况。candidates 记录这些工况及任何漏解中的映射评分和实际调频结果，未通过温度检验的候选不计入能耗均值。verification 为独立电热复核。intervals、transfer、hot_mix 分别给出分层重抽样、历史批对比及高温输入构成。
