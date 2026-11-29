# 环境温度实验复现

## 已发表数据的复核

本批次研究目录为 `research/ch3_formal_ambient_evaluation`。25、45°C 的审计日志及物理分片按温度和任务流存放。35°C 的输入、逐次运行和物理证据引用同仓库实验一的不可变提交 `b7998513e9712775dfe8e26723ff00dd37eac2d9`。复用决定见 [复用条件](config/reuse35_decision.json)，来源文件的字节指纹见 [复用清单](inputs/reuse35_manifest.csv)。

从本目录运行下列离线命令。复核会重写核验耗时，建议在独立副本中执行。完整排程恢复到此前不存在的目录。可从 census.csv 选任意 state=success 的温度、流、方法与重复号。

```bash
sha256sum -c SHA256SUMS
python verify_ambient.py
python restore_ambient.py 35 N02 Proposed 1 /tmp/ambient-historical-N02-r1
```

恢复的 plan.json、certificate.json 和 trace.npz 分别对应实际排程、该次证书及双精度事件轨迹。索引按计划、证书和分块轨迹的 SHA-256 匹配。相同排程多次出现时，用细分到具体运行的 certificate_sha256 还原实际保留的证书。同单元内的各次交付时刻由独立写后日志保留。

若已持有封账原始目录，可在独立检出内运行 `python -Bu postprocess_ambient.py "$WARM_ROOT"`，重新生成物理分片、三温统计和附录。采用 Linux 或 WSL 与实验一的 NumPy 环境；`PYTHONPATH="$FAST_SCRATCH/site"`。图形在 Windows 上使用与实验一相同的宋体和 Times New Roman 绘制，步骤见[图件说明](FIGURE_GUIDE.md)。

## 本轮实际执行

1. 从 main 读取登记，使用 `config/main_registry/research/formal_algorithm_registry/check_ch3.py` 对本次检出运行 native/B 和 formal/Proposed 两个静态门。[核验记录](config/registry_gate.json)
2. 在历史 Linux 数值环境中执行 check_reuse_runtime.py，比较 CPU 身份、可用逻辑核、线程限制、软件与 BLAS、200 个运行文件、编译的 DP 内核和实际解析的源码。[环境核验](config/ambient_runtime.json)
3. 执行 ambient_physics_check.py。固定同一中性排程，在三温下逐事件比较搜索传播、连续认证、调频轨迹积分和完整能耗；运行分类边界探针。检查中性计划及三温结果的原始证据见[物理预检](ambient_physics_zh.md)。
4. 执行 run_ambient.sh preflight。三温七法各运行一个独立中性单元，实际进入直接调频，核对每温 GA 与本次 C2 首解及 35°C 七法与历史首解。预检回执见[准入记录](config/ambient_admission.json)。
5. 冻结本轮运行器、协议、适配和准入记录后签发 504 单元。每流同一物理核的一条逻辑线程，方法轮换起点为流索引加上两倍的重复索引，第二重复反向。相邻温度的先后随流号、重复号及方法位置交替；六流一波。单元运行器沿用实验一的单调时钟、进程组硬限、在线物理证据和写后交付记录。
6. 每次求解读取同一原请求 CSV，变更独立实例标识和环境边界。新环境专门修正了调频交接构造函数中的固定 35°C 参数。功耗参考温度及其它模型和决策参数沿用冻结值。三温四节点初态分别取对应空闲平衡，温限均为 80°C。完整说明及文件指纹见 [物理核验](config/ambient_physics.json)。

本次 WSL 原始运行目录为 `$HOME/ch3_formal_ambient_eval_20261129_v1`。同一批次不允许重复签发。下面是本批次实际启动方式，协议冻结为 `14e59a5a305ed7d5ba6a860eb720c065e1d5d6c8`，运行器和预检冻结为 `5ee6fcbc5451622c02a798eb3bf63bf83c8bf3d8`。

```bash
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export TRANSFER_ROOT="$HOME/ch4_quota_transfer_v1"
export WARM_ROOT="$HOME/ch3_formal_ambient_eval_20261129_v1"
bash run_ambient.sh formal --freeze 5ee6fcbc5451622c02a798eb3bf63bf83c8bf3d8
```

**另建复现实验时**，使用空的 WARM_ROOT 和独立 Git 分支。数值环境准备见[实验一复现说明](../ch3_formal_energy_evaluation/REPRODUCE.md)。环境变量除上述路径外，设置 OMP_NUM_THREADS、OPENBLAS_NUM_THREADS、MKL_NUM_THREADS、NUMBA_NUM_THREADS 均为 1，PYTHONDONTWRITEBYTECODE=1。运行下列顺序并提交新批次自己的准入记录，取得其不可变 SHA 后供 `--freeze` 使用。预检记录包含当前耗时和路径，另一批次的记录无法与本批次逐字节相同。

```bash
PY="$FAST_SCRATCH/python/bin/python3"
"$PY" -Bu check_reuse_runtime.py
"$PY" -Bu ambient_physics_check.py
bash run_ambient.sh preflight
# 在独立复现分支提交新预检和冻结文件后
bash run_ambient.sh formal --freeze "$(git rev-parse HEAD)"
```

标准 Linux Git 工作树可直接执行。Windows 创建并由 WSL 读取的 linked worktree，Git 的工作树元数据可能包含盘符；此时 GIT_DIR 和 GIT_WORK_TREE 应设为对应的 Linux 绝对路径。本机运行器和历史证据以 Git 对象哈希核对。

## 表的读法

### 资源口径

计算预算为本轮新增 504 × 60 = 30,240 名义核秒。35°C 原 252 次不计入新增预算。运行时身份核查、固定排程检查、真实中性准入和正式预热各自计量。运行时一致性检查外层计时为 19.044 CPU 秒、28.574 墙钟秒。预检资源表沿用内层身份核查的进程累计 CPU 值 19.339 秒及该核查墙钟 28.287 秒，两套计时覆盖同一次检查，不作加总。固定排程检查共启动两次，初次因分类探针浮点容差断言退出，未留下完整进程计时；通过的一次使用 20.235 CPU 秒、20.011 墙钟秒。21 个中性入口的整批准入共用 559.616 CPU 秒、256.970 墙钟秒。两次物理检查和中性准入均未签发正式单元。

正式批次进程树 CPU、逐单元收费墙钟之和及并行墙钟在 [正式账本](results/budget.json) 中分别列出。离线归档、统计和证据验证见[离线账本](results/offline_resources.json)，绘图及渲染记录见[绘图清单](results/figures/manifest.json)和[图件核验](results/figures/verification.json)。

### 统计单位

每个观测由温度、流、算法和重复号唯一标识。逐次表保留首解、在位解、实际结束时间及停止原因。各温度的相对节能率只使用同温共同可靠流。两温能耗变化以低温值作分母，固定三温子集保持流身份不变。峰温表分安全终点及非安全候选。复用的 35°C 标注历史批次，运行时间随环境温度的因果解释受批次波动限制。
