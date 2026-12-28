# 频率范围对照与复核

## 比较对象

基于 [1fb4073](https://github.com/YBEMR/paper/commit/1fb40734c7d4252fc0b86f5cc7caffee88f233c3) 已保存的[映射筛选方案 P](../x1_ch4_potential_20261228/METHOD.md)，只改变入选映射的精细调频范围。所有脚本只在本目录和指定的运行目录写入数据。未更换正式算法，P2 是上轮的研究候选 P，与已登记的 F-QLDP 有不同的映射选择及验收规则。

| 版本 | 初始映射与筛选 | 正式调频 | 连续电热评价 |
|---|---|---|---|
| QLDP | 第三章 Lean，至多四个不同映射 | 第三章全频率程序 | 调频前后均评价 |
| P1、P2、P3、P4 | P 的预计调频能耗评分，保留至多两个 | 分别限制为上下 1、2、3、4 档 | 只评价调频后排程 |
| Full | 同 P | 直接复用第三章全频率程序 | 同 P |
| Grid | 同 P | 用 P1～P4 的程序遍历全部频率 | 同 P |

Full 用来回答删除正式调频的邻域限制后，复用 QLDP 调频程序能够节省多少时间。Grid 单独核实通用程序的开销，使按档数比较时可以固定同一套实现。Grid 不参与主表能耗共同集的定义。两套全频率程序分别定时、分别重建候选，逐一核对排程哈希、评价结果及获选方案。没有用两次计时的较小值。

对于固定设备映射，令请求 $j$ 的初始频率下标为 $k_j^0$，设备有 $m$ 个可用档位，下标从 0 开始。半径为 $r$ 时，精细调频的允许下标集合为

$$
\mathcal K_j(r) = \{ k\in\mathbb Z : \max(0,k_j^0-r)\le k\le\min(m-1,k_j^0+r) \}.
$$

GPU 有 8 档，NPU 有 4 档。半径达到 3 时 NPU 已可遍历全部频率，后续放宽仅影响 GPU。Grid 把半径设为 8 以覆盖两台设备的全部档位。Full 无半径参数。两者都在每台设备内部选频，保留初始映射和设备内顺序，先调整 GPU，再调整 NPU。固定入口温度下的调频代价与连续温度仿真的最终能耗有区别，跨设备的后处理互斥也会受前一台设备排程影响。扩大范围不保证每个工况的最终能耗单调降低。

- 五个 P 版本及 Grid 保留同一套**映射预估**。最多取 4 种通过完整时序检验的不同映射。超过 2 种才用原 0.5 ms、上下 2 档的单设备前向估计打分，取预计能耗最低的两个。具体递推式与边界处理见[原研究](../x1_ch4_potential_20261228/METHOD.md)。取消半径特指之后的 0.1 ms 正式调频，不更换评分器。各版本实际选中的种子、评分、设备顺序和候选池均须一致。
- 主求解沿用层宽 384、完整组合检验上限 384、600 s 保护时限及 80 ℃ 连续温度上界约束。调频后的所有入选方案均验收，获选者为通过验收且系统能耗最低的方案。无额外映射补查，无初始方案补查。搜索失败与已证明不可行分开统计。
- 复用[输入清单](../x1_ch4_fixed2_20261228/manifest.json.xz)和[原实验设计](../x1_ch4_fixed2_20261228/METHOD.md)。两批各 1,850 组，另 750 组来自 50 个固定配比在 144、152、160 请求/s 和 39、39.5、40、40.5、41 ℃ 下的组合。共 4,450 个不同的完整输入哈希。本次没有生成新样本。原来称为独立批的第二批现在已参加过方法选择。高温批在合计中占 750/4450，不宜把其占比解释为真实应用的发生频率。

## 计时和统计

1. 先在 [登记入口](../../FORMAL_ALGORITHMS.md) 核对 QLDP 与 F-QLDP 的代码身份，逐项校验研究目录与输入哈希，实际求解时核对绑定和配置。QLDP 对应 D285 第二批的 Lean。用上一批 P 的原映射生成及评分函数，由本次 [run.py](run.py) 在进入求解前选择正式调频程序。每次均清空局部配置缓存。试跑 18 组与每进程预热均不纳入结果。
2. Linux x86-64、AMD EPYC 9V74、Python 3.12.16。沿用 9 个单线程工作进程与逻辑核绑定，0～5 负责两类任务，6～8 负责四类任务。每组各方法在同一进程内依次独立求解，按输入标识打乱方法顺序。每次调用都包含输入建模、候选生成、预估筛选（若需要）、调频、验收和失败返回。在求解入口到返回之间同时计进程 CPU 时间与经过时间，不含首次编译、版本切换、数据归档及事后验算。没有把预估或基准的结果直接传给其他方法。
3. 主表和图中求解率、平均 CPU 时间以全部输入为分母。节约比例为 $100(1-\bar T_A/\bar T_Q)$。调频和完整评价阶段使用经过时间，不能与进程 CPU 时间相加。状态格统计为时间窗内允许的频率与时刻组合数，含后来因约束而跳过的格子，排除映射评分。只在可调半径程序中直接记录，Grid 提供同样两个映射的全频率参照。
4. 能耗主表在 QLDP 和五个研究方案全部成功的交集上统计。平均能耗增幅是先逐条相对 QLDP 计算百分比再等权平均。额外能耗以焦耳的均值相减。单独比较方法 A、B 使用它们的共同成功集。对于 P2 原有损失的挽回比例，取 QLDP、P2、待评价版本 A 三方共同成功集，计算 $100(\bar E_{P2}-\bar E_A)/(\bar E_{P2}-\bar E_{Q})$，分母为零或负数时留空。能耗判平容差为 $10^{-9}$ J。对未通过验收的方案不赋零能耗。
5. 取各批次、各任务类别数中配比编号 1、11、21、31、41 的所有工况共 445 组，额外实跑两次。一次反转方法次序，另一次循环移位。每组每个版本先取三次时间的中位数再求均值，单独报告。重复记录要求全部非计时字段一致。
6. 主批按批次和任务类别数分层，各层从 50 个配比编号中有放回地抽取 50 个，保留每个编号的全部实验档位及各算法配对关系。5,000 次重抽样，报告 2.5% 和 97.5% 分位点。区间仅衡量样本组合变化，不能代表跨机器、跨时段波动。分批结果和跨批子集可能重叠，不能相加。

## 复核与复现

在本目录可仅用 Python 标准库重建主表和稳定性统计。完整仓库中的上轮 P 与 C 目录必须可读。绘图需要 Matplotlib、NumPy、fontTools、Liberation Serif 和 Noto Serif CJK。可用 CJK_FONT 指定中文字体集合的位置。

~~~bash
set -euo pipefail
sha256sum --quiet -c SHA256SUMS
(cd ../x1_ch4_potential_20261228 && sha256sum --quiet -c SHA256SUMS)
(cd ../x1_ch4_fixed2_20261228 && sha256sum --quiet -c SHA256SUMS)
work=$(mktemp -d)
export TABLES="$work/tables" IMAGES="$work"
unset ARCHIVE
python -I -S -B analyze.py
python -I -S -B stability.py bootstrap rotations
for f in "$TABLES"/*.csv; do cmp "$f" "tables/$(basename "$f")"; done
python -B figures.py
~~~

完整重跑应使用包含本目录、历史依赖及正式登记的完整仓库。在仓库根目录执行以下命令。使用 Linux、Python 3.12，保持断言启用且逻辑核 0～8 可用。精确计时受机器、负荷及软件版本影响。

~~~bash
set -euo pipefail
D="$PWD/research/x1_ch4_radius_20261228"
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

已准备好工作区时，若只需独立复核归档排程，可以跳过上段最后的重跑命令。重建请求日历、核对资源与截止时间，并重新积分能耗和温度。同一输入的相同获选排程只积分一次，逐个核对所有方法的证书。

~~~bash
export TABLES="$W/review" OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
unset ARCHIVE
python -I -S -B "$D/test_grid.py"
python -I -S -B "$D/verify.py"
cmp "$TABLES/verification.csv" "$D/tables/verification.csv"
~~~

## 归档字段

- observations 中的 batch 文件逐行保存输入标识与七次独立求解记录。arms 按运行顺序存放各版本。pairs 是初始与调频后排程哈希对。cert 为通过标志、系统能耗、峰值温度、连续温度上界及设备映射哈希。plans 保存各个不同的获选排程，三行分别是设备频率编号、开始和完成时刻，时间单位 0.1 ms。rank 中的 pool 保存初始候选哈希，ids 表示入选索引，原始记录从 0 开始，表格从 1 开始。
- cpu、score_s 是总 CPU 和评分 CPU 秒数。wall、cand、dp、ct 分别是总经过时间、候选生成、精细调频、完整验收的经过秒数。slots 逐映射和设备列出设备编号、完整及保留的时刻频率组合数。repeats 保存每组另外两次运行顺序与时间，写入前先核实非计时字段。所有档位选择统一由 protocol.py 定义。
- paired 按输入对齐全部结果。summary 列出总表和分组结果，pair_ 前缀表示与 QLDP 两方的共同解。contrasts 按 base 到 other 比较，时间正差表示花费更多。recovery 针对 P2 额外能耗，分阶段用时另见 timing。discordant 保留求解结果不同的输入，boundary 给出其逐映射温度及余量。tails 保留至少一种方案与 QLDP 相差超过 1% 的升耗工况。P2_to_Full 记录两者任一升耗超过 1% 或 Full 比 P2 更耗能的输入。full_gaps 给出 Full 和 QLDP 能耗不同的工况中每个候选在完整频率下的结果。
- repeated_cases 及 rotation 分别为计时复测的逐条与汇总，intervals 为主批的分层重抽样。prior 汇总版本一致性核对。verification 列出独立复核的误差及温度上界。失败方案的候选能耗只作排查。
