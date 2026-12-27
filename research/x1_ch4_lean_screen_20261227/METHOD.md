# 第四章第一轮实验复现说明

## 版本和输入

本目录为研究分支的实验材料，独立于论文源码与算法登记。正式来源为 [MixedPrefix Lean](https://github.com/YBEMR/paper/tree/5834d548f6ab77ade305da44067fe69b0403908a/research/x1_ch3_exact_plus_slim_20261226) 的第二批配置。使用 [原始清单](../x1_ch3_exact_five_20261226/manifest.json) 的 layout 与 thermal 按 tag 取并集。主实验 1,400 组，温度实验 600 组，重叠 150 组，实际共 1,850 组。场景数量实验也用于第三章的独立调度对照，此处只算一次。两类任务 1,300 组，四类任务 550 组。不同档位复用同一配比或长任务流的前缀，不能视为 1,850 个独立随机样本。

[静态核对回执](identity.json)来自登记脚本。实际计时使用 [runner.py](runner.py) 作为批处理驱动，直接读 follow.json 的 extra.Lean 并绑定 variants.enable、standalone.solve、Select.map_candidates 和 compact，替代 next_worker.py 中面向原批次的队列和记录输出。F4 使用原版求解函数，F1 至 F3 只改 width。原参数为 Quota、R、First、4、Init、映射多样性开启、独立选择关闭。沿用 384 层宽及完整组合检查上限、600 s 搜索控制、0.1 ms 时间步、80 ℃ 连续温度上限。各输入使用原始的请求、设备初始频率、热历史与环境温度。无新增的时间窗裁剪、频率抽样或额外调频路径。

## 方法

- F1 至 F4 分别最多保留 1、2、3、4 个不同的设备映射。每个映射沿用首个时序可行方案，按入口温度调频，调频前后都进行完整评价。
- S1 至 S4 保留对应的映射上限。时序检验后直接调频，先对调频结果做完整评价。如果全部未通过，再完整评价已考察的初始方案。调频前的完整温度轨迹不参与 Lean 的动态规划，因此不需要先行计算。未完整评价的方案不能输出。
- AF2 与 AS2 都先考察两个映射，之后每增加一个映射就判断一次。只要已有可行方案就停止，否则最多考察四个。AF2 完整评价初始与调频方案，AS2 仅根据调频后的可行性停止，所有调频结果均不可行才补查初始方案。若搜索空间耗尽，提前结束。未达到两个映射时同样返回已有的最佳可行方案。
- GS2 与 CS2 使用相同的选择性评价方式。从第二个映射起，GS2 在已有可行调频方案、当前调频方案也可行且新增改善率小于 0.5% 时停止。改善率为 max(0, 旧最小能耗 − 当前方案能耗) / 旧最小能耗。CS2 在至少有两个可行调频方案且当前最小、次小能耗之差不超过最小能耗的 0.5% 时停止。最多四个映射。0.5% 来自讨论时的示例，在本轮计算前固定，未按结果搜索最佳阈值。两条规则都不能保证最终损失小于 0.5%。

F1 至 F4 使用原批量候选接口。其余八种方法把同一映射枚举循环改成逐个返回，调频后可继续迭代，不从头重跑。分层组合仍全部构造。除评价顺序与按需停止，候选打分、时序检查、调频与完整电热评价沿用原函数。固定上限的成对比较包含这部分代码组织开销。AF2 与 AS2 使用相同的逐个返回接口，可用来核对选择性评价的独立作用。每个输入检查所有版本的初始和调频方案均与 F4 对应前缀的排程哈希完全相同，所评价的相同方案结果一致。跨机器的历史排程哈希另行报告。

## 统计

每个输入、每种方法独立实际求解一次。9 个进程各自绑定一个逻辑 CPU，2 类和 4 类分别用 6 和 3 个进程运行。各进程内串行，每条任务流按固定随机次序轮换方法，调用前清除场景菜单并初始化对应配置。各进程先做 4 次不计入的预热。主指标为求解调用的进程 CPU 时间，含求解器内部可行性检查、失败的求解及不可行判定，剔除预热、配置切换、归档与离线统计。四类任务按原入口批处理，同一进程内复用其固定画像及历史入口。阶段耗时为经过时间，不与 CPU 时间相加。计时受系统负载、硬件及首次特化影响，较小差异不作稳定排名。

- 求解率的分母为该组全部输入。proof 为容量不可行证明，empty 为无候选，timing 为未取得时序可行候选，temperature 为已有方案均未通过温度检验。搜索失败不自动说明问题无解。
- 计算时间降幅为 1 − 方法平均 CPU 时间 / 同批 F4 平均 CPU 时间。加速比为前述比值的倒数。每组输入的平均映射数和评价次数包含零次的失败调用。
- 每种方法与 F4 取共同成功集。平均能耗增幅按每条任务流的能耗比减一后等权平均，不能用两列平均能耗相除替代。P95 使用从小到大的第 ceil(0.95 n) 项。另列超过 1% 的条数、最大损失和共同成功集的平均焦耳数。common12 仅取全部版本均成功的输入。
- 每个可交付方案由原求解器验证时序、资源占用和连续温度。离线核对器不再做物理积分，按 F4 的证书和候选次序独立重建所有方法的停止位置、应评价的排程及胜者，并检查成功方案的温度上界。原始记录保存排程哈希和评价摘要，不含逐请求时刻矩阵。

## 复现

在主仓库另备两个固定工作区。实际执行环境为 Linux x86-64、Python 3.12.16、Intel Xeon Platinum 8573C，核心编号 0 至 8。若机器绑定的编号不同，需调整 launch.sh 的绑定编号。先在仓库根目录执行以下命令。已有相应固定工作区及依赖时直接使用。

```bash
export LEAN_ROOT="$PWD/../paper-lean-5834d54"
export EXACT_ROOT="$PWD/../paper-exact-918a0f0"
export X1_LIBS="$PWD/../x1libs"
git worktree add --detach "$LEAN_ROOT" 5834d548f6ab77ade305da44067fe69b0403908a
git worktree add --detach "$EXACT_ROOT" 918a0f0c99a3547c71da99d31889cee1aacfe87c
python "$EXACT_ROOT/research/x1_ch3_simplified_candidate_20261217/pilot/prepare.py" "$EXACT_ROOT"
python -m pip install -t "$X1_LIBS" numpy==1.26.4 scipy==1.13.1 numba==0.61.2 llvmlite==0.44.0
python research/formal_algorithm_registry/check_ch3.py --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean
cd research/x1_ch4_lean_screen_20261227
sha256sum -c SHA256SUMS
```

复核主批和补充批的全部归档、重建汇总表时，使用以下命令。分析仅需标准库，且要求 LEAN_ROOT 包含旧版输入清单及 tables/calls2.csv.xz、tables/inputs2.csv。

```bash
D=$(mktemp -d)
TABLES="$D/check" python analyze.py
TABLES="$D/check" python robust.py
diff -r tables "$D/check"
```

独立重跑使用新的输出目录，保留原始记录。绘图使用 Matplotlib 3.10.8 和 Noto Sans CJK，可用 CJK_FONT 指定字体路径。

```bash
D=$(mktemp -d)
export OUT="$D/raw" TABLES="$D/tables" LOGDIR="$D/observations"
bash launch.sh
python analyze.py "$OUT"
python plot.py
```

日志每 200 个输入压缩为一个 JSONL 文件，最后一包 50 个输入。每行依次为任务流标识和按实测次序排列的版本字典。每次调用记录 cpu、wall、ct（完整评价）、dp（调频）秒数、checks、状态、胜者标识、调频前后哈希对 pairs 和证书字典 cert。证书的五个字段依次为是否通过、能耗 J、峰温 ℃、温度上界 ℃ 和映射哈希。容量证明直接返回无候选。旧档复核及对应哈希见 analyze.py。

## 补充数值复核

本机默认数值库的 F4 与历史记录有调频后排程差异，因此单独进行两步复核。

1. 对三条 40 ℃ 热边界输入和一条常温输入，用默认内核及三个显式 OpenBLAS 调度选项分别调用 F4。固定同一台机器、软件版本和输入，只覆盖 OPENBLAS_CORETYPE。四项设置是库的计算路径，不能解释为四款不同处理器的性能。见 [numerics.json](numerics.json)。
2. 四条诊断中 SkylakeX 路径复现了旧档 F4 的排程哈希。随后锁定这一设置，用相同驱动复算 1,850 条 F4，另对全部 150 条 40 ℃ 输入实测 F2 和 AS2，共 2,150 次。对于其他未直接调用的版本，根据同一输入 F4 已完整评价的子集按原规则重放决策，检查能耗与求解情况。重放没有独立时间，所有补充调用均不并入主批计时。robustness.csv 中 measured 列为各行实际调用量。hot40.csv 只列三种实测方法。补充试验使用五个进程，随主批次对应核心完成后陆续启动。

```bash
python -I -S -B numerics.py
D2=$(mktemp -d)
OUT="$D2/raw" bash crosscheck.sh
LOGDIR="$D2/alternate" TABLES="$D2/tables" python robust.py "$D2/raw"
```

复现实验需要保存新的日志和统计目录，不能将新时间混入历史归档。
