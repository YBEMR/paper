# Core 复现与归档说明

## 固定输入与环境

候选目录为 research/x1_ch3_core_candidate_20261214。独立求解只需其中的 algorithm 目录。对照、构建与复核脚本使用同一父目录下的 x1_ch3_progress_20261205、x1_ch3_simplification_20261214、x1_ch3_hybridcore_20261214。父提交为 a3d1644a6cd04a40a3a9972e560e913151621290。旧版实现与平台包来自 246cef9，甲版实施细节来自 ca19f1f。独立适配的额外输入在 [552d6c7](https://github.com/YBEMR/paper/tree/552d6c7010bcc61d7cb65f245b76e1e6aacaa23e/research/x1_ch3_baseline_independence_20261210)，可另行只读检出。

实测为 Windows 11、Intel64 Family 6 Model 165 Stepping 2、Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2。线程设为 1，独立进程启动，不预热，不并行计时。使用解释器自身的 platlib 和 purelib，不从用户安装目录导入。需要启用断言。按 Git 对象原始换行检出，历史回执中的 SHA-256 针对原字节。

在研究目录运行以下命令。建议复现时使用新检出副本，避免重写已经提交的派生表格。不要将单次接口演示计入正式样本。

```powershell
python -I -S -B -X utf8 tools/verify_delivery.py
python -I -S -B -X utf8 algorithm/algorithm.py --case PLLI --out PLLI.json
python -I -S -B -X utf8 algorithm/algorithm.py --case PHLI@48.32 --out PHLI-limit.json
python -I -S -B -X utf8 algorithm/algorithm.py --case mix60_None_35_80_Proposed_1 --out mix60.json
```

也可以使用 --config 指向单个原始工况的 JSON 或 gzip JSON。--case 以 algorithm/cases.json 中的名称为准。设备和频率用原全局编号，0 至 7 属于 GPU，8 至 11 属于 NPU。计划行依次为频档、主推理起始 tick 和完成 tick。SHA-256 使用小端有符号 64 位整数的行优先字节序。Python 导入示例为

```python
from algorithm import registered_cases, solve, records, delivery

inputs = registered_cases()
one = solve(inputs["PHHI@49.6"])
print(one["status"], one["winner"])
batch = records([inputs["PLLI"], inputs["PHHI"]])
for record in batch:
    print(delivery(record)["status"])
```

solve 单独创建工作进程，输出 JSON 兼容的交付记录。records 面向同维度、同电气配置和同温限的一批输入，返回原审计记录结构。公共封装将该批次隔离执行后再迭代返回，因此进程启动、序列化及批量等待不得作为首条内部求解耗时。沿用原始记录层的线性松弛异常行为，mix60 这类容量见证使用 solve 或命令行取得分类结果。invalid_history、proven_infeasible 和 no_safe_schedule_found 的语义不可互换。

## 复核固定计划

```powershell
node tools/recovered.mjs
```

此脚本使用标准组件读取父提交的压缩回执，构造真实事件账本，对增广矩阵做缩放、级数展开和平方。它核对 120 行可重新定位的计划及日历哈希，检查事件能量和连续上界，容许独立复积分与原求解输出在 10⁻⁶ 内的数值差，绝不改变温限或交付判据。恢复后在 JavaScript 环境执行了相同的核心计算，Node 文件封装尚未在断开的 Windows 工作区直接执行。另有 Python 独立计算路径使用 SciPy expm，见下节。

## 恢复验收与本机回执

先从原工作区保全 results/raw、results/api、阶段表和原 algorithm 源码，按 manifest 校验提交版本。若找不到完整原件，才在另一个副本运行以下命令。已存在的同名回执会被跳过。engine 摘要不一致时禁止共用批次。

```powershell
python -I -S -B -X utf8 tools/check_inputs.py
python -I -S -B -X utf8 tools/vendor.py
python -I -S -B -X utf8 tools/bindings.py
python -I -S -B -X utf8 tools/run.py
python -I -S -B -X utf8 tools/api_checks.py
python -I -S -B -X utf8 tools/replay.py
python -I -S -B -X utf8 tools/migrate.py
python -I -S -B -X utf8 tools/baselines.py
```

1. check_inputs 先检验历史指纹、109 行回执、日志与 18 个受控关联，再生成输入。vendor 仅在构建时从固定版本导出静态模块，不参与求解。应核对生成目录与提交目录的实质差异，记录换行或序列化差异。bindings 比较 AST 并检查实际绑定，原运行通过 51 项静态比较与 19 个运行入口定位。
2. run 每项只发起一次求解。先运行 8 个代表输入和 8 个受控输入，再补齐三组各三次，最后只对缺少路径的 PHHI@49.55、tight、T1_4 补甲版对照，对 mix100 补 Base。worker 的观察器包裹旧的路径生成器、当前静态模块及回放函数，不改变评分、配额、预算和排程。测量 records 第一条结果，屏蔽进程启动、模块导入、事后哈希与写盘。
3. api_checks 只调用一次 H1_25 的 records 及一次 mix60 命令行，分别验证缺失计划、批接口与 CLI 到 solve 的证明路径。
4. replay 按同一排程哈希取回原时序，重建每一项自己的任务日历、热史和电气配置。对同输入同排程复用物理积分，不搜索基线。输出 trajectory 分表。migrate 重验候选消费顺序、提名及最终调频排程，生成完整迁移表。baselines 复算 669 行历史预算及 96 组统计，缺失计划必须单列。
5. 在独立适配的只读检出已就位时，另行执行以下命令。第一个参数替换为该提交中研究目录的实际路径。review 重建审查表和四张 SVG，报告引用口径采用当时的实测数据。

```powershell
python -I -S -B -X utf8 tools/adaptations.py ../x1_ch3_baseline_independence_20261210
python -I -S -B -X utf8 tools/review.py
```

对照脚本可能重写当前副本中的重建表，故归档版本与复现版本分开保存。原始控制台计时精度为 0.001 s，表中中位数与范围从原汇总读取。重新运行应独立记录机器、版本和钟表边界。历史冻结配置及第四章不参与写入。本轮未设置 GitHub Actions 或其他自动实验。
