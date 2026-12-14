# Core 复现与归档说明

## 固定输入与环境

候选目录为 research/x1_ch3_core_candidate_20261214。独立求解只需其中的 algorithm 目录。对照、构建与复核脚本使用同一父目录下的 x1_ch3_progress_20261205、x1_ch3_simplification_20261214、x1_ch3_hybridcore_20261214。算法研究基点为 a3d1644a6cd04a40a3a9972e560e913151621290，候选归档父提交为 1cfa0b39bf62c6b07d1a9cb2d17ded09e7ff0b11。旧版实现与平台包来自 246cef9，甲版实施细节来自 ca19f1f。独立适配的额外输入在 [552d6c7](https://github.com/YBEMR/paper/tree/552d6c7010bcc61d7cb65f245b76e1e6aacaa23e/research/x1_ch3_baseline_independence_20261210)，可另行只读检出。

本轮使用 Linux 6.18.64、Intel Xeon Platinum 8573C、CPython 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2 和 llvmlite 0.44.0。历史 Windows 环境仅作旧记录来源。线程设为 1，独立进程启动，不预热，不并行计时。使用解释器自身的 platlib 和 purelib，不从用户安装目录导入。需要启用断言。按 Git 对象原始换行检出，历史回执中的 SHA-256 针对原字节。

在研究目录运行以下命令。建议复现时使用新检出副本，避免重写已经提交的派生表格。不要将单次接口演示计入正式样本。

```bash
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

## 归档核验

从 Git 检出本次提交，保留候选、冻结版、精简研究及混合实验四个同级目录。所有命令在候选目录下运行。verify_delivery 只读校验，含文件摘要、输入、交付、跨批次比较、独立轨迹和汇总断言。它不启动求解，也不需要另检出独立适配源码。rebuild 在空临时目录重新导出 25 个引擎文件及 1 个输入文件，验证另两个接口源文件并重写本副本的 clean_export.json。第二条脚本仅需在复现副本中执行。

```bash
python -I -S -B -X utf8 tools/verify_delivery.py
python -I -S -B -X utf8 tools/rebuild.py
```

文件指纹有两种定义。[算法校验清单](results/checksum_algorithm.txt)中按相对路径排序，每行是 SHA-256、两个空格、路径和 LF。整个清单再做 SHA-256 得到冻结建议中的代码指纹。工作进程的 engine 是按路径升序直接串接 28 份 Python 与 JSON 文件原始字节所得的 SHA-256，值为 39aff5d7df7b30809bc40560447980aa36c8d4a5df752841ba73e9da7370f8f8。新回执的 source 是观察器对实际搜索输入的摘要，与任务日历哈希、完整物理输入哈希、排程哈希分别使用。

## 从头复现 Linux 批次

使用完整的新检出副本。原件保留在已提交的目录，副本先把已有 raw、api、probe 目录移到独立备份位置。若仅想检查回执，执行上节首条命令即可。新批次不覆盖任何已有计时。对同一份中断的副本，运行器会跳过已有的同名 JSON，需要先核对环境和引擎摘要。

```bash
set -eu
export TZ=UTC
export PROCESSOR_IDENTIFIER="$(awk -F ': ' '/model name/{print $2;exit}' /proc/cpuinfo)"
backup="$(mktemp -d)"
for name in raw api probe; do mv "results/$name" "$backup/$name"; done
run_core_check() { python -I -S -B -X utf8 "tools/$1.py" "${@:2}"; }
run_core_check check_inputs
run_core_check vendor
run_core_check rebuild
run_core_check run
run_core_check api_checks
run_core_check probe
run_core_check bindings
run_core_check path_audit
run_core_check replay
run_core_check migrate
run_core_check baselines
run_core_check adaptations ../x1_ch3_baseline_independence_20261210
run_core_check review
run_core_check archive_checks
```

其中 adaptations 的实参为从提交 552d6c7 另行检出的独立适配目录，可用绝对路径。先将独立适配放在上述位置或替换这一路径。Git 的原始清单仅适用于提交时的原字节，新的计时不会与提交逐字节相同，复现副本用 archive_checks 复核行为。不要用新计时改写原归档。清单不包含自身。

1. check_inputs 重审历史文件指纹、109 项回归、完整输入和 18 项受控关联。vendor 仅在构建时导出静态模块，独立入口不加载研究替换脚本。算法输入和预算来自固定配置。
2. run 逐次产生 22 个独立 Core、3 个甲版及 1 个 Base 回执。worker 在实验侧观察候选和回放。每次计时从内部 records 迭代开始到首条结果返回，包含初始化、首次编译及搜索，不含进程创建、导入、序列化及事后热轨迹检查。mix60 计到容量见证取得。20 s 只用于分析。
3. api_checks 对 H1_25 走公开 records，对 mix60 走命令行到 solve。probe 针对已发现摘要差异的 heavy_8 和 four_mix_8，各用相同环境执行一次甲版，并保存输入字节。它们不加入计时统计。先完成这两项，再执行 bindings。
4. path_audit 对捕获的搜索输入重建交织向量、坐标顺序、热耦合前 384 项与双流各 384 项，并重放交替去重。离线排序核对沿用历史审计程序，没有运行其他精简方案。
5. replay 逐项取回最终排程，验证日历、时序、摘要和入口，按电气配置用 SciPy expm 独立计算 10 维增广矩阵，输出四张 trajectory 表。migrate 生成 127 行迁移及受控、验收和计时表。baselines 重建 669 条原预算和 96 组统计，不搜索基线。adaptations 对 176 条独立适配另行核对。review 生成实验分类、原图来源和 4 张图。
6. archive_checks 分开核验离散量与浮点量。相同机器的两处输入差异对照必须精确相同。对旧机浮点字段保留原值并报告绝对差，跨机容差沿用独立积分检查尺度 10⁻⁶。比较胜负另用历史 10⁻⁷ J 平局口径并保留严格符号计数。两项都不进入求解器。
7. 可选用 Node 24.24.0 运行以下独立交叉检查。该路径只涉及父提交可恢复的 120 行，使用缩放、级数展开和平方，未包含新补齐的 H1_25。主结果仍以 121 行完整复算为准。

```bash
node tools/recovered.mjs
```

## 只读证据的界限

旧 Windows 原始 JSON 未能取回。results/windows_legacy 中五份文件与父提交对应结果字节相同。历史计时、Linux 新批次、两个同机对照各自独立。入口、实验控制与脚本只用于第三章候选，未启用自动实验。缺少完整计划的 58 条基线不进入统一认证通过计数。
