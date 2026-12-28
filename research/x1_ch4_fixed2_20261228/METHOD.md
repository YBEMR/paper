# 固定两个映射的删减试验

## 研究边界

试验目录为 `research/x1_ch4_fixed2_20261228`。D287 的两个正式版本均不变。此处 C 仅表示本次候选，与旧第四章历史分发代号无关。本批只比较三种算法，不沿用旧运行时间或从两份结果拼接出方案 C。

| 记录 | 方案 | 初始方案和调频方案的完整评价 |
|---|---|---|
| F4 | 第三章 QLDP，D285 第二批 Lean | 考察至多四个不同设备映射，调频前后均评价，频率取全部可用档位 |
| Freq2 | 第四章 F-QLDP | 根据初始频率保留上下两档。先看至多两个映射，若均未通过，则继续到首次成功、候选耗尽或四个。调频均失败时评价所存初解 |
| C | 固定最多两个不同映射 | 保留 Freq2 的调频范围，仅对调频方案进行完整评价，无后续搜索或初解补查 |

三者沿用相同的分类配额、局部时序检验、跨场景组合顺序、完整时序重建及连续温度判定，层宽和完整组合检查上限各 384，时间网格 0.1 ms，温度上限 80 ℃。600 s 是内部搜索保护时限。映射名额只计通过完整时序检验且不同的映射。若只有一个可用，则只考察一个。提前遇到超时、身份不符、输入未覆盖或同一方法顺序变化后决策不一致均触发核查，不允许跳过样本。

[求解驱动](run.py)加载固定提交 9ee5957 的 `runner.py` 原始环境绑定和 `stream_function`、`extension`，校验求解驱动和 `reduced.py` 的 SHA-256。QLDP 直接走 `vr.run`，F-QLDP 走原 `extended`。C 用 `fixed_two` 替换同一求解器内的映射遍历循环。每一组、每一种方法都实际执行自己的候选生成、映射检查、调频和验收。完整电热评价仅对本次独立调用中的相同排程去重。

## 输入与对照

1. **原始 1,850 组**取自 [第三章输入](../x1_ch3_exact_five_20261226/manifest.json)。仅取 `layout` 和 `thermal` 的标签并集，未引入额外调试工况。
2. **独立 1,850 组**使用 [第四章留出输入](../x1_ch4_lean_holdout_20261227/manifest.json)。两批分别有两类任务 1,300 组、四类任务 550 组。该留出批已用于上一轮验证和提出删减设想，属于复测数据。
3. **高温高负载 750 组**使用原平台允许环境温度变化的两类任务、两个场景、P0-S-E0。场景各 1 s，相对截止时间 35 ms，收尾 40 ms，入口保留历史负载及初始频率。围绕 40 ℃ 选取 39、39.5、40、40.5、41 ℃，既有 144 和 160 请求/s 之间增加 152 请求/s。对 50 个新基础任务流逐一施加全部 15 种条件。固定随机种子 2026122806，按 128 请求/s 的基准独立等概率抽取两场景第一类数量（39～89 的整数），余量为第二类。投影至新速率时取最近整数且两类均占 30%～70%，等距时向第一类进一。剔除相邻配比相同、本批重复及与两个来源清单任一有序相邻场景对重复的抽取，预先拒绝 3 次。未使用求解结果抽样。[输入生成程序](design.py)及[新增输入](hot.json)可复核。

不计标签的规范 JSON 输入摘要在 4,450 组之间两两不同。多个档位共享基础配比及场景前缀。三个批次独立列示，合并表用于计数，不能把高温组权重当作实际部署频率，不能把 4,450 组视为独立同分布样本。

## 计时及验证

- 本机为 Linux x86-64、AMD EPYC 9V74、Python 3.12.16。固定 OpenBLAS 的 SkylakeX 数值内核，沿用两批历史对照的浮点路径。9 个工作进程各固定一个逻辑核，2 类和 4 类任务分别用 6 和 3 个工作进程。每组在同一个进程中按种子打乱三种方法的先后次序，各版本预热，调用前清空局部配置缓存。四类任务沿用原入口的批处理方式。
- 计时与已登记的独立验证一致。取 `time.process_time` 覆盖每次求解和验收，包括失败返回与容量证明。不计版本切换、预热、记录落盘和之后的独立审查。表中 CPU 时间取全部输入的算术平均。阶段耗时为经过时间，不能与 CPU 时间直接相加。重复计时中先对每条输入每个方法取三次中位数，再对该集合求平均，另列主批和各轮结果。
- 主批按输入各执行一次。为检查小幅计时差，在主批进行中确定补充复测规则。每批每类任务按基础编号 1、11、21、31、41 取全部档位，共 445 组。另纳入所有具备时序可行映射但前至多两个调频方案均失败的输入。取并集，固定原 CPU 核，追加两轮，循环轮换执行顺序，第一轮倒序处理任务流。复测逐条核对所有非计时字段，仅用作敏感性分析。`every_tenth` 和 `branches` 有交集。
- 平均系统能耗限三方共同成功集。相对能耗增幅另在对应两方共同成功集上先按输入计算能耗比减一，再等权平均。CPU 时间降幅按 1 减平均时间之比计算。配对重抽样使用种子 2026122811，按批次和任务类别数分层，每层对 50 个基础编号有放回抽取 50 个，每个编号保留所有档位及方法。重复 5,000 次取第 125 和 4,875 项。所给区间反映当前配比构成对估计的影响，不覆盖跨平台和系统计时波动。
- [归档核验](analyze.py)逐项检查任务标识、局部菜单、映射前缀、调频排程、触发条件、最终选择与能耗。C 的调频排程必须与 F-QLDP 的前至多两条逐项相同。C 成功时，两者的最终方案哈希也必须相同。每个输入另归档所有不同的获选排程。[电热复核](verify_winners.py)调用固定 Exact 提交的 `pilot/review.py`，重新构造日历、执行事件、连续温度上界和能耗，容差 10⁻⁶。不重用调度器的状态转移或验收过程。除容量证明外，失败只表示当前方法没有找到合规方案。
- [规则回放](tables/policies.csv)中标为 `log replay` 的三种中间方案只作机制归因，未实测用时。初解是否可行由同一映射和排程哈希对应的 QLDP 初解证书判断。可推断的只是已有记录覆盖的分支。没有外推从未执行过的后续调频。
- [漏解复核](loss_detail.py)以单独进程再次调用 F-QLDP，记录两条漏解的六个调频排程。它仅保留调频函数返回值的副本，检查每个排程的哈希及电热证书与主批相同。此项另外执行的两次诊断不纳入计时。表中场景按任务释放时刻划分，设备按频率模式 0～7 和 8～11 区分。`changed_device_vs_3` 是与同一工况第三个映射相比更换了执行设备的任务数，`gpu_by_class` 按两类任务分别计数，`gpu_top` 和 `dla_top` 为最高频率执行的任务数。跨越场景边界的任务按原始释放场景统计。

