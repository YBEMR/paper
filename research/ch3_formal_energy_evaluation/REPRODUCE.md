# 复现第三章正式能耗比较

## 冻结数据和研究程序

本目录位于 YBEMR/paper 的独立分支 `codex/ch3-formal-energy-evaluation`。从项目根目录执行以下命令。已发表批次的复查从汇总表、在线日志和物理证据开始，无需重新求解。若在另一机器重做实验，请为该批次使用新的 Linux 输出目录和独立预算；绝对求解时刻、在截止前完成的认证数量和能耗结果受机器负载影响。

```bash
git fetch origin codex/ch3-formal-energy-evaluation
git switch codex/ch3-formal-energy-evaluation
D=research/ch3_formal_energy_evaluation
python3 "$D/preflight_sources.py"
```

输入文件路径和 SHA-256 见 [manifest.csv](inputs/manifest.csv)。核对脚本使用 [source_audit.json](config/source_audit.json) 中列出的七个提交。未取全历史的检出可针对缺失的提交执行 `git fetch --no-tags origin <完整提交SHA>`。运行时除本目录外还用到同提交的 `research/ch4_unified_efficiency` 运行器及 vendor、`research/ch4_independent_final` 注册文件及运行器、`research/ch4_early_direct_confirm`、`research/ch4_quota_warm_confirm`、`research/ch4_quota_transfer` 的源码和 `research/ch4_quota_transfer/results/budget.json` 中的驱动指纹。

## 求解宿主

本批次使用 Ubuntu 22.04 / WSL2，Intel Core i7-10750H，6 物理核、12 逻辑线程。每个物理核仅取一条逻辑线程，单流固定在同一核上。运行时为 x86-64 CPython 3.12.3、NumPy 2.3.5、SciPy 1.17.0、Numba 0.63.1、llvmlite 0.46.0、psutil 7.1.3，动态规划内核由 GCC 11.4.0 编译。OMP、OpenBLAS、MKL、Numba 的线程上限均为 1。宿主处理器仅用于运行仿真。

- `FAST_SCRATCH` 指向数值环境根目录，其中 `python/bin/python3` 为解释器，`site` 为上述数值库，`nt`、`four` 是冻结模型和代码。
- `TRANSFER_ROOT` 指向包含 `driver` 的目录。原环境可直接执行下列核对命令。200 个源码、画像和夹具文件及一个已编译内核均按实际运行宿主的字节登记。
- 从新目录重建时，可用同版本解释器创建 `$FAST_SCRATCH/python` 的虚拟环境，再用其中的 pip 以 `--target "$FAST_SCRATCH/site"` 安装上述固定版本。对 [资产清单](config/runtime_layout.json) 中缺失的提交先按 SHA 获取。将下列 `verify` 改为 `prepare` 可按原 Git 对象还原文件，并用冻结参数编译内核。若编译器或产物指纹不同，程序会显示核验失败。

```bash
export FAST_SCRATCH="$HOME/ch4_inherited312_v1"
export TRANSFER_ROOT="$HOME/ch4_quota_transfer_v1"
python3 "$D/runtime_layout.py" verify "$FAST_SCRATCH" "$TRANSFER_ROOT"
```

## 正式运行

`run_formal.sh preflight` 在另建的中性任务流上检查七种入口、原生证书、GA 首份安全初解和直接调频分支。正式批次只读取当次登记的 12 条任务流。以 `WARM_ROOT` 指定独立 Linux 本地输出目录，保留充足磁盘空间。预热、准入、正式运行及物理归档分别计量。通过的准入登记和一次性签发锁用于阻止对原批次重复发起运行。正式批次从不可变运行器提交启动，回执会记录其 SHA。

```bash
export WARM_ROOT="$HOME/ch3_formal_energy_eval_new_batch"
RUNNER_COMMIT=4d8b7a268d002179cd29d436dfb8935a2af1040b
bash "$D/run_formal.sh" preflight
bash "$D/run_formal.sh" formal --freeze "$RUNNER_COMMIT"
```

正式原始路径为 `$WARM_ROOT/formal/<流编号>/r<重复号>-<方法>`。从父进程启动该单元起计时，60 秒硬截止。监督器提前约 18 ms 开始回收，进程回收可能略跨过名义截止。完整计划、证书和双精度温度轨迹写完、原在线记录关闭时取交付时间，同时要求独立交付记录完整可读。状态变化使用此实际交付时间。

## 本批次资源和预检记录

| 阶段 | 账本和口径 |
|---|---|
| 第一次中性准入 | GA 的外层 CPU 警戒先于 60 秒墙钟触发。保留了 6 份回执及准备记录，可核实消耗至少 197.593 核秒；缺少父进程总账，实际总耗时未知。此时正式单元数为零。|
| 第二次中性准入 | 调整外层警戒，保留统一 60 秒进程组硬限。七个中性入口全部通过，共 195.502 核秒，墙钟 78.523 秒。见[准入账本](config/admission_account.json)。|
| 正式批次 | 252/252 份回执，无补跑。名义 15,120 核秒，逐单元封顶计费墙钟之和 6,957.581 秒，正式进程树实测 7,272.471 CPU 秒，并行墙钟 1,180.739 秒。三种口径分别记录。正式启动时的公共预热单列于[正式资源账本](results/budget.json)。|
| 归档、分析与复查 | [离线账本](results/offline_resources.json)逐项记录归档、统计、阶段分解、证据复核和附录生成的 CPU 与墙钟耗时。|
| 绘图与独立渲染 | [图件清单](results/figures/manifest.json)记录绘图和版面修改；[渲染核验](results/figures/verification.json)记录版本、数量与核验成本。|

## 离线复核与绘图

在研究目录内运行。以下示例使用已发表证据复查，不会启动调度器。先核对发布文件，再重建物理证据，核验程序会更新本机复核耗时。

```bash
cd "$D"
export PYTHONPATH="$FAST_SCRATCH/site"
PY="$FAST_SCRATCH/python/bin/python3"
"$PY" release_manifest.py
"$PY" verify_formal.py
# 对 cells.csv 中 safe=1 的单元，输出到一个此前不存在的目录。
"$PY" restore_formal.py N02 Proposed 1 /tmp/ch3-energy-N02-Proposed-r1
```

`cells.csv` 每次运行一行。`steps.csv` 记录在位能耗下降时刻。`certificates.csv` 的流、方法、重复号、排程哈希、证书哈希及轨迹哈希共同标识观测。每流的 `results/physical/<流>/index.json` 连接原始计划、证书和温度事件分块。同一计划在不同单元可能有不同认证耗时，恢复工具使用所选单元的确切证书版本。相同单元内同一排程反复认证时，在线日志保留各交付时刻，物理归档保留该运行目录实际留存的证书文件。

如保有本次原始运行目录，可在副本内执行 `"$PY" -Bu postprocess.py "$WARM_ROOT"`，重新构建归档、统计表、核验记录与中文附录。逐项阶段耗时见 `results/offline_resources.json`。单次计时结果、工作目录路径等环境字段可能随复核改变。

制图环境还需 Matplotlib、Pillow、中文宋体、Times New Roman 及 SVG 渲染器。九组图的输入、格式、图注口径和独立渲染命令见 [图件说明](FIGURE_GUIDE.md)。PNG 和 SVG 使用相同的正式数据。已生成图片可直接用于论文。
