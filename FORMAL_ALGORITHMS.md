# 正式算法登记

第三章登记更新于 2026-12-21。**当前论文第三章采用 2026-12-17 的 MixedPrefix 精简版 Exact**，机器可读标识为 `MixedPrefixExact`；以本登记为唯一现行版本入口。12 月 8 日冻结版不再是第三章的默认版本。第四章登记及既有对照不变。机器可读登记见 [FORMAL_ALGORITHMS.json](FORMAL_ALGORITHMS.json)。

## 第三章正式算法（当前论文）

- 固定算法提交：`918a0f0c99a3547c71da99d31889cee1aacfe87c`（[精简研究归档](https://github.com/YBEMR/paper/tree/918a0f0c99a3547c71da99d31889cee1aacfe87c/research/x1_ch3_simplified_candidate_20261217)）。Exact 是实验配置名，不表示全局最优求解器；论文算法名称仍为 MixedPrefix。
- 采用统一配额区间与一次枚举、等价交织、加和评分、查表提名及精简动态规划。保留五档负载上限、每频率组合最多三个局部配置、至多 384 次候选时序检查、至多 20 个初始方案及 4 个调频映射。600 秒为搜索控制上限，并非完整进程耗时保证。
- [现行独立求解入口 standalone.py](https://github.com/YBEMR/paper/blob/918a0f0c99a3547c71da99d31889cee1aacfe87c/research/x1_ch3_simplified_candidate_20261217/localstudy/src/standalone.py) 按工况标签运行。它**不是**旧版 `final_algorithm/algorithm.py` 的 `solve(case)` / `records(cases)` 接口；不传入旧版 `--map-rule` 参数。上游 Core 依赖固定于 `1e9231485906af8860b72158d0994e4cb42b14a8`，由 `pilot/prepare.py` 按清单导出并校验。该上游版本本身不是现行 Exact 求解入口。
- [原始实验报告与复现说明](https://github.com/YBEMR/paper/tree/918a0f0c99a3547c71da99d31889cee1aacfe87c/research/x1_ch3_simplified_candidate_20261217/localstudy)；[Exact 补测及正文数据](https://github.com/YBEMR/paper/tree/4fec731fb28861ee8b3d5000379eb3046159be40/research/x1_ch3_exact_supplement_20261217)，固定补测提交为 `4fec731fb28861ee8b3d5000379eb3046159be40`。正文 127 条记录对应 115 组不同输入（121 条可行记录）；36 条补充记录单列，另有九次冷启动计时。参见 [正文工况表](https://github.com/YBEMR/paper/blob/4fec731fb28861ee8b3d5000379eb3046159be40/research/x1_ch3_exact_supplement_20261217/exact_add/tables/paper127.csv) 和 [冷启动明细](https://github.com/YBEMR/paper/blob/4fec731fb28861ee8b3d5000379eb3046159be40/research/x1_ch3_exact_supplement_20261217/exact_add/tables/cold9.csv)。旧 Core 或 12 月 8 日结果不得冒充 Exact。历史归档中的“暂未替换正式入口”等文字描述当时状态，不是当前指向。
- 正文以 [main 分支论文工程](thesis/README.md) 为准，不以研究目录中的早期改写稿替代；本次登记对应已恢复的 74 页写作基线（`32d5f185a02daafc115757e9ff2c3b4f2c2dc94a`），不改变其正文或公式。

### 版本核对

保存当前登记的工作区与 Exact 运行工作区应分开。后者检出上述固定算法提交。按[复现说明](https://github.com/YBEMR/paper/blob/918a0f0c99a3547c71da99d31889cee1aacfe87c/research/x1_ch3_simplified_candidate_20261217/localstudy/复现说明.md)在副本中准备上游依赖及 Python 环境，然后从登记工作区执行：

```bash
python research/formal_algorithm_registry/check_ch3.py --checkout <Exact运行工作区>
```

检查脚本默认选择 Exact，核对工作区 HEAD、登记 Git blob、工作区文件内容、已准备的上游依赖 SHA-256 和主要配置。只有明确标注为历史复现或历史对照时才能指定旧算法。静态核对通过不代表运行身份或实验结果已独立认证；实际调用、输入、预算、证据等仍须另行核对，缺失或不一致时停止。本次登记不新增实验调用授权。

## 第三章历史版本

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
