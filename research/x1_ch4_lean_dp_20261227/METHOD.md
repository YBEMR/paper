# 实验方法与复现

## 版本和输入

[静态核验](identity.json)对应第三章正式版 MixedPrefix（Lean）。F4 读取固定提交 5834d548f6ab77ade305da44067fe69b0403908a 中第二批 follow.json 的 extra.Lean，调用 variants.enable、standalone.solve 和原求解器。独立驱动替代原批次的队列和输出。参数为 Quota、R、First、4、Init、映射多样性开启、独立选择关闭。使用 Exact 固定工作区准备的底层依赖。所有版本沿用 384 的组合层宽和最多 384 次完整组合时序检验、600 s 搜索限制、0.1 ms 基本时间单位和 80 ℃ 连续温度上限。

按第三章[清单](../x1_ch3_exact_five_20261226/manifest.json)将 layout 的 1,400 条与 thermal 的 600 条按 tag 取并集，扣除重叠的 150 条，得到两类任务 1,300 条、四类任务 550 条。所有调用使用原任务流、历史温度、设备初始频率和环境参数。同一任务配比或前缀可在不同工况中复用，不能把 1,850 条都视为独立的随机样本。分组表按各自原实验清单统计，不能跨轴加总。

[上轮实验](../x1_ch4_lean_screen_20261227)发现部分热边界排程依赖底层浮点运算路径。本轮统一固定 OPENBLAS_CORETYPE=SkylakeX，先核对上轮 alternate 日志的 SHA-256，再逐条比对 F4 的候选顺序、胜者、评价证书、状态和检查次数。对上轮直接运行过 AS2 的 150 条高温输入也做同样检查。各方法全部重新求解，未将上轮时间带入本轮。

## 两个基线和三种变动

- F4 最多考察四种设备映射，完整评价初始与调频后方案。AS2 沿用上轮的顺序枚举，先考察两个映射，已有通过完整评价的调频方案即停止。否则每次再试一个，直到找到可行方案、达到四个或候选耗尽。若所有调频方案均不可行，补查已考察的初始方案。时序检验始终执行。
- 其他组均从 AS2 出发。固定各设备上的请求次序，先处理 GPU，再处理 NPU。调频仍按入口温度估算代价，保留切频开销、设备间完成时刻冲突约束、原回溯和连续电热验收。仅改变动态规划枚举的完成时刻和频率集合。Control 使用通用实现 [reduced.py](reduced.py) 并保留全部状态，用于检查实现开销及数值等价性。
- Freq1、Freq2 对每个请求分别以该映射的初始频率档位为中心，仅枚举档位序号之差不超过 1 或 2 的可用频率。GPU 有 8 档，NPU 有 4 档。边界处截断，时间网格不变。频率邻域同时减少当前频率和前驱频率的枚举量。
- Time2、Time5 枚举全部频率。若初始完成时刻为 $t_i^0$，只保留窗口内满足 $t_i-t_i^0\equiv 0\pmod q$ 的时刻，$q$ 取 2 或 5。每个请求的网格相位独立，初始排程仍可表示。按实际开始时刻扣除切换耗时后，向下查找前驱网格内最后允许的时刻。执行时长、切频间隔和验收精度均未放宽。保留初始时刻不能保证保留原调频最优解或温度可行性。
- Window 为双向时间窗裁剪。设 $r_i$ 为就绪时刻，$d_i$ 为截止时刻，$H$ 为调度区间上限，$p_i$ 为该请求在本设备上所有频率中的最短执行时间。原完成窗口为 $[r_i+p_i,\min(d_i,H)-2]$，末尾的 2 个时间单位沿用原实现。正向递推 $L_i=\max(r_i,L_{i-1})+p_i$，反向递推 $U_i=\min(d_i-2,H-2,U_{i+1}-p_{i+1})$。首、末请求分别省去不存在的前驱、后继项。仅枚举闭区间 $[L_i,U_i]$。同设备串行执行且次序固定，实际执行时间至少为 $p_i$，因此任意可行完成时刻都满足这两个界。计算界时忽略非负切换开销及额外冲突只会放宽必要条件，转移时仍检查全部约束。两次扫描为线性开销。
- WinTime2 在裁剪后做 0.2 ms 抽样。另用 [window_only.py](window_only.py) 在校验 compact.py 的 SHA-256 后仅替换原内核中计算 first 和 widths 的代码，避免通用网格、邻域和状态计数的开销。WindowLite 与未改动的 AS2 再独立配对实测一次。其时间只与该补充批的 AS2 比较。

