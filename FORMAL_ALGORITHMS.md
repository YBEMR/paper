# 正式算法登记

第三章登记更新于 2026-12-08。用户确认采用 X1 平台的 MixedPrefix 作为论文第三章正式算法，并将原正式版本 `ch3-direct-thermal-v1` 归档。机器可读登记见 [FORMAL_ALGORITHMS.json](FORMAL_ALGORITHMS.json)。

## 第三章正式算法

- 算法为 `MixedPrefix`，冻结提交为 `246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5`。分支 `codex/x1-ch3-freeze-20261207` 供定位，执行和引用固定完整提交号。 [冻结提交](https://github.com/YBEMR/paper/commit/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5)
- 正式入口为 `final_algorithm/algorithm.py`，命令行及 Python 接口 `solve(case)`、`records(cases)` 的默认配置均为 `MixedPrefix384`。正式配置保留五档容量切片，每条任务流最多检查 384 个候选时序。600 秒是搜索控制边界，完整进程还包含初始化和认证收尾。 [正式入口](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/final_algorithm/algorithm.py) · [冻结配置](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/final_algorithm/frozen_profile.json)
- 显式指定 `--map-rule MixedPrefix` 选择同结构的 1,536 次候选时序检查对照。论文继续采用各冻结结果表注明的基线和预算口径。 [统一数学说明](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/compact/MATH_zh.md) · [冻结报告](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/freeze/REPORT_zh.md)
- 论文结果及图表可通过冻结工况总表、公开入口核对表及文件摘要追溯。 [工况总表](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/freeze/conditions.csv) · [入口核对](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/freeze/entry_checks.csv) · [冻结清单](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/freeze/manifest.json)

### 版本核对

从保存登记的工作区运行检查脚本。正式配置和对照的实际工作区都应检出冻结提交。

```bash
python research/formal_algorithm_registry/check_ch3.py --checkout <X1工作区>
python research/formal_algorithm_registry/check_ch3.py --checkout <X1工作区> --entry reference
```

检查脚本核对工作区 HEAD、登记文件的 Git blob 及工作区文件内容，并输出配置标识和用途。静态通过只证明所检查文件与登记一致。复用已有结果时，按冻结清单核对对应证据。新获授权的实验仍须核对实际调用、输入、预算和回执。缺失或不一致时停止。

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