## 复现

只核对原始归档及常规统计时，在当前目录执行以下命令。`prior.py` 需要同一仓库的两份既有观察记录。绘图需要 Matplotlib、NumPy、fontTools、Liberation Serif 及 Noto Serif CJK。可用 `CJK_FONT` 指定同版字体集合文件。

```bash
sha256sum -c SHA256SUMS
tmp=$(mktemp -d)
xz -dc manifest.json.xz > "$tmp/manifest.json"
(cd "$tmp" && sha256sum -c "$OLDPWD/design.sha256")
TABLES="$tmp/tables" IMAGES="$tmp" bash summarize.sh
for f in "$tmp"/tables/*.csv; do cmp "$f" "tables/$(basename "$f")" || exit 1; done
# verification.csv 和 loss_detail.csv 分别需要下方的电热复核和漏解复核。
```

从头执行需要完整 Git 历史及 0～8 号可用逻辑核。在包含本实验的仓库根目录，准备全新的临时目录。以下操作将输出写入独立目录。复现时使用当前研究提交对应的算法登记，固定核验脚本可从 `e67d5f3a7f46e4ca89ee0a65133820408f58142e` 取得。

```bash
set -euo pipefail
D="$PWD/research/x1_ch4_fixed2_20261228"
W=$(mktemp -d)
export LEAN_ROOT="$W/lean" EXACT_ROOT="$W/exact" FAST_ROOT="$W/fast" X1_LIBS="$W/libs"
git worktree add --detach "$LEAN_ROOT" 5834d548f6ab77ade305da44067fe69b0403908a
git worktree add --detach "$EXACT_ROOT" 918a0f0c99a3547c71da99d31889cee1aacfe87c
git worktree add --detach "$FAST_ROOT" 9ee5957c022bcd8d448555881eef76129cd73935
python -I -S -B "$EXACT_ROOT/research/x1_ch3_simplified_candidate_20261217/pilot/prepare.py" "$EXACT_ROOT"
python -I -S -B research/formal_algorithm_registry/check_ch3.py --algorithm QLDP --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean > "$W/id3"
python -I -S -B research/formal_algorithm_registry/check_ch4.py --algorithm F-QLDP --checkout "$FAST_ROOT" --arm Freq2 > "$W/id4"
cmp "$W/id3" "$D/identity3.json"
cmp "$W/id4" "$D/identity4.json"
python -m pip install --no-deps --only-binary :all: --target "$X1_LIBS" numpy==1.26.4 scipy==1.13.1 numba==0.61.2 llvmlite==0.44.0
export OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export OUT="$W/raw" PRIMARY="$W/raw" REPEATS="$W/extra" TABLES="$W/tables" ARCHIVE="$W/observations" IMAGES="$W"
unset REPEAT SUBSET
MANIFEST_OUT="$W/manifest.json" python -I -S -B "$D/design.py"
KEEP_PLANS=1 bash "$D/launch.sh"
export SUBSET="$W/rotation.txt"
bash "$D/repeat.sh"
python -I -S -B "$D/records.py" pack "$PRIMARY" "$REPEATS/r1" "$REPEATS/r2"
bash "$D/summarize.sh"
REVIEW_CPUS=7 python -I -S -B "$D/verify_winners.py"
python -I -S -B "$D/loss_detail.py"
```

修改 CPU 绑定或数值库后，需单独核查运行时间、排程及温度边界变化。`observations/*.jsonl.xz` 每行是标签和本次三版记录。`arms` 的键顺序就是执行顺序，`pairs` 是初始与调频后排程哈希对。`cert` 依次记录可行标志、系统能耗 J、峰值温度 ℃、温度上界 ℃ 和设备映射哈希。`plans` 对每个不同的成功排程保存三行整数，依次为频率索引、开始时刻、完成时刻。`repeat` 保存两轮复测顺序与独立时间，非计时字段打包前已逐项比对。`cpu`、`wall`、`dp`、`ct` 均以秒为单位。`branch_paths.csv` 的 `initial` 和 `full` 来自 QLDP，`local` 来自 F-QLDP，空白表示没有运行该候选。
