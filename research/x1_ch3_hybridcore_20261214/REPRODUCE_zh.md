# 复现与独立核查

本目录位于仓库 [YBEMR/paper](https://github.com/YBEMR/paper) 的 research 下，和两个基准目录同级。仅需要该仓库本分支的这三个研究目录。

| 目录 | 用途 |
|---|---|
| [x1_ch3_progress_20261205](../x1_ch3_progress_20261205/) | [246cef9](https://github.com/YBEMR/paper/commit/246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5) 的 MixedPrefix384、任务日历、物理模型和冻结表 |
| [x1_ch3_simplification_20261214](../x1_ch3_simplification_20261214/) | [ca19f1f](https://github.com/YBEMR/paper/commit/ca19f1f4b71e553d0ca973ab41169a1c4d057499) 的隔离驱动、整数枚举、前向下界、逐层排序和无穷范数认证实现 |
| x1_ch3_hybridcore_20261214 | 本轮变体、固定运行清单、原始数据、核对程序和报告 |

使用完整路径检出上述同级目录并保留原文件字节。仓库已禁用自动行尾转换。运行脚本只在临时副本载入求解器。计时前校验原冻结清单，运行清单还校验上轮登记的 390 项 SHA-256，检查三个直接运行脚本与引用的变体文件。避免在未核实来源的目录中运行动态载入代码。

## 1. 环境

本次采用 Windows x64，Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2。计时对应本机 CPU 上的求解过程。GPU 与 NPU 是模型中的执行设备，源码用 DLA 表示 NPU。版本和处理器信息见[批次清单](results/design.json)和[环境记录](environment.json)。

在本目录打开 PowerShell，使用已安装上述依赖的 Python。每个求解进程使用 `-I -S -B`，隔离用户启动项并禁用字节码写入。程序加入解释器的标准包路径和研究代码目录，限制数学库和 Numba 使用单线程，用 Python 审计钩子禁止套接字连接与地址查询。脚本无须在线下载。PowerShell 的宿主遥测与求解器分开管理。若需关闭宿主遥测，应在启动宿主前按[官方说明](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_telemetry)配置。

## 2. 核对已存档数据

以下命令不运行调度器。第一条只读校验，后三条在独立目录重建表格。可使用同版本库检查浮点数的取舍和并列次序。

~~~powershell
python -I -S -B -X utf8 .\verify.py .\results
Copy-Item -LiteralPath .\results -Destination .\check_copy -Recurse
python -I -S -B -X utf8 .\audit.py .\check_copy
python -I -S -B -X utf8 .\summarize.py .\check_copy
python -I -S -B -X utf8 .\verify.py .\check_copy
~~~

复制前使用尚不存在的目标路径。核对程序将差异显式列出，正常完成校验只说明证据结构和计算关系成立。需要另看能耗、排程和排序的差异列。

## 3. 完整复现本轮 40 次求解

~~~powershell
python -I -S -B -X utf8 .\run.py .\rerun
python -I -S -B -X utf8 .\audit.py .\rerun
python -I -S -B -X utf8 .\summarize.py .\rerun
python -I -S -B -X utf8 .\verify.py .\rerun
~~~

[run.py](run.py)在首次调用时锁定工况、方法、轮次、版本和代码指纹，之后只续跑未完成的项目。为防止混批，若指纹不同，请另用空目录。完成后的 40 份原始回执不会被下一次调用覆盖。

- 两组八场景工况分别做三轮，每轮四个版本依次启动独立进程。方法顺序按轮次和工况轮换。其余四个工况每方法独立运行一次。除这六个输入外，不生成其他工况。
- [hybrid.py](hybrid.py)沿用上轮驱动的准备部分和五档容量切片。Base 走冻结路径，Core 与 CoreList 走同名变体。HybridCore 先装入 Core，仅将加性组合生成函数替换为 [products_by_layer](../x1_ch3_simplification_20261214/variants/lists.py)，并断言热耦合生成器仍为 [forward_iter](../x1_ch3_simplification_20261214/variants/combo.py)。未启用丙的扫描替代。
- [worker.py](worker.py)每次只调用一次正式 records 入口。从创建迭代器前到获得第一条完整求解结果为止，以 perf_counter 记录 wall time。包括内部初始化、首次 JIT、配额、组合、时序回放、认证、提名和调频。排除 Python 启动、导入、基准文件复制、读入工况、求解后事件复算、排序核对、汇总及文件写入。四个版本均由相同的轻量观察函数保留生成器输出和回放向量的引用，未在计时内执行独立搜索核查。
- 新进程不保证操作系统文件缓存为空。完整耗时是各次独立测量，冷启动数字不宜和先前的预热实验混算。20 s 仅用于事后计数。600 s 的检查位置与冻结算法相同。
- 首次批处理在第 1 份回执写入后因宿主遥测审批中断。获准继续后，按原批次指纹从第 2 项恢复。未覆盖首项，也未因某次耗时较大删除测量。中断间隔不在单次计时内。

## 4. 结果字段和复核口径

| 数据 | 内容 |
|---|---|
| [原始回执](results/raw/) | 每次的 case、任务日历哈希、获选排程哈希、候选来源、证书字典、种子来源、调频提名、实际消费的路径、送检模式哈希及通过标志 |
| [候选生成输入](results/inputs/) | 以 SHA-256 命名，保存局部菜单与模式哈希，以及适用分支的矩阵、入口状态、分组分数和联选权重。相同输入只存一份 |
| [逐次结果](results/tables/calls.csv) | sec 为完整求解秒数。delta_J 和 delta_pct 对照本轮同工况首个 Base。正数表示能耗增加。upper_C 为连续认证上界，margin_C 为温限减上界 |
| [解质量](results/tables/quality.csv) | 每方法、工况一行，数值列取首轮，consistent 标记多轮是否稳定，各 same 列要求该组每次均满足。完整排程哈希按原入口的小端 64 位整数数组核对 |
| [耗时](results/tables/timing.csv)与[分阶段耗时](results/tables/stages.csv) | 中位数、最小值和最大值。setup 含入口状态准备，lower 为原连续松弛下界，menu 为局部配置，candidate 含组合生成与时序筛选，construct 为构造余项，nomination 为提名，certificate 为完整认证，refine 为全流调频。lower 与组合搜索下界是两个量 |
| [初始种子](results/tables/seeds.csv)与[调频提名](results/tables/nominations.csv) | 按实际出现次序保存每个种子、映射、提名和优化结果的完整哈希。提名数可小于 4 |
| [搜索核对表](results/audit/search.csv)与[展开统计](results/audit/details.json) | generated 对应本次实际消耗前缀，prefix_generated 对应单独核对前 384 项。各分支的计数单位见下文 |

各阶段计时来自原求解器。总时间减去已登记阶段之和记为 unassigned_s。四类任务在 [four.solve_records](../x1_ch3_progress_20261205/four_task_tight/four.py) 中先准备入口热史和平台，再进入分阶段计时，这部分已计入完整时间和 unassigned_s。跨任务类别比较时不能仅看 setup。各列中位数不必相加等于总中位数。事件峰温从获选排程的功耗事件端点再计算，同时核对积分能耗。sample_peak_C 是原证书采用的采样峰值，必要时含细分点。两者都不能替代连续时间上界。

## 5. 独立排序核对

[audit.py](audit.py)只读本轮保存的菜单、状态和实际输出，不再调用求解器。按释放日历、配额和相位重建设备频率序列并逐项核对全流时序回放哈希。同一工况和方法的各次实际记录相同才共用一份详细核查。

1. **双场景。** 记录原实现算出的第一段状态数和完整配对数，两者之和记为生成量，同时单列实际送入候选筛选的[有序配对](results/audit/pair_order.csv)。
2. **加性映射。** 对每一路分别重建堆序列和逐层序列，核对[分数及坐标前缀](results/audit/mapping_order.csv)。再按真实菜单标识展开联选坐标，重建[双路交替与首次出现去重](results/audit/mapping_merge.csv)。原堆计新增且未见过的邻接坐标，排除初始点。逐层筛选计排序截断前生成的所有子路径。还原实际消耗量时包含 zip_longest 在停止前已预取的坐标，预取项不计入时序检查。
3. **热状态。** 原版与甲、HybridCore 计实际入堆的非根子路径，乙计逐层截断前的子路径。前向计算下界时试算的后续状态另列，不能充作入队路径。分别核对实际消费的前缀和[前 384 项代理评分及完整路径](results/audit/thermal_order.csv)。重载三场景穷举全部 1,728 个完整组合。重载八场景以候选前 384 项中的最高分作为阈值，用深度优先分区复核全部组合空间，只有分量下界高于阈值加保守余量时才排除整棵子树。其余叶子实际评分排序。报告明确区分剪枝覆盖量与实际评分量。

计数来自对真实生成输入和已消费次序的确定性重建。两个生成器的节点定义和单次工作量不同，生成量之比不能直接解释成时间之比。排序核对沿用双精度和 10 位小数的完整热代理评分，属于给定输入下的数值复核。