## 计时和核对

Linux x86-64、Xeon Platinum 8573C、Python 3.12.16。主批 9 个进程各绑定一个逻辑 CPU，两类任务占 6 个，四类占 3 个。补充批分别用 4 和 2 个，原批相应核心释放后陆续启动。各进程内串行，先每个版本预热一次，每条任务流的版本顺序按固定种子打乱。每次调用前清除场景菜单，四类任务使用原入口的批处理。每条输入每版本计时一次，CPU 时间含求解与验收、失败调用及不可行证明，剔除预热、配置切换、写盘及离线统计。阶段时间用经过时间，与进程 CPU 时间口径不同。小幅差异可能受计时波动影响。

- 求解率按所有输入计算。proof 为容量不可行证明，empty 为无候选，timing 为没有取得时序可行方案，temperature 为已评价的方案均未通过温度检查。搜索失败本身不能证明无解。
- CPU 时间降幅为 1 减两版平均 CPU 时间之比。状态数按每次实际调频调用中枚举的完成时刻与频率组合计数，在禁用时刻和前驱可达性判断前统计。降幅为 1 减保留状态总数与相同调用下原密集窗口状态总数之比，不能直接视作时间或内存降幅。
- 每对方法只在共同成功集上比较能耗，增幅为逐条计算能耗比减一后的算术平均。P95 取升序第 ceil(0.95 n) 项。common 为所有主批方法共同求解的输入。求解变化为相对指定基线的逐条失去和新增。
- [runner.py](runner.py) 使用原验证器检查时序、映射及连续温度，并验证各方法初始候选来自同一序列。[analyze.py](analyze.py) 根据排程哈希和证书复核前缀、停止条件、初始补查、胜者和温度上界，另要求 Window 与 Control 逐条匹配 AS2、WinTime2 匹配 Time2。补充批核对 AS2 跨批结果及 WindowLite 的逐条等价性。离线检查不重复进行热积分。
- 两批日志按 tag 排序，每包最多 150 行。每行是任务流标识和实测顺序下的各版本字典。cpu、wall、ct、dp 以秒计，分别是求解 CPU 时间、求解经过时间、完整评价和调频经过时间。pairs 为每个映射调频前后的排程哈希，cert 的五项为可行标记、能耗 J、峰温 ℃、温度上界 ℃ 和设备映射哈希。slots 记录设备序号、原密集候选数及保留数。日志不含逐请求时刻矩阵。

## 复现步骤

先按[上轮准备步骤](../x1_ch4_lean_screen_20261227/METHOD.md#复现)准备两个固定工作区和 Python 依赖，保留 LEAN_ROOT、EXACT_ROOT 和 X1_LIBS 的绝对路径。数值库使用 numpy 1.26.4、scipy 1.13.1、numba 0.61.2、llvmlite 0.44.0。从仓库根目录开始执行下列命令。重建已有统计只需标准库、LEAN_ROOT 下的输入清单和上轮完整 alternate 归档。

```bash
python research/formal_algorithm_registry/check_ch3.py --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean
cd research/x1_ch4_lean_dp_20261227
sha256sum -c SHA256SUMS
D=$(mktemp -d)
TABLES="$D/check" python -B analyze.py
TABLES="$D/check" python -B window_check.py
diff -r tables "$D/check"
```

完整重跑请使用独立输出目录。若逻辑 CPU 编号不含 0 至 8，需相应调整两个启动脚本的绑核编号。命令采用顺序启动两批，若要像本次一样重叠执行，可在主批启动后另开终端，沿用环境变量并为补充批设置 WAIT_PRIMARY 指向主批原始日志目录。绘图使用 Matplotlib 3.10.8 和 Noto Sans CJK，可通过 CJK_FONT 指定字体路径。

```bash
D=$(mktemp -d)
export TABLES="$D/tables" LOGDIR="$D/obs" WINDOW_LOG="$D/win" IMAGES="$D"
OUT="$D/raw" bash launch.sh
OUT="$D/light" bash window_only.sh
python -B analyze.py "$D/raw"
python -B window_check.py "$D/light"
python -B figures.py
```
