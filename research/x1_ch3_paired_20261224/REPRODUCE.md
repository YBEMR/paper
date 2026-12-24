# 数据和复现实验

## 可追溯的实现

本次在独立目录复原算法与旧数据，在独立分支登记设计。版本按 48c8dbe 的正式清单核对，静态检查结果见 [identity.json](identity.json)。本次没有变更算法登记。固定版本如下。

| 组件 | 来源与范围 |
|---|---|
| MixedPrefix 精简版 Exact | [918a0f0](https://github.com/YBEMR/paper/tree/918a0f0c99a3547c71da99d31889cee1aacfe87c/research/x1_ch3_simplified_candidate_20261217) 的 `localstudy/src/standalone.py`，登记源文件 26 项 |
| Core 物理模型、调度与复核依赖 | [1e92314](https://github.com/YBEMR/paper/tree/1e9231485906af8860b72158d0994e4cb42b14a8/research/x1_ch3_core_candidate_20261214)，按 `pilot/upstream.sha256` 准备 34 项 |
| 独立适配与参数 | [552d6c7](https://github.com/YBEMR/paper/tree/552d6c7010bcc61d7cb65f245b76e1e6aacaa23e/research/x1_ch3_baseline_independence_20261210) 的 `independent.py`、`protocol.json` |
| 逐场景规则 | [原报告](https://github.com/YBEMR/paper/blob/918a0f0c99a3547c71da99d31889cee1aacfe87c/research/x1_ch3_simplified_candidate_20261217/prior/experiment/report.md)，[早期适配代码](https://github.com/YBEMR/paper/blob/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5/research/x1_ch3_progress_20261205/X1_all_experiment_archives_20261205/X1_ch3_joint_mapping_diagnostic/run_adapt.py) |
| 原实验数据 | 918a0f0 的 `localstudy/tables/formal_energy.csv` 和 `templates.csv`，以及 [4fec731](https://github.com/YBEMR/paper/tree/4fec731fb28861ee8b3d5000379eb3046159be40/research/x1_ch3_exact_supplement_20261217/exact_add/tables) 的 `paper127.csv`、`cold9.csv`。逐文件版本和 Git 对象见 [sources.json](sources.json) |

**实际调用。** [mp.py](mp.py) 在登记模块外接入新输入，沿用 standalone 的工作进程、Exact 候选表、TablePolicy、compact 调频与正式认证，截取求解记录以保留调频前方案、第一项提名及完整获选排程。静态检查只说明登记文件与依赖一致。新输入来自 [cases.json](cases.json)，本批由外层驱动送入底层 records 接口。直接使用原命令行另跑 PLLI、D1_35、PHHI，原始摘要见 [controls.csv](controls.csv)。运行证据另含每次检查和认证次数、菜单指纹、各候选能耗与获选排程。

**消融。** S1 固定相同候选表与局部评分，按场景尝试并固定第一个前缀时序可行的配置。J1 为原联合搜索。S0、J0 读出对应阶段的最优安全初始解。Jfirst 保留 J0 与第一项调频后的安全优者。Narrow 只用最宽容量档选取代表配额，保留公共的平衡候选及后续步骤。它仍调用共同的分桶过程，不能把能耗差解释为运行时间差。每组比较检查 S 和 J 的候选表指纹相同，允许共同没有候选的输入。

**文献对照。** 仓库的 12 月 17 日逐场景记录未包含完整运行驱动，本批采用可查源码和规则重建。回放吻合仅覆盖所列样例。Zhou 采用静态评分，Li 采用温度与热阻修正和可选的局部逆序降频，场景间传递可用时间、频率、后处理预约和 Li 使用的边界温度。两者分别用 24 个权重、12 个权重与两种降频设置，参数取 `registration.json`。CAuWS 按 4 或 8 请求与场景边界较早者截断，两个时延惩罚权重为 0、4。Niknafs 使用 (1,稳态,晚,0)、(4,瞬态,晚,0)、(4,瞬态,早,4)、(4,瞬态,早,12) 四种预看设置。完整路径统一复核并选能耗最低的安全输出。

Zhou、Li、CAuWS 禁止把新场景的切频提前到上一段。MixedPrefix 是离线算法，Niknafs 允许有限预看。统计中另在五者均可行且 MixedPrefix 没有提前切频的子集上比较。该筛选依赖实际排程，只用于敏感性分析。算法拥有的信息、计算预算与路径选择空间有区别，因此这些结果只描述给定适配和条件下的表现。

**时限和复用。** CAuWS 与 Niknafs 每组设置 150 s，局部 MILP 最多 2 s，相对间隙 0.002。CAuWS 仅在无热约束的局部模型正常收敛时跨输入缓存。键包含相对请求矩阵、时长、能耗、空闲时刻、当前频率、后处理占用和惩罚权重。热筛查和必要的带热约束重解逐块独立执行。主轮多个进程并发，启动时间错开。另有一次无其他研究计算并发的 CAuWS 重放，沿用已有缓存。[追加说明](ADDITIONAL.md) 记录选择原因。原日志的非最优整数解计数仅覆盖无热约束的模型调用，不是所有内部时限触顶次数。各行 wall_s 除实验五外只供排查，不横向比较。

## 复核与重跑

使用完整保留历史提交的 paper 克隆，在仓库外的空目录进行。Linux x86-64，运行时 Python 3.12.16，NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2、llvmlite 0.44.0。仿真环境报告为 AMD EPYC 9V74 虚拟 CPU，主轮使用多进程，每个进程内数值库单线程。绘图进程单独使用 Matplotlib 3.10.8、NumPy 2.3.5、fontTools 4.61.1、fontconfig 与 Noto Sans CJK SC。本报告中的时间是该共享环境的墙钟观测。

先从 GitHub 稿件解包原始结果，可在不运行优化算法的情况下重算时序、连续热认证、统计与图形。以下假定系统已有上述绘图环境，`repo` 替换为本机克隆绝对路径。命令仅在新目录写入复现材料，另在克隆登记一个分离的 Git 工作树。

```bash
repo=/path/to/paper
work=$(mktemp -d)
cd "$work"
cp -R "$repo/research/x1_ch3_paired_20261224" study
(cd study && sha256sum -c SHA256SUMS)
bash study/run.sh unpack "$repo"
```

若需从头运行，另开新目录，复制源文件和冻结清单。脚本将从已核对的源码生成结果，命令行回放更新新目录中的 controls.csv。首次运行需要下载数值依赖。激活了时间限制的整数规划和共享机器计时可能改变实际输出，应保留与归档的差异。

```bash
work=$(mktemp -d)
mkdir "$work/study"
cp "$repo/research/x1_ch3_paired_20261224/"{*.py,*.json,*.sh,PLAN.md,DESIGN.sha256} "$work/study/"
cd "$work"
bash study/run.sh run "$repo"
```

原始排程压缩文件为独立 XZ 流，每行一条 JSON。按 tag 从 cases.json 取参数，dev 前缀则使用原归档的同名输入。plan 的行顺序与日历一致，三列依次为频率编号、主推理起点、主推理终点，单位为 0.1 ms。编号 0～7 归 GPU，8～11 归 NPU。未获选的候选保留评分、状态或指纹。调频前和第一项调频的获选方案嵌在 counterfactuals 字段中。解包过程检查每个方法与输入组合恰好出现一次。

[audit.py](audit.py) 调用独立 review 模块重建请求、初温与逐段功耗。逐项检查释放时刻、主推理时长、每个请求的截止期、资源冲突、切频开销与排程指纹。温度与能耗通过增广矩阵指数独立积分，区间内部采用保守上界，必要时递归二分。能耗、峰温、上界及参考能耗误差须分别小于 10⁻⁶。完全相同的物理条件、请求日历及排程只积分一次。历史使用周期映射推进并复查末周期峰值。不可行证明按容量加权负载或强制设备区间重新计算。其他未找到方案的记录仅检查未交付状态。

## 表格约定

- [records.csv](tables/records.csv) 按输入和方法保留状态、时间、能耗、温度、检查次数和排程指纹。[attempts.csv](tables/attempts.csv) 给出对照内部逐设置的返回状态，失败后继续其余设置。局部超时和整条流未成功是不同计数。
- [comparison.csv](tables/comparison.csv) 每个新对比输入一行。[paired.csv](tables/paired.csv) 是并发主轮，[serial.csv](tables/serial.csv) 仅把 CAuWS 换成全部输入的串行重放。common 取该轮五者均可行的交集，pair 仅要求该对方法可行。两表中的其他三个 pair 结果相同。
- [coverage.csv](tables/coverage.csv) 给出可行率及各失败类别。[replay_cauws.csv](tables/replay_cauws.csv) 比较两轮 CAuWS。[no_advance.csv](tables/no_advance.csv) 给出排除提前切频的敏感性结果。CAserial 是同一种 CAuWS 适配的复测标签。
- [audit.csv](tables/audit.csv) 的小数为独立复算值。统计使用原始证书，空白表示无可用量或不适用。upper_C 为全时域认证上界，peak_C 为事件端点及必要的细分处最大观测值。图中轨迹按 50 ms 采样，末点补至尾窗结束，认证不依赖绘图采样。
- [分组索引](panels.json) 的列依次为组别、水平、样本编号、输入标识。原始 L 表示到达强度，D 表示截止时间，A、B、H 对应环境、历史与温限，S3 至 S8 为规模扩展。E5 两场景直接重用 L2_120，另作串行计时。

- [balanced.csv](tables/balanced.csv) 固定同一类别组和同一实验内的三档编号。balanced_pair 要求这对算法在三档都成功，balanced_common 要求五算法在三档都成功。适合核对逐档变化是否受到可行样本变化影响。
- 串行复测中有两条 CAuWS 候选在完整设备冲突检查时被拒。[中断与恢复记录](notes/README.md) 保留首个异常栈、恢复范围及两条候选的位置。检查未放宽。
