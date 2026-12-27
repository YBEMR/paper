# 正式算法登记

更新于 2026-12-27。第三章正式算法为 **MixedPrefix**，实现版本 **Lean**，登记 ID 为 `MixedPrefixLean`。见[机器可读登记](FORMAL_ALGORITHMS.json)及 [D286 选择记录](RESEARCH_BRIEF.md)。第四章正式算法和历史对照保持原登记。

**当前写作进度**　[第三章算法](thesis/chapters/03-mixedprefix.tex)、[五组仿真实验及本章小结](thesis/chapters/03-06-experiments.tex)已按 Lean 更新。论文沿用 MixedPrefix 名称，Lean 仅用于标识实现和匹配实验数据。[第 3.4 节修改清单](research/formal_algorithm_registry/lean_section_34.md)保留为改稿记录。旧档案中“待选版”等文字记录当时状态。

## 第三章正式算法

固定[算法与实验提交](https://github.com/YBEMR/paper/commit/5834d548f6ab77ade305da44067fe69b0403908a)为 `5834d548f6ab77ade305da44067fe69b0403908a`。在 D285 的[第二批定义](research/x1_ch3_exact_plus_slim_20261226/follow.py)中选 `Lean`。其[固定配置](research/x1_ch3_exact_plus_slim_20261226/follow.json)为 `["Quota","R","First",4,"Init",true,false]`，字段依次为菜单、局部评分、初解选择、映射数、调频代价、映射多样性和独立选择。仅切换最后一个字段无法完整构造独立对照，须使用该批已登记的对照配置。

| 环节 | 生效规则 |
|---|---|
| 场景内构造 | 每个频率组合在模板时长 1 s 的负载限制内，各取参考增量能耗最低和最大设备负载最小的配额，合并重复。每个配额考察四种相位组合。按局部参考系统能耗保留至多 3 个不同序列。整个场景无常规配置时才用最高频双设备可用时刻补充，至多保留两个状态并重检局部时序。 |
| 跨场景搜索 | 累加局部参考系统能耗，逐层优先保留不同映射。层宽和最终组合检查上限各 384。每种映射只收首个通过完整时序检验的初解，至多 4 种。 |
| 调频与择优 | 固定设备映射和设备内顺序，按整个任务流的入口温度估计代价，先 GPU 后 NPU。初解超温仍可调频。前后方案均做连续电热检验，最多 8 份不同方案，取合规方案中整机总能耗最低者。搜索控制上限为 600 s。 |

**实现定位**　[第二批入口](research/x1_ch3_exact_plus_slim_20261226/next_worker.py)注入 `follow` 后执行 [worker.py](research/x1_ch3_exact_plus_slim_20261226/worker.py)，按实际配置调用 [variants.py](research/x1_ch3_exact_plus_slim_20261226/variants.py) 的 `enable`、`Select.map_candidates` 和 `retime`。这是多配置批处理入口，`Lean` 是记录中的 `arm`，没有单独的 `--arm Lean` 求解开关。单独调用原 `standalone.py` 得到 Exact。第一批 `worker.py`、仅在调频后验收的 `Bare` 以及只保留两条映射的 `Lean2` 均不得替代该入口和配置。

底层依赖保留原版本。Exact 的枚举内核仍按五档暂存，Lean 合并后只使用模板上限下的两个极值。Exact 的 128 个候选、20 个初解和查表提名规则在 Lean 中不生效。继承的 `G-table` 字段及 `identity.json` 只反映底层接口，不能单独证明执行了 Lean。

### 版本核对与归档复核

使用独立工作区。以下命令在持有当前登记的仓库根目录执行。取两个尚未使用的路径，准备提交及依赖。

```bash
export LEAN_ROOT="$PWD/../paper-lean-5834d54"
export EXACT_ROOT="$PWD/../paper-exact-918a0f0"
git worktree add --detach "$LEAN_ROOT" 5834d548f6ab77ade305da44067fe69b0403908a
git worktree add --detach "$EXACT_ROOT" 918a0f0c99a3547c71da99d31889cee1aacfe87c
python "$EXACT_ROOT/research/x1_ch3_simplified_candidate_20261217/pilot/prepare.py" "$EXACT_ROOT"
python research/formal_algorithm_registry/check_ch3.py --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean
```

准备脚本从 Core 提交 `1e9231485906af8860b72158d0994e4cb42b14a8` 导出依赖。默认静态检查核对 Lean 工作区的源文件、输入与配置清单，另核对 Exact 的 26 个文件和已准备的 34 个 Core 依赖。`--exact-checkout` 也可由环境变量 `EXACT_ROOT` 提供。静态检查不执行求解。实际运行前后仍需核对入口、输入、预算、调用记录和电热验收。

复核原始归档时，按[复现说明](research/x1_ch3_exact_plus_slim_20261226/METHOD.md)配置 Python 3.12、`X1_LIBS` 及相关环境。切换到固定的 `$LEAN_ROOT/research/x1_ch3_exact_plus_slim_20261226/` 运行 `REG_ROOT="$LEAN_ROOT" bash verify.sh`。该脚本要求归档时的 Exact 身份回执，必须使用当时的登记与检查脚本。先完成上面的现行 Lean 检查，再复核原档。不要用当前登记覆盖冻结目录，也不要为核对版本启动整批求解。

### 第三章实验引用

[五组输入清单](research/x1_ch3_exact_five_20261226/manifest.json)中使用 `layout` 和 `thermal` 对应的输入，去重后 1,850 条。另抽复查工况不并入文献比较。文献对照为 Zhou、Li、CAuWS、Yao-GE 的 X1 适配实现。

| 用途 | 数据与取数范围 |
|---|---|
| 前三组 | [五方表](research/x1_ch3_exact_plus_slim_20261226/tables/five_way.csv)筛选 `version=Lean`，保留五个 `arm`。分组用 `rate`、`deadline`、`scenes`。主表用 `panel=main`，本文解出 1,321/1,400，五方共同成功 1,107 条。 |
| 第四组 | [联合调度表](research/x1_ch3_exact_plus_slim_20261226/tables/joint.csv)用 `Lean` 对 `I_Lean`，复用第三组输入，成功数为 350 与 201。 |
| 第五组 | [温度修正表](research/x1_ch3_exact_plus_slim_20261226/tables/heat.csv)用 `Lean` 对 `R_Lean`，成功数为 493 与 492。五方表用 `panel=thermal`。40 ℃ 无五方共同解，五方能耗留空。 |
| 五组去重汇总 | 五方表用 `panel=unique1850`，本文解出 1,687/1,850，五方共同成功 1,262 条。 |
| 核验与绘图 | [第二批调用](research/x1_ch3_exact_plus_slim_20261226/tables/calls2.csv.xz)按 `arm` 和 `tag` 核对。用[主实验逐条表](research/x1_ch3_exact_plus_slim_20261226/tables/paired.csv)及[温度逐条表](research/x1_ch3_exact_plus_slim_20261226/tables/temperature_paired.csv)重算各档五方交集。选版表和旧图沿用多版本交集，不能直接移植到论文。 |

求解率与 CPU 时间包括失败调用。能耗按相同输入上的共同成功集统计。两两配对节能率与五方交集分别注明分母。详见[实验口径](research/x1_ch3_exact_plus_slim_20261226/METHOD.md)和[校验清单](research/x1_ch3_exact_plus_slim_20261226/SHA256SUMS)。

## 第三章历史版本

### 2026-12-17 精简版 Exact

`MixedPrefixExact` 于 2026-12-27 由 `MixedPrefixLean` 替代。保留[原登记](https://github.com/YBEMR/paper/blob/5834d548f6ab77ade305da44067fe69b0403908a/FORMAL_ALGORITHMS.md)、[原实现](https://github.com/YBEMR/paper/tree/918a0f0c99a3547c71da99d31889cee1aacfe87c/research/x1_ch3_simplified_candidate_20261217/localstudy)和[旧正文补测](https://github.com/YBEMR/paper/tree/4fec731fb28861ee8b3d5000379eb3046159be40/research/x1_ch3_exact_supplement_20261217)。作为历史版本单独检查时，使用已准备好的 Exact 工作区。

```bash
python research/formal_algorithm_registry/check_ch3.py --checkout "$EXACT_ROOT" --algorithm MixedPrefixExact --arm Exact
```

### 2026-12-08 冻结版（仅历史复现或明确对照）

- 原登记算法为 `MixedPrefix`，冻结提交为 `246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5`。分支 `codex/x1-ch3-freeze-20261207` 供定位，执行和引用固定完整提交号。 [冻结提交](https://github.com/YBEMR/paper/commit/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5)
- 当时的正式入口为 `final_algorithm/algorithm.py`，命令行及 Python 接口 `solve(case)`、`records(cases)` 的默认配置均为 `MixedPrefix384`。正式配置保留五档容量切片，每条任务流最多检查 384 个候选时序。600 秒是搜索控制边界，完整进程还包含初始化和认证收尾。 [正式入口](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/final_algorithm/algorithm.py) · [冻结配置](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/final_algorithm/frozen_profile.json)
- 显式指定 `--map-rule MixedPrefix` 选择同结构的 1,536 次候选时序检查对照。历史结果继续采用各冻结结果表注明的基线和预算口径。 [统一数学说明](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/compact/MATH_zh.md) · [冻结报告](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/freeze/REPORT_zh.md)
- 该历史版本的结果及图表可通过冻结工况总表、公开入口核对表及文件摘要追溯。 [工况总表](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/freeze/conditions.csv) · [入口核对](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/freeze/entry_checks.csv) · [冻结清单](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/freeze/manifest.json)

旧版本必须显式指定，不得作为当前第三章正式结果引用：

```bash
python research/formal_algorithm_registry/check_ch3.py --checkout <旧X1工作区> --algorithm MixedPrefix --entry native
python research/formal_algorithm_registry/check_ch3.py --checkout <旧X1工作区> --algorithm MixedPrefix --entry reference
```

### 2026-12-14 Core 研究版

[Core 研究归档](https://github.com/YBEMR/paper/tree/1e9231485906af8860b72158d0994e4cb42b14a8/research/x1_ch3_core_candidate_20261214)是 Exact 的上游依赖和历史对照，不是当前默认算法。保留其原实现、输入及实验结果。

### 原正式版本归档

`ch3-direct-thermal-v1` 于 2026-12-08 由 MixedPrefix 取代。原生入口仍可在 `a38630d8b9e2a025e13992203e64b760b8e33870` 以双臂试验的 `B` 复现。历史能耗比较的 `Proposed` 入口仍绑定其原执行提交 `4d8b7a268d002179cd29d436dfb8935a2af1040b`。旧版 60 秒比较预算、运行时绑定、预检与证据归档在同一记录，其用法限于有明确标注的历史复现及相关对照。第四章旧统一比较中的 `Ch3-20` 和 `Ch3-60` 继续指其原登记方法。 [替换前的完整登记](https://github.com/YBEMR/paper/blob/4351d169fe9f2ceb2dbd2e7467b262b1c3a7e7da/FORMAL_ALGORITHMS.md)

```bash
python research/formal_algorithm_registry/check_ch3.py --checkout <旧原生工作区> --algorithm ch3-direct-thermal-v1 --entry native --arm B
python research/formal_algorithm_registry/check_ch3.py --checkout <旧比较工作区> --algorithm ch3-direct-thermal-v1 --entry formal --arm Proposed
```

## 第四章正式算法

正式标识为 `ch4-early-direct-v1`。机制固定在 `a4281f66568b7d887b3916faa6c165c74d3e9407`，独立输入接口固定在 `911f4afc63fa12e74db58b4d8faf4cac75bece8f`。统一运行器固定在 `423c9417f3085be7e7f9f78280f3bc52690efaa2`。

第四章沿用低成本配额生成、窗口调度和连续安全认证。首份安全排程在 14 秒内交付时暂停搜索，执行最多 3 秒的直接热感知调频，再恢复同一个搜索状态。正常搜索分界为 17 秒，末段继续直接热感知全局频率优化。提前阶段和末段合用最多 4 个映射名额。

统一入口将 `Ch4` 分发到 `C`，随后启用提前直接调频并使用低成本配额分支。两个第三章参照的统一分发为 `Ch3-20 → A` 和 `Ch3-60 → R`，分别使用 17+3 和 55+5 秒预算。执行前运行 `python research/formal_algorithm_registry/check_ch4.py --checkout <实验工作区>`，并在实际运行时校验分发、提前调频、搜索恢复、映射名额与物理证书。
