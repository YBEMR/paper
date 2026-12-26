# 复现与数据说明

本目录固定在 [2bca492](https://github.com/YBEMR/paper/commit/2bca492ca459fe7220f3d5c13ed9556c2fa3f73a) 的依赖上。[预先确定的方案](PLAN.md)、[主调用顺序](order.json)和 [SHA-256 校验](design.sha256)一起约束输入、种子、执行顺序和求解入口。九个原组各 50 条，F2 与 N2 是此前两份双场景两类输入，N4 是双场景四类，L8 是八场景两类。双场景编号的后两个参数表示每秒请求数和相对截止期（毫秒）。L8 每秒 120 个请求，期限 35 ms。每场景 1 秒，末尾保留 40 ms。每个任务流包含 240、320 或 960 个请求。原数据有开发复用，部分组沿用相同类别比例，不能视为随机独立抽取的 450 种部署。

## 本次使用的方法

| 方法 | 本批调用和约束 |
|---|---|
| Bridge | [Guard](../x1_ch3_boundary_20261225/joiner.py) 保留前端热感知、先两条调频路径按需补至四条、空菜单补查和交界调整。最多 384 次全流时序筛选。独立子进程调用[候选入口](../x1_ch3_bridge_vs_exact_20261225/candidate.py)。 |
| Zhou | 沿用[原适配](../x1_ch3_four_literature_20261225/zl_run.py)，设备与频点组合成虚拟核，枚举 24 个余量参数，最终做热验收。 |
| Li | 沿用同一文件中的热负载与余量分派，12 个参数各有启用和关闭反向降频两种设置。 |
| CAuWS | [分块 MILP](../x1_ch3_four_literature_20261225/cauws.py) 按块宽 4、8 和推进惩罚 0、4 组合成四种配置。每配置最多 150 秒，单次局部求解不超过 2 秒，目标间隙 0.002。关闭跨输入块缓存。允许返回限时前得到的候选，统一复核后才计成功。 |
| Yao-GE | [上次 GE](../x1_ch3_yao_fair_20261225/factorial.py) 联合编码设备与频点。在 100 个随机个体中至多替换 1 个为最早完成时间贪心初解。每代至多保留一个可行精英，100 代后取末代最优。使用原 X1 适配的二元锦标赛、两点交叉概率 0.9、每基因变异概率 1/N，N 为请求数。 |

四项文献对照的模型和预算均有项目适配。请结合[文献依据与差异](../x1_ch3_four_literature_20261225/METHODS.md)及[两项遗传机制消融](../x1_ch3_yao_fair_20261225/)解读。本次按用户确认将 GE 作为 Yao 主对照。贪心和单精英是 X1 实现的增强项。其余三项文献实现和 Bridge 不变，正式登记的 Exact 仅作静态身份核对。

## 同批执行和复核

- Linux x86-64，环境报告 AMD EPYC 9V74，9 个逻辑 CPU 各绑定一个工作进程，限制数值库内部线程。两类流 7 个进程，四类流 2 个进程。同一输入在同一逻辑 CPU 上串行执行。每组每个方法在五个主调用位置各出现十次，分别运行各自的预热和正确性检查。额外四个 GE 种子在主比较后执行。原始分卷记录 CPU 编号、调用顺序和各轮结果。
- 使用相同释放日历、截止期、历史入口、35 ℃ 环境、80 ℃ 连续温度上限和整机窗口能耗模型。预处理、后处理及变频均计入可行性。对照使用同一必要条件预检，Bridge 沿用自己的判定。求解开销包括本次输入准备、预检、搜索和末次验收。排除进程预热、通信、存盘及事后审计。各自内部预算不同，600 秒为单例上限基准，后验检查实际耗时。CPU 时间与端侧任务流的运行时长含义不同。
- [逐输入原始分卷](raw/)每行包含一条输入的九次调用。GE 表示 Yao-GE，轮次 0 进入主表，1 至 4 只用于随机性检查。分卷保留候选排程、失败原因、审查证据、求解器状态、种群摘要和逐代轨迹。普通失败染色体由固定种子复算。所有文件以 [SHA256SUMS](SHA256SUMS) 核对。
- [核验程序](verify5.py)独立重建请求、资源占用和功率事件，用矩阵指数复核能耗与温度。对两类输入去除热、切频和后处理冲突，保留前处理、期限及最快执行时间，枚举非支配完成时间对。若松弛状态集已空即可判为不可行。其余输入靠实际可行解或经复核的必要条件证据分类。历史结果只用于回归检查。
- [分析程序](report5.py)复用上次共同解和计时公式。[单独的复算检查](crosscheck.py)从分卷另行核对逐次数据、顺序、五方交集、逐对节能、汇总均值和分位数。平均节能按每条输入等权，汇总总量之比另列，正值表示 Bridge 节能。绝对差不超过 0.000001 个百分点计平。P95 取排序后第 ⌈0.95n⌉ 个值。

## 数据表索引

| 文件 | 读取方式 |
|---|---|
| [paired.csv](tables/paired.csv) | 每个输入一行。方法名列为状态，`ok` 表示返回通过复核的排程。后缀 `_J`、`_cpu_s`、`_wall_s`、`_upper_C` 分别是整机能耗、CPU 秒、墙钟秒和温度上界。对照名加 `_saved_pct` 表示 Bridge 相对该方法的逐条节能率。 |
| [comparison.csv](tables/comparison.csv) | 全体、三类场景结构、九个输入组各列五种方法。求解率和计时覆盖组内全部输入。能耗及胜平负只比较 Bridge 与本行方法共同成功的输入。 |
| [intersection.csv](tables/intersection.csv) | 固定五方共同成功集合。所有方法的 `other_mean_J` 使用同一分母。`sole_lowest` 和 `joint_lowest` 分别是单独、并列最低能耗的输入数。 |
| [timing.csv](tables/timing.csv) | 分别保留全体、可行、逐对共同解、五方共同解、各自成功及失败六种统计。CPU 时间相对变化按均值之比计算，正值表示 Bridge 用时更短。 |
| [coverage.csv](tables/coverage.csv) · [feasibility.csv](tables/feasibility.csv) | 各种成功组合的数量、逐输入可行性、请求日历指纹及历史温度。 |
| [seeds.csv](tables/seeds.csv) | GE 五轮分别对同一条 Bridge 主运行结果做配对。其他四种方法没有重复求解。 |
| [work.csv](tables/work.csv) · [parameters.csv](tables/parameters.csv) · [cauws_sensitivity.csv](tables/cauws_sensitivity.csv) | 搜索量、CAuWS 各配置、触发局部或配置时限的分组结果。不同算法的搜索计数单位不同。 |
| [calls.csv.xz](tables/calls.csv.xz) · [regression.csv.xz](tables/regression.csv.xz) · [certificates.csv.xz](tables/certificates.csv.xz) | XZ 压缩的逐次调用、与前批指纹的核对以及独立排程核验。解压后按 UTF-8 CSV 读取。 |

## 从完整仓库复算

在本目录使用 Python 3.12。归档运行版本为 3.12.16。以下命令将四项依赖独立安装到临时目录。复核在另一临时目录从分卷生成全部表格，逐字节核对，无需求解器重跑。

```bash
export X1_LIBS="$(mktemp -d)"
python -m pip install --target "$X1_LIBS" numpy==1.26.4 scipy==1.13.1 numba==0.61.2 llvmlite==0.44.0
bash verify.sh
```

若需从头求解，使用至少 9 个可绑核的 Linux 逻辑 CPU 和带完整历史的仓库。以下命令按正式登记准备静态检查目录，再把新结果写到单独临时目录。发布结果保持不变。限时 MILP 的状态和时间会随 CPU 和负载发生变化。

```bash
export REG_ROOT="$(realpath ../..)"
temp="$(mktemp -d)"
export EXACT_ROOT="$temp/exact"
git -C "$REG_ROOT" worktree add --detach "$EXACT_ROOT" 918a0f0c99a3547c71da99d31889cee1aacfe87c
python -B "$EXACT_ROOT/research/x1_ch3_simplified_candidate_20261217/pilot/prepare.py" "$REG_ROOT"
bash run.sh
```

[对比图脚本](plot5.py)单独使用 Matplotlib 3.10.8、Liberation Serif 和 Noto Serif CJK。可在新结果的 study 目录执行 `python plot5.py`。非默认字体位置可通过 `X1_CJK_FONT` 指定 Noto Serif CJK 字体文件。
