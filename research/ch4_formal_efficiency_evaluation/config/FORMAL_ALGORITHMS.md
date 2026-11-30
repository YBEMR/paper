# 第三章正式算法登记

更新：2026-11-29。此文件与 [FORMAL_ALGORITHMS.json](FORMAL_ALGORITHMS.json) 是第三章当前正式版本的权威登记，优先于历史报告中的默认方案。用户已经决定采用直接热感知全局调频；原普通调频再热修正的两阶段版本保留为历史复现及明确标注的消融对象。

## 正式版本与入口

- 正式标识：`ch3-direct-thermal-v1`。
- 冻结算法提交：[a38630d8b9e2a025e13992203e64b760b8e33870](https://github.com/YBEMR/paper/commit/a38630d8b9e2a025e13992203e64b760b8e33870)，分支 `research/ch3-direct-thermal-final` 仅供定位，执行时固定完整提交号。
- 保留单中心解析配额、窗口搜索、候选时序重组及保留、直接热感知全局调频、期限预留重试和连续电热认证。
- 原生双臂入口：[cold_cell.py](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_direct_thermal_final/cold_cell.py) 的 `main(code, arm, budget, dest)`，**B 才是直接版，A 是历史两阶段版**。必须在冻结依赖环境中使用，不能只复制一个文件。60 秒为当前正式比较预算；其他预算须由独立协议确定。
- 统一入口：[统一效率比较版本](https://github.com/YBEMR/paper/commit/423c9417f3085be7e7f9f78280f3bc52690efaa2) 的 `Ch3-60` 通过 `R` 进入 `transfer.main(case,"A",60,dest)`。这里 A 表示单中心配额，不是原生双臂实验的 A。transfer 明确绑定 `f.refine=cold.refine_safe` 和 `paired.online.refine_hot=cold.direct`，因此使用直接热感知调频，不能仅凭字母代号判断。
- 当前正式能耗对比：[预检快照 4d8b7a268d002179cd29d436dfb8935a2af1040b](https://github.com/YBEMR/paper/commit/4d8b7a268d002179cd29d436dfb8935a2af1040b)，入口为 `research/ch3_formal_energy_evaluation/run_formal.py` 的 `Proposed`。该快照已保存七方法中性预检通过的记录，尚不能据此断言252个正式单元全部完成。

## 版本准入与实验追溯

所有 Chat、Work 和其他执行器开展第三章基线比较、消融、敏感性、绘图及论文结果引用前，均须读取本登记和 JSON。main 维护权威登记，冻结实现及完整证据仍在原不可变提交。不得从 main 的旧实现或旧报告猜测当前算法，不盲目合并大型实验分支。

1. 先从 main 读取登记，固定算法提交、实际执行提交及输入；在独立工作区检出对应冻结源码，禁止浮动分支名替代提交号。
2. 在运行前核对 JSON 中登记的 Git blob 与实际源码。静态版本检查可用（从保存登记的 main 工作区运行，`/path/to/worktree` 指实际实验工作区）：

   ```bash
   python research/formal_algorithm_registry/check_ch3.py --checkout /path/to/worktree --entry native --arm B
   python research/formal_algorithm_registry/check_ch3.py --checkout /path/to/worktree --entry formal --arm Proposed
   ```

   第二条仅适用于已登记的正式比较入口；新实验可以复用冻结核心，但新包装器必须另做真实调用审计，不能假定旧预检自动适用。静态检查不运行求解器，也不证明运行时绑定。
3. 复用既有 [来源预检](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch3_formal_energy_evaluation/preflight_sources.py)、[运行环境布局核查](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch3_formal_energy_evaluation/runtime_layout.py)、[运行时审计](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch3_formal_energy_evaluation/audit_runtime.py)；它们依赖本批冻结环境。新环境须完成等价核验，检查实际解析到的源码、依赖、模型及输入哈希。
4. 确认单中心扩展与 SAFE/HOT 调频入口确实分别为 `simplified.expand`（或等价的已审计测量包装器）、`cold.refine_safe` / `cold.direct`，并取得中性预检中直接调频阶段的按时 SAFE 证书。版本、入口、绑定或预检不一致时停止，不自动回退到两阶段。
5. 每批保存正式算法 ID、冻结算法提交、执行提交、实际入口参数、源码及输入身份、绑定审计、中性预检和逐单元实际回执。已运行或正在运行的批次先核查证据，不自动重跑。单元截止前只完成搜索而未进入调频是合法观察，不等于用错版本；须保留阶段记录。
6. 图表追溯真实批次；历史版、消融版、正式版分开标注。仅有任务书或预检不能称为正式实验完成。
7. 只有用户确认变更正式算法时才修改本登记，保留旧选择、理由及替代关系。此登记不是新算法开发或实验追加授权。

## 核查证据

- [历史结构确认报告](https://github.com/YBEMR/paper/blob/a38630d8b9e2a025e13992203e64b760b8e33870/research/ch3_direct_thermal_final/REPORT_zh.md)：保留报告当时关于两阶段默认的建议；当前用户决定以本登记为准。
- [统一调度实现](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch4_quota_transfer/transfer.py) 与 [独立调度分派](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch4_independent_final/run.py) 证明统一入口的代号语义。
- [本次正式实验实施口径](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch3_formal_energy_evaluation/config/实施口径.md)、[源码身份审计](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch3_formal_energy_evaluation/config/source_audit.json)、[运行时审计](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch3_formal_energy_evaluation/config/runtime_audit.json)、[七方法中性预检](https://github.com/YBEMR/paper/blob/4d8b7a268d002179cd29d436dfb8935a2af1040b/research/ch3_formal_energy_evaluation/config/admission_pass.json) 为当前批次的核查依据。

本次仅增加正式版本登记、静态源码门和协作规则，不修改已定型算法、物理模型、历史证据或正在运行的实验分支。静态版本门需要后续执行器实际调用，不声称 GitHub CI 已强制覆盖全部入口。

## 第四章正式算法

正式标识为 `ch4-early-direct-v1`。机制固定在 `a4281f66568b7d887b3916faa6c165c74d3e9407`，独立输入接口固定在 `911f4afc63fa12e74db58b4d8faf4cac75bece8f`。统一运行器固定在 `423c9417f3085be7e7f9f78280f3bc52690efaa2`。

第四章沿用低成本配额生成、窗口调度和连续安全认证。首份安全排程在 14 秒内交付时暂停搜索，执行最多 3 秒的直接热感知调频，再恢复同一个搜索状态。正常搜索分界为 17 秒，末段继续直接热感知全局频率优化。提前阶段和末段合用最多 4 个映射名额。

统一入口将 `Ch4` 分发到 `C`，随后启用提前直接调频并使用低成本配额分支。两个第三章参照的统一分发为 `Ch3-20 → A` 和 `Ch3-60 → R`，分别使用 17+3 和 55+5 秒预算。执行前运行 `python research/formal_algorithm_registry/check_ch4.py --checkout <实验工作区>`，并在实际运行时校验分发、提前调频、搜索恢复、映射名额与物理证书。
