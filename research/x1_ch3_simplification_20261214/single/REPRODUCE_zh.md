# MixedPrefix384 五项机制复核

本包包含独立复核用的脚本、逐次计时、候选排序和温度对照结果。第三章正式算法、实验基线和论文均沿用原文件。脚本从本机冻结目录读取必需的程序和数据，复制到进程专用临时目录后切换相应实现。脚本退出时清理临时副本。

## 准备

- 使用仓库 YBEMR/paper 在 246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5 的 research/x1_ch3_progress_20261205 目录。建议直接用已有的 X1_ch3_freeze_20261207 目录。校验要求被登记文件的字节与冻结清单一致。
- 本次在 Windows、Python 3.12.4、NumPy 1.26.4、SciPy 1.13.1、Numba 0.61.2 下运行。调用方式沿用冻结求解器的进程内 records 接口，GPU、NPU 是被模拟的执行设备。
- 每项使用独立进程，避免任务画像或 Numba 编译状态交叉。脚本中的 patch 仅在进程内生效。无需改写算法文件，亦无需连接外部服务器。
- 仓库 X1 代码用 DLA 表示论文中的 NPU。正式配置为每条流最多检查384个候选时序、至多20个初始方案、4个不同的待优化设备映射。
- 本包不含原始仓库。所有原始案例及运行时依赖从给定的冻结目录读取。

## 复现

在本研究目录的根目录（含 recheck.py）打开 PowerShell。建议先运行 check，再按需要逐项运行。计时试验请串行执行。

~~~powershell
$project = (Resolve-Path -LiteralPath '../x1_ch3_progress_20261205').Path
python -B -X utf8 .\recheck.py $project check
python -B -X utf8 .\recheck.py $project dp
python -B -X utf8 .\recheck.py $project long
python -B -X utf8 .\recheck.py $project que2
python -B -X utf8 .\recheck.py $project que4
python -B -X utf8 .\recheck.py $project pot2
python -B -X utf8 .\recheck.py $project pot4
python -B -X utf8 .\recheck.py $project thermal
foreach ($test in 'ref0','ref1','ref2','EA','EB','central','dla_low','dla_high','norm') {
    python -B -X utf8 .\recheck.py $project $test
}
~~~

脚本在标准输出给出标记为 DATA、ORDER、MAP、THERM、REG 的 JSON 行。可以用 PowerShell 的 Tee-Object 另存输出。这次测试的原始数值和汇总位于 single/results 目录。脚本不会覆盖这些记录。

## 阅读数据

- timings.csv 为完整求解每次用时，单位秒。paired.json 为对应分组合并记录。时间从 records 求解开始到获得完整结果为止，排除解释器启动、导入和首轮 JIT，包含菜单重建、完整时序与电热认证。每次求解前清除局部菜单缓存。各阶段计时只覆盖部分步骤，不应直接相加作为总时长。
- dpC 在 D1_25 和 PLMI 上按轮换顺序各测三次。longC 在 heavy_8 上交换顺序测两次。不同组的基准时间应在组内比较。NoCum 保留同一0.1 ms 温度网格和每个小区间的梯形面积，按需累加所需区间，空闲项使用前一请求最早可完成时刻为局部积分原点。NoPrefix 只移除前缀最优值查询，直接遍历可达前序时刻。
- pot2C、pot4C 对同一批初始方案分别使用原规则、仅按能耗选取（NoPotential）、完整利用期限余量（NoDiscount）或以参考增量能耗估计潜力（RefCredit），其余逻辑保持一致。计时为预热后单次结果。RefCredit 仅改变筛选时的估计，动态规划和最终认证仍使用原温度模型。
- order.csv 与 orders.json 为组合生成阶段三次计时。configuration 使用逐场景传热模型，free、linked 分别指独立与联选的设备映射组合。FullSort 实际完整枚举排序。BatchAll 对全部路径分块算分并保留前384，候选临界处用原逐场景评分顺序复核，控制中间内存。verified_first 为核对的有序组合数。零表示只测了优先队列，没有全枚举。que2C、que4C 的完整求解对照均为预热后单次。
- thermal.csv、thermal.json 对比连续温度检验。NoSplit 只接受可由初始区间上界直接确认的候选。Endpoint 仅检查事件端点，Grid 检查0.1 ms 网格，两者均为诊断方法，表中 safe 仅指通过相应检查。Norm 改用无穷范数导出的导数界，保留自适应细分。没有通过上界检验时，应判为未能确认或预算内没有找到可行解。PHHI@49.56 是增加的临界诊断点，排除在登记样本统计之外。
- regression.csv 与 regression.json 是扩展质量核对，RefCredit 使用 ref0、ref1、ref2、EA、EB、central、dla_low、dla_high 八批。Norm 使用 norm 批次。每次都将新的输入哈希与当前冻结工况及原回执匹配，参考结果直接取自冻结档。各批对应的任务流可能相同，仅分组统计。change 是相对原版整机能耗变化百分比，正值表示增加。非共同安全工况留空。
- 计时用于本机工程判断。在其他硬件、其他负载及第四章的限时模式下应重新检验。本包不自动替换任何正式结果。
