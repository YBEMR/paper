# 数据与复现

## 版本和运行环境

[预先锁定的方案](PLAN.md)和 [DESIGN.sha256](DESIGN.sha256) 覆盖五个版本及抽样与计时清单。[PREVIOUS.sha256](PREVIOUS.sha256) 核对 [2026-12-24 实验](../x1_ch3_paired_20261224/)的来源文件。以该目录在 5cfa728eab1854868729cde698686eb1e219dd16 的内容为准。四个文献对照复用这个版本的汇总表，其中 CAuWS 采用整轮串行复测列 CAserial。新增输入只比较本算法的变体。

登记版 MixedPrefixExact 的独立入口位于 918a0f0c99a3547c71da99d31889cee1aacfe87c，Core 依赖固定在 1e9231485906af8860b72158d0994e4cb42b14a8。本轮通过 GitHub 文件和 Git 对象恢复所需提交、目录树和文件，逐一核对对象身份及依赖清单。[静态校验](identity.json) 只确认上述文件。另用原命令行运行三个样例，核对菜单、请求日历、证书数及最终排程指纹，见 [controls.csv](tables/controls.csv)。

验证运行环境为 Linux x86-64，Python 3.12.16，NumPy 1.26.4，SciPy 1.13.1，Numba 0.61.2，llvmlite 0.44.0。每个求解进程只使用一种任务维度和电气参数。两类使用 E0，四类使用 central。没有修改登记版、旧表或论文。

## 复现方法

下列示例在本研究分支的独立干净工作树中，从仓库根目录运行。设已有完整 Git 历史及上述 Python 环境。重新生成结果会写入本研究目录。归档复核时可另用一份工作树。

```bash
set -eu
ROOT="$PWD"
R="$ROOT/research/x1_ch3_mechanism_check_20261225"
export PREV="$ROOT/research/x1_ch3_paired_20261224"
W="$(mktemp -d)"
export OUT="$W/results"
git worktree add --detach "$W/exact" 918a0f0c99a3547c71da99d31889cee1aacfe87c
export X="$W/exact/research/x1_ch3_simplified_candidate_20261217"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1
python -B "$X/pilot/prepare.py" "$ROOT"
python -m pip install --target "$X/.pythonlibs" -r "$X/pilot/requirements.txt"
python -B research/formal_algorithm_registry/check_ch3.py --checkout "$W/exact" >"$W/identity.json"
cmp "$W/identity.json" "$R/identity.json"
python -ISB "$X/localstudy/src/standalone.py" PLLI D1_35 PHHI
cd "$R"
python -ISB design.py "$PREV/cases.json"
sha256sum -c DESIGN.sha256
python -B controls.py
python -ISB unit.py >"$W/unit.json"
cmp "$W/unit.json" unit.json
for mode in batch time
do
    for k in 2 4
    do
        python -ISB run.py "$mode" "$k"
    done
done
python -ISB audit.py
python -B time_report.py
python -ISB probe.py
python -ISB probe_audit.py
python -ISB rescue.py
python -ISB rescue_audit.py
python -B summarize.py
python -B pack.py
```

若只用提交的排程包复核，在准备好 X 和 PREV 后让 OUT 指向一个没有 batch 和 time 子目录的新目录。在本研究目录先执行 `sha256sum -c SHA256SUMS`，再依次运行 audit.py、time_report.py、probe_audit.py、rescue_audit.py 和 summarize.py。无需重新求解。耗时和将其写入的文件每次实跑都会变化，不用压缩包哈希判断两次求解是否等价。

## 运行口径

- 驱动在独立工作进程中接入登记版 standalone、local、TablePolicy、compact 和正式认证。A 的改动只涉及局部配额，B 只涉及路径扩展，C 和 D 共享初始解。每个输入均校验 Base 与 B 菜单相同、A/C/D 菜单相同、C 与 D 的构造种子及顺序相同。D 用于修正提名的温度来自初始解认证已经生成的事件轨迹。预热时将修正系数置零，检查与原提名收益一致。
- 批量阶段复用相同模板，以及同一输入中逐字节相同的排程对应的账本、认证和精调。每一版本重新搜索和选择。两类单进程，四类旧样本和新样本分两个独立进程。重新运行可把四类合在同一进程。批量时长不参与速度比较。批量阶段驱动的 SHA-256 为 `3163d871af9ff29271b92665faa236544ff66f8757655e83144373faa24dc7c1`，可由 `patch -o /tmp/ch3_replay_driver.py run.py < batch_version.diff` 恢复。当前 run.py 仅为 time 模式增加进程 CPU 时钟。
- 独立计时串行执行，按输入轮换五个版本顺序，每种维度先运行预热例，清空菜单和跨版本排程复用，四类另清空物理矩阵缓存。记录单次核心求解的墙钟和进程 CPU 时间，含入口准备、下界、搜索及认证，排除外部进程启动、四类公共配置初始化、结果序列化、失败原因的事后分类和复核。每个输入只计时一次。P90 采用含端点线性插值。median_ratio 是逐条耗时比的中位数，total_ratio 是同一组总耗时之比。入口无解和找到方案走的路径不同，另给五者都成功的子集。共享计算环境中的差异仅作描述。
- [audit.py](audit.py) 使用原 pilot/review 另建请求日历、按区间重算功耗状态、用 SciPy 矩阵指数重新积分并核对连续温度上界。相同输入和完全相同的最终排程只积分一次，逐版本核对。它复用平台物理参数，不构成实机测量。时序和历史证明与原实验同口径。原始失败类型保留在五版表中，额外的放宽约束诊断另表列出。
- [raw](raw/) 下每个 xz 文件逐行解压为 JSON。各输入的 runs 含五个版本的状态、候选及其认证、获胜指纹、搜索轨迹和计数，plans 按指纹存放每个不同获选排程。每行排程给出频点、起始 tick、结束 tick。1 tick 等于 0.1 ms。单独的 probe.jsonl.xz 和 rescue.jsonl.xz 只属于事后诊断。
- [effort.csv](tables/effort.csv) 中 quota 为按输入内不同模板统计的容量筛选后配额扫描数量，local_trials 为局部相位尝试数，edges 是路径扩展量，cut 为提前排除的扩展量，full_checks 是进入完整时序筛查的次数，certs 是实际不同证书数。前缀判断和完整回放的成本不同，这些次数不能直接换算为加速比。local_trials 不包含轨迹优化。
